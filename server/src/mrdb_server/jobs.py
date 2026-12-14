"""Identification jobs on disk, and the one worker that runs them in submission order.

Each job is a directory under <data>/jobs/<id> holding the query FASTA (queries.faa), its status (status.json)
and, when done, verdicts.json and verdicts.tsv. Everything is on disk so that
a restart loses nothing: queued jobs are queued again, and a job that was running is run once more, then failed.
A job and everything in it is deleted `retention_days` after submission.
"""
import json
import logging
import os
import re
import secrets
import shutil
import threading
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mrdb_identify import NearestSearch
from mrdb_identify.table import nearest_table_path

log = logging.getLogger("mrdb_server.jobs")

ID_BYTES = 24                               # 192 bits from secrets: an ID cannot be guessed
ID_RE = re.compile(r"[A-Za-z0-9_-]{32}")    # token_urlsafe(24): 32 URL-safe characters
MAX_ATTEMPTS = 2                            # a job interrupted by a restart runs once more, then fails
QUEUED, RUNNING, DONE, FAILED = "queued", "running", "done", "failed"
SEQUENCES, PROTEOME = "sequences", "proteome"
RAW_PROTEOME = "proteome.faa"
SUMMARY = "summary.json"
RESULTS = ("verdicts.tsv", "verdicts.json", "nearest.tsv", "alignment.faa", SUMMARY)
RESTART_ERROR = "the server restarted twice while this job was running; submit it again"
RELEASE_ERROR = "the identification bundle changed after submission; submit the job again"
INTERNAL_ERROR = "identification failed because of a server error; submit it again or use the local option"


def utcnow():
    return datetime.now(timezone.utc)


def iso(dt):
    return None if dt is None else dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s):
    return None if s is None else datetime.fromisoformat(s.replace("Z", "+00:00"))


def new_id():
    return secrets.token_urlsafe(ID_BYTES)


def short(job_id):
    """The first 6 characters, for log lines: enough to tell jobs apart, too few to fetch one."""
    return job_id[:6]


class RunFailed(Exception):
    """Raised by a runner; the message is shown to the user as is, so it must not hold sequence content or IDs."""


class Cancelled(Exception):
    """Raised when a running job is stopped for deletion or server shutdown."""


@dataclass(frozen=True)
class JobOptions:
    tm: bool = True
    nearest: bool = True


@dataclass
class Job:
    id: str
    status: str
    submitted: str
    expires: str
    queries: int
    release: str
    started: str = None
    finished: str = None
    error: str = None
    attempts: int = 0
    manifest_sha256: str = None
    nearest_search: NearestSearch = NearestSearch()
    options: JobOptions = JobOptions()
    kind: str = SEQUENCES
    file_only: bool = False


class JobStore:
    def __init__(self, data):
        self.root = Path(data) / "jobs"
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, job_id):
        if not ID_RE.fullmatch(job_id or ""):
            raise KeyError(job_id)
        return self.root / job_id

    def create(self, fasta, n_queries, release, now, retention, manifest_sha256=None, nearest_search=NearestSearch(),
               options=JobOptions(), *, kind=SEQUENCES, file_only=False):
        job_id = new_id()
        d = self.path(job_id)
        d.mkdir(mode=0o700)
        job = Job(id=job_id, status=QUEUED, submitted=iso(now), expires=iso(now + retention), queries=n_queries,
                  release=release, manifest_sha256=manifest_sha256, nearest_search=nearest_search, options=options,
                  kind=kind, file_only=file_only)
        try:
            if kind == PROTEOME:
                os.replace(fasta, d / RAW_PROTEOME)
            else:
                (d / "queries.faa").write_text(fasta)
            self.save(job)
        except OSError:
            self.delete(job_id)
            raise
        return job

    def save(self, job):
        d = self.path(job.id)
        tmp = d / "status.json.tmp"
        tmp.write_text(json.dumps(asdict(job), indent=1) + "\n")
        os.replace(tmp, d / "status.json")

    def load(self, job_id):
        """The job, or None when there is no such job (also for an ID of the wrong form)."""
        try:
            data = json.loads((self.path(job_id) / "status.json").read_text())
            data["nearest_search"] = NearestSearch(**data.get("nearest_search", {}))
            data["options"] = JobOptions(**data.get("options", {}))
            return Job(**data)
        except (KeyError, OSError, ValueError, TypeError):
            return None

    def ids(self):
        return [p.name for p in self.root.iterdir() if p.is_dir() and ID_RE.fullmatch(p.name)]

    def delete(self, job_id):
        directory = self.path(job_id)
        try:
            shutil.rmtree(directory)
        except FileNotFoundError:
            if directory.exists():
                raise


class Busy(Exception):
    pass


class JobService:
    """Accepts jobs, runs them one at a time on a worker thread, and deletes expired ones."""

    def __init__(self, store, runner, settings, clock=utcnow):
        self.store, self.runner, self.settings, self.clock = store, runner, settings, clock
        self.retention = timedelta(days=settings.retention_days)
        self._cv = threading.Condition()
        self._waiting = {SEQUENCES: deque(), PROTEOME: deque()}
        self._queue_limits = {SEQUENCES: settings.queue_limit, PROTEOME: settings.proteome_queue_limit}
        self._running = None
        self._running_kind = None
        self._cancel_running = None
        self._stop = threading.Event()
        self._threads = []

    # ------------------------------------------------------------------------------------------------- submission

    def submit(self, fasta, n_queries, release, manifest_sha256, nearest_search=NearestSearch(), options=JobOptions(),
               *, kind=SEQUENCES, file_only=False):
        """(job, its queue position). The position is taken under the queue lock, before the worker can take the
        job, so a new job always reports a position."""
        with self._cv:
            waiting = self._waiting[kind]
            if len(waiting) >= self._queue_limits[kind]:
                raise Busy()
            job = self.store.create(fasta, n_queries, release, self.clock(), self.retention, manifest_sha256,
                                    nearest_search, options, kind=kind, file_only=file_only)
            waiting.append(job.id)
            position = len(waiting)
            self._cv.notify_all()
        log.info("job %s queued (position %d)", short(job.id), position)
        return job, position

    def get(self, job_id):
        """The job, or None if it is unknown or expired (the two are not told apart)."""
        job = self.store.load(job_id)
        if job is None or self.expired(job):
            return None
        return job

    def expired(self, job):
        return parse_iso(job.expires) <= self.clock()

    def position(self, job_id, kind=SEQUENCES):
        """1 at the front of the job's queue; None when not waiting."""
        return self.queue_status(job_id, kind)[0]

    def queue_status(self, job_id, kind):
        """Report position and an active proteome blocker from one queue snapshot."""
        with self._cv:
            try:
                position = self._waiting[kind].index(job_id) + 1
            except ValueError:
                return None, False
            return position, kind == SEQUENCES and self._running_kind == PROTEOME

    def waiting(self, kind=SEQUENCES):
        with self._cv:
            return len(self._waiting[kind])

    def running(self, kind=SEQUENCES):
        with self._cv:
            return int(self._running_kind == kind)

    def full(self, kind=SEQUENCES):
        return self.waiting(kind) >= self._queue_limits[kind]

    def unqueue(self, job_id):
        for waiting in self._waiting.values():
            if job_id in waiting:
                waiting.remove(job_id)
                break

    def delete(self, job_id):
        """Remove a queued job, or stop a running job and wait for its worker before removing the directory."""
        with self._cv:
            if self.get(job_id) is None:
                return False
            if job_id != self._running:
                self.store.delete(job_id)
                self.unqueue(job_id)
                return True
            cancel = self._cancel_running
            first = not cancel.is_set()
            cancel.set()

        if first:
            self.runner.cancel_job(cancel)

        with self._cv:
            self._cv.wait_for(lambda: job_id != self._running)
            if self.store.load(job_id) is None:  # another deletion may have finished first
                return False
            self.store.delete(job_id)
            return True

    # -------------------------------------------------------------------------------------------- restart, cleanup

    def recover(self):
        """After a restart: delete expired jobs, queue again the queued ones and those that were running."""
        jobs = []
        for job_id in self.store.ids():
            (self.store.path(job_id) / "run.log").unlink(missing_ok=True)   # raw output kept by older builds
            job = self.store.load(job_id)
            if job is None or self.expired(job):
                self.store.delete(job_id)
                continue
            if job.status == RUNNING:
                self.discard_partial(job_id)
                if job.attempts >= MAX_ATTEMPTS:
                    job.status, job.finished, job.error = FAILED, iso(self.clock()), RESTART_ERROR
                else:
                    job.status, job.started = QUEUED, None
                self.store.save(job)
            if job.kind == PROTEOME and job.status in (DONE, FAILED):
                (self.store.path(job.id) / RAW_PROTEOME).unlink(missing_ok=True)
            if job.status == QUEUED:
                jobs.append(job)
        with self._cv:
            for job in sorted(jobs, key=lambda j: (j.submitted, j.id)):
                waiting = self._waiting[job.kind]
                if job.id not in waiting:
                    waiting.append(job.id)
            self._cv.notify_all()
        if jobs:
            log.info("%d jobs queued again after a restart", len(jobs))

    def discard_partial(self, job_id):
        """Remove what an interrupted run left: its work directory and unfinished verdict files."""
        d = self.store.path(job_id)
        shutil.rmtree(d / "work", ignore_errors=True)
        for name in (*RESULTS, "verdicts.tsv.part", "verdicts.json.part"):
            (d / name).unlink(missing_ok=True)

    def cleanup(self):
        """Delete every job submitted more than `retention_days` ago, with its queries and verdicts."""
        n = 0
        for job_id in self.store.ids():
            with self._cv:
                if job_id == self._running:
                    continue
                job = self.store.load(job_id)
                if job is None:
                    d = self.store.path(job_id)
                    try:   # a directory without a readable status: deleted once it is as old as an expired job
                        old = datetime.fromtimestamp(d.stat().st_mtime, timezone.utc) + self.retention <= self.clock()
                    except OSError:
                        old = False
                    if not old:
                        continue
                elif not self.expired(job):
                    continue
                self.store.delete(job_id)
                n += 1
                self.unqueue(job_id)
        if n:
            log.info("deleted %d expired jobs", n)
        return n

    # ----------------------------------------------------------------------------------------------------- worker

    def start(self):
        self._stop.clear()
        for target, name in ((self._work, "mrdb-worker"), (self._clean, "mrdb-cleanup")):
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self, timeout=5):
        """Stop the threads. A running identification is killed (runner.cancel), not left behind: otherwise it
        would outlive the server and run alongside its own re-run after a restart."""
        self._stop.set()
        with self._cv:
            self._cv.notify_all()
        cancel = getattr(self.runner, "cancel", None)
        if cancel is not None:
            cancel()
        for t in self._threads:
            t.join(timeout)
        self._threads = []

    def _clean(self):
        while not self._stop.is_set():
            try:
                self.cleanup()
            except Exception as e:   # never let cleanup end the thread
                log.error("cleanup failed: %s", type(e).__name__)
            self._stop.wait(self.settings.cleanup_interval)

    def _work(self):
        sequence_streak = 0
        sequence_budget = self._queue_limits[SEQUENCES] + 1
        while True:
            with self._cv:
                while not any(self._waiting.values()) and not self._stop.is_set():
                    self._cv.wait()
                if self._stop.is_set():
                    return
                sequences = self._waiting[SEQUENCES]
                if sequences and (not self._waiting[PROTEOME] or sequence_streak < sequence_budget):
                    kind = SEQUENCES
                    sequence_streak += 1
                else:
                    kind = PROTEOME
                    sequence_streak = 0
                    # Include a recovered backlog if the queue limit was reduced since those jobs were submitted.
                    sequence_budget = max(self._queue_limits[SEQUENCES] + 1, len(sequences))
                job_id = self._waiting[kind].popleft()
                self._running = job_id
                self._running_kind = kind
                self._cancel_running = threading.Event()
            try:
                self._run(job_id, self._cancel_running)
            except Exception as e:
                log.error("job %s: %s", short(job_id), type(e).__name__)
            finally:
                with self._cv:
                    self._running = None
                    self._running_kind = None
                    self._cancel_running = None
                    self._cv.notify_all()

    def _run(self, job_id, cancel):
        job = self.get(job_id)
        if job is None or job.status != QUEUED or cancel.is_set():
            return
        job.status, job.started, job.attempts = RUNNING, iso(self.clock()), job.attempts + 1
        self.store.save(job)
        d = self.store.path(job_id)
        work = d / "work"
        parts = (work / "verdicts.tsv", work / "verdicts.json")
        log.info("job %s started", short(job_id))
        cancelled = False
        try:
            info = self.runner.release()
            if info["release_tag"] != job.release or (
                job.manifest_sha256 and info["manifest_sha256"] != job.manifest_sha256
            ):
                raise RunFailed(RELEASE_ERROR)
            if job.kind == PROTEOME:
                self.runner.run(d / RAW_PROTEOME, *parts, work, job.nearest_search, options=job.options,
                                cancel=cancel, proteome_limits=self.settings.proteome_limits)
            else:
                self.runner.run(d / "queries.faa", *parts, work, job.nearest_search, options=job.options,
                                cancel=cancel)
            actual = json.loads(parts[1].read_text()).get("bundle")
            if job.manifest_sha256 and (not actual or actual["manifest_sha256"] != job.manifest_sha256):
                raise RunFailed(RELEASE_ERROR)
            if job.options.nearest:
                os.replace(nearest_table_path(parts[0]), d / "nearest.tsv")
                if (work / "alignment.faa").is_file():
                    os.replace(work / "alignment.faa", d / "alignment.faa")
            if job.kind == PROTEOME:
                os.replace(work / SUMMARY, d / SUMMARY)
            os.replace(parts[0], d / "verdicts.tsv")
            os.replace(parts[1], d / "verdicts.json")
            job.status, job.error = DONE, None
        except Cancelled:
            cancelled = True
        except RunFailed as e:
            job.status, job.error = FAILED, str(e)
        except Exception as e:
            log.error("job %s: runner error %s", short(job_id), type(e).__name__)
            job.status, job.error = FAILED, INTERNAL_ERROR
        finally:
            shutil.rmtree(work, ignore_errors=True)
            for p in parts:
                p.unlink(missing_ok=True)
        if cancelled or cancel.is_set():
            log.info("job %s stopped", short(job_id))
            return
        if job.kind == PROTEOME:
            if job.status == FAILED:
                for name in RESULTS:
                    (d / name).unlink(missing_ok=True)
            (d / RAW_PROTEOME).unlink(missing_ok=True)
        job.finished = iso(self.clock())
        self.store.save(job)
        log.info("job %s %s", short(job_id), job.status)
