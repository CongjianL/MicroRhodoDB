"""Run one identification job with mrdb-identify, against the identification bundle the server serves.

The server does no identification of its own (docs/adr/0002): it runs the same command a local user runs, as a
subprocess, so that an online and a local identification against the same bundle are identical.
"""
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from contextlib import closing
from collections import Counter

from mrdb_identify import NearestSearch, bundle as B
from mrdb_identify.proteome import DOMAIN_LIMIT_EXIT, DomainLimitError
from mrdb_identify.reference_sets import LEVELS, members

from .jobs import SUMMARY, Cancelled, JobOptions, RunFailed

PROGRESS_FILE = "progress.json"


class Unavailable(Exception):
    """The bundle the server should serve is not installed or does not match its manifest."""


def open_bundle(release):
    """(Bundle, manifest dict) for a release tag (the bundle installed in MRDB_CACHE) or a bundle directory."""
    try:
        if os.path.isdir(release):
            b = B.Bundle.open(release)
        else:
            b = B.installed(release)
            if b is None:
                raise Unavailable(f"the {B.tag_of(release)} identification bundle is not installed in "
                                  f"{B.cache_dir()}: run `mrdb-identify fetch {B.tag_of(release)}`")
    except B.BundleError as e:
        raise Unavailable(str(e)) from None
    return b, json.loads((b.scorer_root / B.MANIFEST).read_text())


def duration(seconds):
    """'15 minutes', '90 seconds': how long the timeout is, for the message a user reads."""
    if seconds >= 60 and seconds % 60 == 0:
        n = seconds // 60
        return f"{n} minute{'s' if n != 1 else ''}"
    return f"{seconds} second{'s' if seconds != 1 else ''}"


def exited(p):
    """Whether the process `p` has exited. Where the platform allows (Linux, the server), `p` is left unreaped, so its
    PID, which is also its process group's ID, cannot be reused before kill_group signals the group."""
    if p.returncode is not None:
        return True
    if hasattr(os, "waitid"):
        try:
            return os.waitid(os.P_PID, p.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
        except ChildProcessError:   # already reaped elsewhere
            return True
    return p.poll() is not None


def kill_group(p):
    """Kill the process group `p` leads and reap `p`. Tools it started (HMMER, DIAMOND, MAFFT, EPA-ng, TMbed) can
    outlive it, so the group is signalled even after `p` has exited, but only while `p` is unreaped: after that its
    PID may belong to another process."""
    if p.returncode is not None:
        return
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):   # the whole group has already exited
        pass
    p.wait()


# Seconds left after the TM-helix deadline to stop TMbed (several GB) and write the verdict files.
TM_MARGIN = 60


class SubprocessRunner:
    def __init__(self, release, threads=4, timeout=30 * 60, python=sys.executable, *, tm="tmbed",
                 tmbed_model=Path("/opt/mrdb/tmbed-model"), tm_max=50, tm_max_length=1500):
        self.release_arg, self.threads, self.timeout, self.python = release, threads, timeout, python
        self._info = None
        self._process = threading.Condition()
        self._proc = None
        self._proc_cancel = None
        self._cancelled = False
        self.tm, self.tmbed_model, self.tm_max, self.tm_max_length = tm, tmbed_model, tm_max, tm_max_length

    def release(self):
        """{"release_tag", "dataset_release", "manifest_sha256", "bundle_dir"}; Unavailable without a bundle.
        The bundle is checked against its manifest once; mrdb-identify checks it again for every job."""
        if self._info is None:
            b, m = open_bundle(self.release_arg)
            with closing(B.connect_ro(b.db)) as con:
                counts = Counter(row[2] for row in members(con, "E5"))
            sizes = {level: sum(counts[k] for k in LEVELS if k <= level) for level in LEVELS}
            models = [Path(name).stem for name in B.SCORER_FILES if name.endswith(".hmm")]
            self._info = {"reference_sets": sizes, "release_tag": m["release_tag"], "dataset_release": m["dataset_release"],
                          "manifest_sha256": b.manifest_sha256, "bundle_dir": str(b.scorer_root), "models": models}
        return self._info

    def command(self, queries, out_tsv, out_json, workdir, search=NearestSearch(), *, options=JobOptions()):
        identity = [] if search.min_identity is None else ["--min-identity", str(search.min_identity)]
        nearest = ["--alignment-out", str(Path(workdir) / "alignment.faa")] if options.nearest else ["--no-nearest"]
        return [self.python, "-m", "mrdb_identify", str(queries), "-o", str(out_tsv), "--json", str(out_json),
                "--release", self.release()["bundle_dir"], "--threads", str(self.threads), "--workdir", str(workdir),
                "--reference-set", search.reference_set, "--max-nearest", str(search.max_nearest),
                "--evalue", str(search.evalue), *identity, "--tm", self.tm if options.tm else "none",
                "--tm-max", str(self.tm_max), "--tm-max-length", str(self.tm_max_length),
                "--progress", str(Path(workdir) / PROGRESS_FILE), *nearest]

    def cancel(self):
        """Kill the running identification, if any, and refuse to start another (server shutdown)."""
        with self._process:
            self._cancelled = True
            if self._proc is not None:
                kill_group(self._proc)
                self._process.notify_all()

    def cancel_job(self, cancel):
        """Stop the subprocess for a job whose cancel event the service has already set."""
        with self._process:
            if self._proc is not None and self._proc_cancel is cancel:
                self._proc_cancel = None
                kill_group(self._proc)
                self._process.notify_all()

    def run(self, queries, out_tsv, out_json, workdir, search=NearestSearch(), *, options=JobOptions(), cancel=None,
            proteome_limits=None):
        """Run mrdb-identify and discard tool diagnostics, which may contain private input or job paths."""
        Path(workdir).mkdir(parents=True, exist_ok=True)
        cmd = self.command(queries, out_tsv, out_json, workdir, search, options=options)
        if proteome_limits is not None:
            cmd.insert(3, "proteome")
            cmd += ["--summary", str(Path(workdir) / SUMMARY),
                    "--max-proteins", str(proteome_limits.max_proteins),
                    "--max-bytes", str(proteome_limits.max_bytes),
                    "--min-length", str(proteome_limits.min_length),
                    "--max-length", str(proteome_limits.max_length)]
            if proteome_limits.max_domain is not None:
                cmd += ["--max-domain", str(proteome_limits.max_domain)]
        with self._process:
            if self._cancelled or (cancel is not None and cancel.is_set()):
                raise Cancelled()
            # its own process group, so a timeout also stops the HMMER, DIAMOND, MAFFT and EPA-ng it started
            # Give the optional predictor an earlier deadline so the CLI can still write the verdict files.
            env = {**os.environ, "MRDB_TMBED_MODEL": str(self.tmbed_model), "HF_HUB_OFFLINE": "1",
                   "_MRDB_TM_DEADLINE": str(time.monotonic() + self.timeout - TM_MARGIN),
                   "_MRDB_TM_IN_JOB_GROUP": "1"}
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True, env=env)
            self._proc = p
            self._proc_cancel = cancel
            deadline = time.monotonic() + self.timeout
            try:
                # Wait under the same lock as cancel_job, and leave the exited process for kill_group to reap.
                while not exited(p):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise RunFailed(f"identification took longer than {duration(self.timeout)} and was stopped; "
                                        f"submit fewer sequences or use the local option")
                    self._process.wait(min(remaining, 0.05))
            finally:
                kill_group(p)
                self._proc = None
                self._proc_cancel = None
            code = p.returncode
        if self._cancelled or (cancel is not None and cancel.is_set()):
            raise Cancelled()
        if code == DOMAIN_LIMIT_EXIT and proteome_limits is not None and proteome_limits.max_domain is not None:
            try:
                count = json.loads((Path(workdir) / PROGRESS_FILE).read_text())["with_domain"]
            except (OSError, ValueError, KeyError, TypeError):
                count = None
            if type(count) is int and proteome_limits.max_domain < count <= proteome_limits.max_proteins:
                raise RunFailed(str(DomainLimitError(count, proteome_limits.max_domain)))
        if code != 0:
            raise RunFailed(f"identification failed (exit status {code}); if this happens again, please report it "
                            f"on GitHub issues")
