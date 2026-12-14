"""The identification job API under /api/ (server/README.md documents it).

Privacy: request bodies, sequences and query IDs are never logged. Errors are JSON {"error": code, "detail": text};
an unknown and an expired job ID get the same 404, so IDs cannot be probed. There is no endpoint that lists jobs.
"""
import asyncio
import ipaddress
import json
import logging
import math
import os
import shutil
import threading
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import asdict
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qsl

from anyio import fail_after
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from mrdb_identify import NearestSearch, __version__ as PACKAGE_VERSION, tm
from mrdb_identify.cli import check_tools
from mrdb_identify.proteome import GZIP_MAGIC, ProteomeError, validate_fasta
from mrdb_identify.reference_sets import LEVELS
from mrdb_identify.rules import DETECTION_THRESHOLD, MEMBER_SCORE

from . import __version__
from .fasta import FastaError, Limits, check
from .jobs import DONE, PROTEOME, QUEUED, RUNNING, SUMMARY, Busy, JobOptions, JobService, JobStore, iso, utcnow
from .runner import PROGRESS_FILE, SubprocessRunner, Unavailable
from .settings import Settings

log = logging.getLogger("mrdb_server")

MEDIA_TYPES = {"text/plain", "text/x-fasta", "application/json", "application/x-www-form-urlencoded", "multipart/form-data"}
PROTEOME_MEDIA_TYPES = {"text/plain", "text/x-fasta", "application/gzip", "application/x-gzip",
                        "application/octet-stream"}
BUSY_RETRY = 300          # seconds, Retry-After when the queue is full
UNAVAILABLE_RETRY = 3600  # seconds, Retry-After when no bundle is installed
NOT_FOUND = {"error": "not_found", "detail": "no such identification job (unknown, or deleted 7 days after submission)"}
STATUS_CODES = {400: "bad_request", 404: "not_found", 405: "method_not_allowed", 409: "not_done", 413: "too_large",
                415: "unsupported_media_type", 429: "rate_limited", 500: "internal", 503: "unavailable"}


def error(status, code, detail, retry_after=None):
    headers = {"Cache-Control": "no-store"}
    if retry_after is not None:
        headers["Retry-After"] = str(int(retry_after))
    return JSONResponse({"error": code, "detail": detail}, status_code=status, headers=headers)


def client_ip(request, networks):
    """The socket peer, or, when the peer is a trusted reverse proxy, the right-most X-Forwarded-For address that is
    not itself a trusted proxy. Without a trusted proxy the header is ignored, so a client cannot choose its IP."""
    peer = request.client.host if request.client else "unknown"

    def trusted(a):
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            return None
        return any(ip in n for n in networks)

    if not networks or not trusted(peer):
        return peer
    chain = [a.strip() for h in request.headers.getlist("x-forwarded-for") for a in h.split(",") if a.strip()]
    for a in reversed(chain):
        t = trusted(a)
        if t is None:
            break           # not an address: what lies left of it cannot be trusted either
        if not t:
            return str(ipaddress.ip_address(a))   # canonical form, so one address is one rate-limit bucket
    return peer


class RateLimiter:
    """At most `limit` accepted submissions per client IP in any hour (kept in memory; a restart resets it).

    acquire() checks and records in one step, so concurrent requests from one address cannot all pass the check
    before any of them is recorded; release() gives the slot back when the job is not queued after all."""
    PRUNE_AT = 1024   # addresses kept before every expired one is dropped

    def __init__(self, limit, clock, window=3600):
        self.limit, self.clock, self.window = limit, clock, window
        self._hits = {}
        self._lock = threading.Lock()

    def _prune(self, ip, now):
        q = self._hits.get(ip)
        if q is None:
            return deque()
        while q and q[0] <= now - self.window:
            q.popleft()
        if not q:
            del self._hits[ip]
        return q

    def _wait(self, ip, now):
        if self.limit <= 0:
            return self.window
        if len(self._hits) > self.PRUNE_AT:
            for other in list(self._hits):
                self._prune(other, now)
        q = self._prune(ip, now)
        return max(1, math.ceil(q[0] + self.window - now)) if len(q) >= self.limit else 0

    def retry_after(self, ip):
        """Seconds until `ip` may submit again, or 0. A fast check only: acquire() decides."""
        with self._lock:
            return self._wait(ip, self.clock().timestamp())

    def acquire(self, ip):
        """(0, stamp) with a submission recorded for `ip`, or (seconds to wait, None) with nothing recorded."""
        now = self.clock().timestamp()
        with self._lock:
            wait = self._wait(ip, now)
            if wait:
                return wait, None
            self._hits.setdefault(ip, deque()).append(now)
            return 0, now

    def release(self, ip, stamp):
        """Undo the acquire() that returned `stamp`."""
        with self._lock:
            q = self._hits.get(ip)
            if q is not None and stamp in q:
                q.remove(stamp)
                if not q:
                    del self._hits[ip]

    def addresses(self):
        with self._lock:
            return len(self._hits)


def job_urls(job_id, nearest=True, alignment=False, proteome=False):
    base = f"/api/jobs/{job_id}"
    urls = {"status": base, "verdicts_json": f"{base}/verdicts.json", "verdicts_tsv": f"{base}/verdicts.tsv"}
    if nearest:   # jobs finished before nearest records existed have no nearest.tsv
        urls["nearest_tsv"] = f"{base}/nearest.tsv"
    if alignment:
        urls["alignment_faa"] = f"{base}/alignment.faa"
    if proteome:
        urls["summary_json"] = f"{base}/{SUMMARY}"
    return dict(sorted(urls.items()))


def job_options(doc, form):
    values = {}
    form_values = {"true": True, "on": True, "false": False, "": False}
    for key in JobOptions.__dataclass_fields__:
        if key in doc:
            value = doc[key]
            if form and isinstance(value, str):
                value = form_values.get(value)
            if type(value) is not bool:
                raise ValueError(f"{key} must be a boolean")
            values[key] = value
    return JobOptions(**values)


def read_stage(directory):
    try:
        stage = json.loads((directory / "work" / PROGRESS_FILE).read_text())
        if (type(stage["step"]) is int and type(stage["of"]) is int and 1 <= stage["step"] <= stage["of"]
                and isinstance(stage["stage"], str) and isinstance(stage["label"], str)):
            return stage
    except (KeyError, OSError, TypeError, ValueError):
        pass
    return None


def create_app(settings=None, runner=None, clock=utcnow):
    """The ASGI app. `runner` defaults to mrdb-identify on the bundle of settings.release; tests pass a fake one."""
    settings = settings or Settings.from_env()
    runner = runner or SubprocessRunner(settings.release, settings.threads, settings.job_timeout,
                                        tm=settings.tm, tmbed_model=settings.tmbed_model, tm_max=settings.tm_max,
                                        tm_max_length=settings.tm_max_length)
    service = JobService(JobStore(settings.data), runner, settings, clock)
    limiter = RateLimiter(settings.rate_limit, clock)
    proteome_limiter = RateLimiter(settings.proteome_rate_limit, clock)
    failed_proteome_limiter = RateLimiter(settings.proteome_failed_per_hour, clock)
    proteome_limits = settings.proteome_limits
    upload_slots = asyncio.Semaphore(settings.proteome_uploads)
    uploads = Path(settings.data) / "proteome-uploads"
    uploads.mkdir(mode=0o700, exist_ok=True)
    limits = Limits(settings.max_sequences, settings.min_length, settings.max_length, settings.max_fasta_bytes)
    # JSON escapes each newline as two characters: allow for that in the body, then check the FASTA itself
    max_body = settings.max_fasta_bytes + settings.max_fasta_bytes // 16 + 1024

    @asynccontextmanager
    async def lifespan(app):
        for stale in uploads.glob("upload-*"):
            shutil.rmtree(stale)
        try:
            info = runner.release()
            log.info("serving %s (bundle manifest %s)", info["release_tag"], info["manifest_sha256"][:12])
        except Unavailable as e:
            log.error("no identification bundle: %s", e)
        service.recover()
        service.start()
        try:
            yield
        finally:
            service.stop()

    app = FastAPI(title="MicroRhodoDB identification", version=__version__, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service, app.state.limiter, app.state.settings = service, limiter, settings
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["GET", "POST", "DELETE"],
                       allow_headers=["Content-Type"], expose_headers=["Retry-After", "Location"],
                       allow_credentials=False, max_age=600)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        if exc.status_code == 404:
            return JSONResponse(NOT_FOUND, status_code=404, headers={"Cache-Control": "no-store"})
        return error(exc.status_code, STATUS_CODES.get(exc.status_code, "error"), str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):   # never echo the input, unlike FastAPI's default
        return error(400, "bad_request", "invalid request")

    def release_or_none():
        try:
            return runner.release()
        except Unavailable:
            return None

    @cache
    def tool_versions():
        return check_tools()[0]

    @app.get("/api/health")
    def health():
        info = release_or_none()
        predictor, _ = tm.select(settings.tm, model=settings.tmbed_model)
        tm_predictor = predictor.name if predictor else None
        body = {"status": "ok" if info else "unavailable", "accepting_jobs": bool(info) and not service.full(),
                "dataset_release": info and info["dataset_release"], "release_tag": info and info["release_tag"],
                "bundle_manifest_sha256": info and info["manifest_sha256"], "package_version": PACKAGE_VERSION,
                "server_version": __version__, "queue_length": service.waiting(), "running": service.running(),
                "tm_predictor": tm_predictor, "tm_max_queries": settings.tm_max,
                "tm_max_length": settings.tm_max_length,
                "tools": {**tool_versions(), "tm_predictor": tm_predictor},
                "thresholds": {"detection": DETECTION_THRESHOLD, "member": MEMBER_SCORE},
                "models": info.get("models", []) if info else [],
                "reference_sets": info["reference_sets"] if info else {},
                "nearest_defaults": asdict(NearestSearch()),
                "nearest_ranges": {"reference_set": LEVELS, "max_nearest": {"min": 1, "max": 50},
                                   "evalue": {"exclusive_min": 0, "max": 10}, "min_identity": {"min": 0, "max": 100}},
                "queue_limit": settings.queue_limit, "fasta_limits": asdict(limits),
                "proteome_limits": {**asdict(proteome_limits), "rate_limit": settings.proteome_rate_limit,
                                    "failed_per_hour": settings.proteome_failed_per_hour,
                                    "upload_timeout_seconds": settings.proteome_upload_timeout,
                                    "concurrent_uploads": settings.proteome_uploads,
                                    "max_upload_bytes": proteome_limits.max_upload_bytes,
                                    "queue_limit": settings.proteome_queue_limit,
                                    "queue_length": service.waiting(PROTEOME), "running": service.running(PROTEOME),
                                    "accepting_jobs": bool(info) and settings.proteome_rate_limit > 0
                                    and not service.full(PROTEOME)}}
        return JSONResponse(body, status_code=200 if info else 503, headers={"Cache-Control": "no-store"})

    @app.post("/api/jobs")
    async def submit(request: Request):
        ip = client_ip(request, settings.proxy_networks)

        def rate_limited(wait):
            return error(429, "rate_limited", f"at most {settings.rate_limit} jobs per hour from one address; try "
                                              f"again later or use the local option", retry_after=wait)

        wait = limiter.retry_after(ip)   # fast path, before the body is read
        if wait:
            return rate_limited(wait)
        info = release_or_none()
        if info is None:
            return error(503, "unavailable", "identification is not available on this server at the moment; use "
                                             "the local option", retry_after=UNAVAILABLE_RETRY)
        if service.full():
            return error(503, "busy", "the server is busy; try again later or use the local option",
                         retry_after=BUSY_RETRY)
        media = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if media not in MEDIA_TYPES:
            return error(415, "unsupported_media_type", "send plain-text FASTA, JSON, or a form with a fasta field")
        try:
            declared = int(request.headers.get("content-length", "0"))
        except ValueError:
            declared = 0
        too_large = error(413, "too_large", f"the request is larger than {settings.max_fasta_bytes:,} bytes of FASTA; "
                                            f"for larger batches use the local option (mrdb-identify)")
        if declared > max_body:
            return too_large
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > max_body:
                return too_large
            body += chunk
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError:
            return error(400, "invalid_fasta", "the FASTA is not UTF-8 text")
        doc = {}
        if media in ("application/json", "application/x-www-form-urlencoded", "multipart/form-data"):
            try:
                if media == "application/json":
                    doc = json.loads(text)
                elif media == "multipart/form-data":
                    async def buffered_body():
                        yield bytes(body)
                    form = await MultiPartParser(request.headers, buffered_body(), max_files=0, max_fields=7,
                                                 max_part_size=max_body).parse()
                    doc = dict(form)
                else:
                    doc = dict(parse_qsl(text, keep_blank_values=True, max_num_fields=7, errors="strict"))
            except (ValueError, RecursionError, MultiPartException):
                return error(400, "bad_request", "invalid identification form")
            if not isinstance(doc, dict) or not isinstance(doc.get("fasta"), str):
                return error(400, "bad_request", "expected a fasta string")
            text = doc["fasta"]
        try:
            options = job_options(doc, form=media != "application/json")
        except ValueError as exc:
            return error(400, "bad_request", str(exc))
        # A blank optional form field means "use the default" (an HTML form or curl -F sends '').
        values = {k: doc[k] for k in asdict(NearestSearch()) if k in doc and doc[k] != ""}
        try:
            for k, cast in (("max_nearest", int), ("evalue", float), ("min_identity", float)):
                if isinstance(values.get(k), str):
                    try:
                        values[k] = cast(values[k])
                    except ValueError:
                        raise ValueError(f"{k} must be numeric") from None
            search = NearestSearch(**values)
        except ValueError as exc:
            return error(400, "invalid_nearest_search", str(exc))
        try:
            fasta, n = check(text, limits)
        except FastaError as e:
            return error(e.status, e.code, e.detail)
        # check and record the rate limit in one step, with no await between it and queueing
        wait, stamp = limiter.acquire(ip)
        if wait:
            return rate_limited(wait)
        try:
            job, position = service.submit(fasta, n, info["release_tag"], info["manifest_sha256"], search, options)
        except Busy:
            limiter.release(ip, stamp)   # a refused submission uses no quota
            return error(503, "busy", "the server is busy; try again later or use the local option",
                         retry_after=BUSY_RETRY)
        except OSError as e:
            limiter.release(ip, stamp)
            log.error("could not store identification job: %s", type(e).__name__)
            return error(500, "internal", "the server could not store the job; try again later")
        urls = job_urls(job.id, job.options.nearest)
        body = {"id": job.id, "status": job.status, "submitted": job.submitted, "expires": job.expires,
                "queries": job.queries, "release": job.release, "position": position, "urls": urls}
        return JSONResponse(body, status_code=202, headers={"Location": urls["status"], "Cache-Control": "no-store"})

    @app.post("/api/proteome-jobs")
    async def submit_proteome(request: Request, file_only: bool = False):
        media = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if media not in PROTEOME_MEDIA_TYPES:
            return error(415, "unsupported_media_type", "send one protein FASTA file, plain or gzipped")
        info = release_or_none()
        if info is None:
            return error(503, "unavailable", "identification is currently unavailable", retry_after=UNAVAILABLE_RETRY)
        if service.full(PROTEOME):
            return error(503, "busy", "the proteome queue is full", retry_after=BUSY_RETRY)
        try:
            declared = int(request.headers.get("content-length", "0"))
        except ValueError:
            declared = 0
        if declared > proteome_limits.max_upload_bytes:
            return error(413, "too_large", "the proteome upload exceeds the size limit")
        if upload_slots.locked():
            return error(503, "busy", "the server is processing other proteome uploads", retry_after=BUSY_RETRY)
        ip = client_ip(request, settings.proxy_networks)
        wait, stamp = proteome_limiter.acquire(ip)
        if wait:
            return error(429, "rate_limited", f"at most {settings.proteome_rate_limit} proteome jobs per hour "
                         "from one address", retry_after=wait)
        # Reserve both possible outcomes while the body is in flight. Keep only the slot for its outcome.
        wait, failure_stamp = failed_proteome_limiter.acquire(ip)
        if wait:
            proteome_limiter.release(ip, stamp)
            return error(429, "rate_limited", f"at most {settings.proteome_failed_per_hour} failed proteome uploads "
                         "per hour from one address", retry_after=wait)
        accepted = False
        failed_upload = False
        await upload_slots.acquire()
        try:
            with TemporaryDirectory(dir=uploads, prefix="upload-") as staging:
                path = Path(staging) / "proteome.faa"
                with path.open("wb") as upload:
                    size = 0
                    with fail_after(settings.proteome_upload_timeout):
                        async for chunk in request.stream():
                            size += len(chunk)
                            if size > proteome_limits.max_upload_bytes:
                                raise ProteomeError("too_large", "the proteome upload exceeds the size limit", 413)
                            if chunk:
                                await run_in_threadpool(upload.write, chunk)
                        await run_in_threadpool(upload.flush)

                def validate():
                    with path.open("rb") as upload:
                        if media in ("application/gzip", "application/x-gzip") and not upload.peek(2).startswith(GZIP_MAGIC):
                            raise ProteomeError("invalid_gzip", "expected a gzip FASTA")
                        return validate_fasta(upload, proteome_limits)

                count = await run_in_threadpool(validate)
                job, position = await run_in_threadpool(
                    service.submit, path, count, info["release_tag"], info["manifest_sha256"],
                    kind=PROTEOME, file_only=file_only)
                accepted = True
        except ProteomeError as exc:
            failed_upload = True
            return error(exc.status, exc.code, str(exc))
        except (TimeoutError, ClientDisconnect):
            failed_upload = True
            return error(408, "upload_timeout", f"send the proteome within {settings.proteome_upload_timeout} seconds")
        except Busy:
            return error(503, "busy", "the proteome queue is full", retry_after=BUSY_RETRY)
        except OSError as exc:
            log.error("could not store proteome job: %s", type(exc).__name__)
            return error(500, "internal", "the server could not store the job; try again later")
        finally:
            upload_slots.release()
            if not accepted:
                proteome_limiter.release(ip, stamp)
            if not failed_upload:
                failed_proteome_limiter.release(ip, failure_stamp)
        urls = job_urls(job.id, proteome=True)
        body = {"id": job.id, "status": job.status, "submitted": job.submitted, "expires": job.expires,
                "queries": job.queries, "release": job.release, "position": position, "urls": urls,
                "kind": job.kind, "file_only": job.file_only}
        return JSONResponse(body, status_code=202, headers={"Location": urls["status"], "Cache-Control": "no-store"})

    @app.get("/api/jobs/{job_id}")
    def status(job_id: str):
        job = service.get(job_id)
        if job is None:
            return JSONResponse(NOT_FOUND, status_code=404, headers={"Cache-Control": "no-store"})
        directory = service.store.path(job.id)
        nearest = job.options.nearest and (job.status != DONE or (directory / "nearest.tsv").is_file())
        alignment = job.status == DONE and (directory / "alignment.faa").is_file()
        position, waiting = service.queue_status(job.id, job.kind) if job.status == QUEUED else (None, False)
        body = {"id": job.id, "status": job.status, "submitted": job.submitted, "started": job.started,
                "finished": job.finished, "expires": job.expires, "queries": job.queries, "release": job.release,
                "position": position, "error": job.error,
                "options": asdict(job.options), "urls": job_urls(job.id, nearest, alignment, job.kind == PROTEOME)}
        if job.kind == PROTEOME:
            body.update(kind=job.kind, file_only=job.file_only)
        elif job.status == QUEUED:
            body["waiting_for_proteome"] = waiting
        if job.status == RUNNING:
            body["stage"] = read_stage(directory)
            if job.kind == PROTEOME and body["stage"] is not None:
                body["stage"]["proteins_total"] = job.queries
        return JSONResponse(body, headers={"Cache-Control": "no-store"})

    @app.delete("/api/jobs/{job_id}", status_code=204)
    def delete(job_id: str):
        try:
            deleted = service.delete(job_id)
        except OSError as exc:
            log.error("could not delete identification job: %s", type(exc).__name__)
            return error(500, "internal", "the server could not delete the job; try again later")
        if not deleted:
            return JSONResponse(NOT_FOUND, status_code=404, headers={"Cache-Control": "no-store"})
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    @app.get("/api/jobs/{job_id}/queries.faa")
    def queries_faa(job_id: str):
        job = service.get(job_id)
        if job is not None and job.kind != PROTEOME:
            try:
                content = (service.store.path(job_id) / "queries.faa").read_bytes()
            except OSError:
                pass
            else:
                return Response(content, media_type="text/plain", headers={"Cache-Control": "no-store"})
        return JSONResponse(NOT_FOUND, status_code=404, headers={"Cache-Control": "no-store"})

    def result(job_id, name, media_type, download, *, only_proteome=False):
        job = service.get(job_id)
        if job is None or (only_proteome and job.kind != PROTEOME) or (name == "nearest.tsv" and not job.options.nearest) or (
            name == "alignment.faa" and job.status != DONE
        ):
            return JSONResponse(NOT_FOUND, status_code=404, headers={"Cache-Control": "no-store"})
        if job.status != DONE:
            return error(409, "not_done", f"the job is {job.status}; verdicts are available when it is done")
        headers = {"Cache-Control": "no-store"}
        if download or job.file_only or (job.kind == PROTEOME and name == "alignment.faa"):
            headers["Content-Disposition"] = f'attachment; filename="{download or name}"'
        path = service.store.path(job_id) / name
        if job.kind == PROTEOME:
            try:
                stream = path.open("rb")
            except OSError:
                return JSONResponse(NOT_FOUND, status_code=404, headers={"Cache-Control": "no-store"})
            headers["Content-Length"] = str(os.fstat(stream.fileno()).st_size)
            return StreamingResponse(iter(lambda: stream.read(65_536), b""), media_type=media_type, headers=headers,
                                     background=BackgroundTask(stream.close))
        try:   # read at once (a few MB at most), so cleanup cannot delete it while it is being sent
            content = path.read_bytes()
        except OSError:   # deleted by cleanup since the status was read
            return JSONResponse(NOT_FOUND, status_code=404, headers={"Cache-Control": "no-store"})
        return Response(content, media_type=media_type, headers=headers)

    @app.get("/api/jobs/{job_id}/verdicts.json")
    def verdicts_json(job_id: str):
        return result(job_id, "verdicts.json", "application/json", None)

    @app.get("/api/jobs/{job_id}/verdicts.tsv")
    def verdicts_tsv(job_id: str):
        return result(job_id, "verdicts.tsv", "text/tab-separated-values; charset=utf-8", "verdicts.tsv")

    @app.get("/api/jobs/{job_id}/nearest.tsv")
    def nearest_tsv(job_id: str):
        return result(job_id, "nearest.tsv", "text/tab-separated-values; charset=utf-8", "nearest.tsv")

    @app.get("/api/jobs/{job_id}/alignment.faa")
    def alignment_faa(job_id: str):
        return result(job_id, "alignment.faa", "text/plain", None)

    @app.get("/api/jobs/{job_id}/summary.json")
    def summary_json(job_id: str):
        return result(job_id, SUMMARY, "application/json", SUMMARY, only_proteome=True)

    return app


__all__ = ["create_app", "client_ip", "RateLimiter", "iso"]
