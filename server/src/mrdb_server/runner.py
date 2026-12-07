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
from pathlib import Path

from microrhododb.identify import bundle as B

from .jobs import Cancelled, RunFailed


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


def kill_group(p):
    """Kill the process group `p` leads (mrdb-identify and the tools it started) and reap `p`."""
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError:   # the whole group has already exited
        pass
    p.wait()


class SubprocessRunner:
    def __init__(self, release, threads=4, timeout=15 * 60, python=sys.executable):
        self.release_arg, self.threads, self.timeout, self.python = release, threads, timeout, python
        self._info = None
        self._lock = threading.Lock()
        self._proc = None
        self._cancelled = False

    def release(self):
        """{"release_tag", "dataset_release", "manifest_sha256", "bundle_dir"}; Unavailable without a bundle.
        The bundle is checked against its manifest once; mrdb-identify checks it again for every job."""
        if self._info is None:
            b, m = open_bundle(self.release_arg)
            self._info = {"release_tag": m["release_tag"], "dataset_release": m["dataset_release"],
                          "manifest_sha256": b.manifest_sha256, "bundle_dir": str(b.scorer_root)}
        return self._info

    def command(self, queries, out_tsv, out_json, workdir):
        return [self.python, "-m", "microrhododb.identify", str(queries), "-o", str(out_tsv), "--json", str(out_json),
                "--release", self.release()["bundle_dir"], "--threads", str(self.threads), "--workdir", str(workdir)]

    def cancel(self):
        """Kill the running identification, if any, and refuse to start another (server shutdown)."""
        with self._lock:
            self._cancelled = True
            p = self._proc
        if p is not None:
            kill_group(p)

    def run(self, queries, out_tsv, out_json, workdir, log_path):
        """Run mrdb-identify; its output goes to `log_path` (kept with the job, never to the server log)."""
        Path(workdir).mkdir(parents=True, exist_ok=True)
        cmd = self.command(queries, out_tsv, out_json, workdir)
        with open(log_path, "wb") as logf:
            with self._lock:
                if self._cancelled:
                    raise Cancelled()
                # its own process group, so a timeout also stops the HMMER, DIAMOND, MAFFT and EPA-ng it started
                p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
                                     start_new_session=True)
                self._proc = p
            try:
                code = p.wait(timeout=self.timeout)
            except subprocess.TimeoutExpired:
                raise RunFailed(f"identification took longer than {duration(self.timeout)} and was stopped; "
                                f"submit fewer sequences or use the local option") from None
            finally:   # whatever happened, nothing it started outlives the run
                kill_group(p)
                with self._lock:
                    self._proc = None
        if self._cancelled:
            raise Cancelled()
        if code != 0:
            raise RunFailed(f"identification failed (exit status {code}); if this happens again, please report it "
                            f"on GitHub issues")
