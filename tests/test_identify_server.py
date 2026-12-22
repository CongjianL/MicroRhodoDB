"""The identification server (server/, docs/adr/0002) with a fake runner: no tools, bundle or database needed.

Covers every submission limit and its error code, the rate limit per client IP and when X-Forwarded-For is trusted,
the queue limit, the job lifecycle, identical 404s for unknown and expired jobs, expiry, restart recovery, job IDs,
CORS, and that no sequence or query ID reaches a log record. tests/test_identify_server_e2e.py runs the real runner.

Needs fastapi, uvicorn, httpx (server/pyproject.toml); skipped without them.
"""
import asyncio
import gzip
import json
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import time
import tomllib
import warnings
from queue import Queue
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
for p in (REPO / "identify" / "src", REPO / "src", REPO / "server" / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
warnings.filterwarnings("ignore", message=".*httpx2.*")   # starlette 1.10 TestClient prefers httpx2; httpx works
from fastapi.testclient import TestClient  # noqa: E402

from mrdb_identify import NearestSearch
from mrdb_server import __version__ as SERVER_VERSION  # noqa: E402
from mrdb_server import jobs as J  # noqa: E402
from mrdb_server import runner as runner_module  # noqa: E402
from mrdb_server.app import RateLimiter, client_ip, create_app  # noqa: E402
from mrdb_server.cli import uvicorn_config  # noqa: E402
from mrdb_server.runner import SubprocessRunner, Unavailable  # noqa: E402
from mrdb_server.settings import Settings  # noqa: E402

MARKER_ID = "zzMARKERqueryID7731"
MARKER_SEQ = "MWQKLLPEEVIGRSTHCYNDMWQKLLPEEVIGRSTHCYNDMWQKLLPEEV"   # 50 residues, not nucleotide-like
SEQ = "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQAPILSRVGDGTQDNLSGAEK"   # 53 residues
RELEASE = {"release_tag": "v1.7.0", "dataset_release": "1.7.0", "manifest_sha256": "ab" * 32, "bundle_dir": "/x"}
TEXT = {"Content-Type": "text/plain"}


def fasta(*records):
    return "".join(f">{i} some description\n{s}\n" for i, s in records)


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


class FakeRunner:
    """Writes fixed outputs; `gate` holds a job in `running`; `fail` makes it fail."""

    def __init__(self, available=True):
        self.available, self.gate, self.fail, self.crash, self.calls = available, threading.Event(), None, False, []
        self.gate.set()
        self.workdirs = []
        self.searches = []
        self.options = []
        self.manifest_sha256 = RELEASE["manifest_sha256"]
        self.output_manifest_sha256 = None

    def release(self):
        if not self.available:
            raise Unavailable("no bundle")
        return dict(RELEASE, reference_sets={"E1": 76}, models=["PF01036.25", "PF18761.8"],
                    manifest_sha256=self.manifest_sha256)

    def run(self, queries, out_tsv, out_json, workdir, search, *, options, cancel):
        self.calls.append(Path(queries).read_text())
        self.searches.append(search)
        self.options.append(options)
        Path(workdir).mkdir(parents=True, exist_ok=True)
        (Path(workdir) / "scratch").write_text("x")
        self.workdirs.append(Path(workdir))
        assert self.gate.wait(20)
        if self.crash:
            raise RuntimeError(f"crash with {MARKER_ID}")
        if self.fail:
            raise J.RunFailed(self.fail)
        if options.nearest:
            Path(out_tsv).with_name("verdicts_nearest.tsv").write_text("query\trank\n")
            Path(workdir, "alignment.faa").write_text(">q1|query start=1\nABC\n")
        Path(out_tsv).write_text("query\tdetection\nq1\ttype_I_rhodopsin\n")
        digest = self.output_manifest_sha256 or self.manifest_sha256
        Path(out_json).write_text(json.dumps({"format": "microrhododb-identify-verdicts", "verdicts": [],
                                             "bundle": {"manifest_sha256": digest}}) + "\n")


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def runner():
    return FakeRunner()


@pytest.fixture
def make(tmp_path, clock, runner):
    """make(**settings) -> a started TestClient on a fresh app (data in tmp_path/data)."""
    clients = []

    def _make(client=("198.51.100.7", 40000), runner=runner, **kw):
        kw.setdefault("data", tmp_path / "data")
        app = create_app(Settings(**kw), runner=runner, clock=clock)
        c = TestClient(app, client=client)
        c.__enter__()
        clients.append(c)
        return c

    yield _make
    for c in clients:
        c.app.state.service.stop()
        c.__exit__(None, None, None)


def wait_for(client, job_id, status, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        r = client.get(f"/api/jobs/{job_id}")
        if r.status_code == 200 and r.json()["status"] == status:
            return r.json()
        time.sleep(0.02)
    raise AssertionError(f"job did not become {status}: {r.status_code} {r.text}")


def submit(client, text=None, **kw):
    return client.post("/api/jobs", content=fasta(("q1", SEQ)) if text is None else text, headers=kw.pop("headers", TEXT), **kw)


class FakeProteomeRunner(FakeRunner):
    def run(self, queries, out_tsv, out_json, workdir, search, *, proteome_limits=None, **options):
        from mrdb_identify.proteome import proteins

        if proteome_limits is not None:
            records = dict(proteins(queries, proteome_limits))
            workdir.mkdir()
            (workdir / "progress.json").write_text(json.dumps(
                dict(step=1, of=1, stage="scan", label="Scanning proteins", proteins_scanned=1)))
            (workdir / J.SUMMARY).write_text(json.dumps({"total_proteins": len(records)}))
            queries = workdir / "validated.faa"
            queries.write_text(fasta(*records.items()))
        super().run(queries, out_tsv, out_json, workdir, search, **options)


def test_proteome_limits_rate_and_separate_queue(make, tmp_path, monkeypatch):
    runner = FakeProteomeRunner()
    runner.gate.clear()
    client = make(runner=runner, proteome_max_proteins=2, proteome_max_bytes=250, proteome_rate_limit=2,
                  proteome_queue_limit=1)
    endpoint = "/api/proteome-jobs"
    payload = gzip.compress(fasta(("q1", SEQ), ("q2", "MKW")).encode())
    gzip_headers = {"Content-Type": "application/gzip"}
    move = os.replace
    staged = []

    def track_move(source, target):
        if Path(target).name == J.RAW_PROTEOME:
            staged.append(Path(source).stat().st_ino)
        return move(source, target)

    monkeypatch.setattr(J.os, "replace", track_move)
    try:
        health = client.get("/api/health").json()["proteome_limits"]
        assert (health["max_proteins"], health["max_bytes"], health["rate_limit"]) == (2, 250, 2)
        assert client.post(endpoint, content=b"bad gzip", headers=gzip_headers).json()["error"] == "invalid_gzip"
        too_big = gzip.compress(fasta(("q1", "K" * 250)).encode())
        assert client.post(endpoint, content=too_big, headers=gzip_headers).status_code == 413
        too_many = fasta(("q1", SEQ), ("q2", "MK"), ("q3", "AL"))
        assert client.post(endpoint, content=too_many, headers=TEXT).json()["error"] == "too_many_sequences"

        r = client.post(endpoint + "?file_only=true", content=iter([payload[:7], payload[7:]]), headers=gzip_headers)
        assert r.status_code == 202, r.text
        job = r.json()
        url = job["urls"]["status"]
        assert r.headers["location"] == url
        assert job["kind"] == "proteome" and job["file_only"] is True
        wait_for(client, job["id"], "running")
        while not runner.workdirs:
            time.sleep(0.01)
        stage = client.get(url).json()["stage"]
        assert stage["proteins_scanned"] == 1 and stage["proteins_total"] == 2
        directory = tmp_path / "data/jobs" / job["id"]
        assert (directory / J.RAW_PROTEOME).stat().st_ino == staged[0]
        assert not list((tmp_path / "data/proteome-uploads").iterdir())
        assert client.get(f"{url}/queries.faa").status_code == 404

        assert client.post(endpoint, content=payload, headers=gzip_headers).json()["position"] == 1
        assert client.post(endpoint, content=payload, headers=gzip_headers).status_code == 503
        sequence_job = submit(client).json()
        assert sequence_job["position"] == 1
        assert client.get(sequence_job["urls"]["status"]).json()["waiting_for_proteome"] is True
    finally:
        runner.gate.set()

    wait_for(client, job["id"], "done")
    assert not (directory / J.RAW_PROTEOME).exists()
    assert not (directory / "work").exists()
    assert client.get(job["urls"]["summary_json"]).json() == {"total_proteins": 2}
    assert client.get(f"{url}/verdicts.json").headers["content-disposition"] == 'attachment; filename="verdicts.json"'
    assert client.get(f"{url}/queries.faa").status_code == 404
    end = time.monotonic() + 5
    while client.get("/api/health").json()["proteome_limits"]["queue_length"] and time.monotonic() < end:
        time.sleep(0.02)
    limited = client.post(endpoint, content=payload, headers=gzip_headers)
    assert limited.status_code == 429 and limited.headers["retry-after"] == "3600"


def test_failed_proteome_removes_input(tmp_path, make):
    runner = FakeProteomeRunner()
    runner.fail = "scan failed"
    client = make(runner=runner)
    job = client.post("/api/proteome-jobs", content=fasta(("q1", SEQ)), headers=TEXT).json()
    wait_for(client, job["id"], "failed")
    directory = tmp_path / "data/jobs" / job["id"]
    assert {p.name for p in directory.iterdir()} == {"status.json"}


def test_nucleotide_fasta_rejected_and_nucleotide_like_protein_accepted(make):
    client = make(runner=FakeProteomeRunner())
    endpoint = "/api/proteome-jobs"
    r = client.post(endpoint, content=fasta(("chromosome", "ACGT" * 1500)), headers=TEXT)
    assert r.status_code == 400 and r.json()["error"] == "nucleotide_sequence"
    assert "genome or nucleotide FASTA" in r.json()["detail"] and "protein FASTA" in r.json()["detail"]
    r = client.post(endpoint, content=fasta(("rich", "AG" * 40), ("q1", SEQ)), headers=TEXT)
    assert r.status_code == 202
    wait_for(client, r.json()["id"], "done")


def test_failed_upload_rate_is_separate_from_accepted_jobs(make, clock):
    client = make(runner=FakeProteomeRunner(), proteome_rate_limit=1, proteome_failed_per_hour=2)
    for _ in range(2):
        bad = client.post("/api/proteome-jobs", content="invalid FASTA", headers=TEXT)
        assert bad.status_code == 400
    blocked = client.post("/api/proteome-jobs", content=fasta(("q1", SEQ)), headers=TEXT)
    assert blocked.status_code == 429 and blocked.headers["retry-after"] == "3600"
    assert "failed proteome uploads" in blocked.json()["detail"]
    clock.advance(hours=1)
    assert client.post("/api/proteome-jobs", content=fasta(("q1", SEQ)), headers=TEXT).status_code == 202


def test_slow_proteome_body_times_out_and_consumes_failed_slot(make, monkeypatch, tmp_path):
    from fastapi import Request

    async def stalled_stream(_):
        yield b">q1\n"
        await asyncio.sleep(10)

    monkeypatch.setattr(Request, "stream", stalled_stream)
    client = make(proteome_upload_timeout=0.03, proteome_failed_per_hour=1)
    timed_out = client.post("/api/proteome-jobs", content=b"unused", headers=TEXT)
    assert timed_out.status_code == 408 and timed_out.json()["error"] == "upload_timeout"
    assert not list((tmp_path / "data/proteome-uploads").iterdir())
    assert client.post("/api/proteome-jobs", content=b"unused", headers=TEXT).status_code == 429


def test_proteome_checks_content_length_before_reading_body(make, monkeypatch):
    from fastapi import Request

    async def unreadable(_):
        pytest.fail("an oversized declared body must not be read")
        yield b""

    monkeypatch.setattr(Request, "stream", unreadable)
    client = make(proteome_max_bytes=100)
    response = client.post("/api/proteome-jobs", content=b"unused",
                           headers={**TEXT, "Content-Length": str(100 + 65_536 + 1)})
    assert response.status_code == 413 and response.json()["error"] == "too_large"


def test_concurrent_proteome_upload_limit_across_addresses(make, monkeypatch):
    from mrdb_server import app

    validate = app.validate_fasta
    validating = Queue()
    release = threading.Event()

    def paused_validate(*args):
        validating.put(None)
        assert release.wait(10)
        return validate(*args)

    monkeypatch.setattr(app, "validate_fasta", paused_validate)
    client = make(runner=FakeProteomeRunner(), proteome_uploads=2, trusted_proxies=("198.51.100.7",))
    endpoint = "/api/proteome-jobs"

    def upload(i):
        return client.post(endpoint, content=fasta((f"p{i}", SEQ)),
                           headers={**TEXT, "X-Forwarded-For": f"203.0.113.{i}"})

    with ThreadPoolExecutor(2) as pool:
        pending = [pool.submit(upload, i) for i in (1, 2)]
        try:
            for _ in pending:
                validating.get(timeout=5)
            busy = upload(3)
            assert busy.status_code == 503 and "Retry-After" in busy.headers
        finally:
            release.set()
        assert [response.result(timeout=5).status_code for response in pending] == [202, 202]
    assert upload(3).status_code == 202


def test_sequence_queue_gets_a_bounded_burst_after_each_proteome(make):
    started = Queue()
    advance = threading.Semaphore(0)

    class ControlledRunner(FakeProteomeRunner):
        def run(self, queries, *args, **options):
            from mrdb_identify.proteome import proteins

            limits = options.get("proteome_limits")
            query = next(proteins(queries, limits))[0] if limits else queries.read_text().split()[0][1:]
            started.put(query)
            assert advance.acquire(timeout=10)
            super().run(queries, *args, **options)

    client = make(runner=ControlledRunner(), queue_limit=2)

    def queue_proteome(name):
        result = client.post("/api/proteome-jobs", content=fasta((name, SEQ)), headers=TEXT)
        assert result.status_code == 202

    def queue_sequence(name):
        result = submit(client, fasta((name, SEQ)))
        assert result.status_code == 202
        return result.json()["urls"]["status"]

    try:
        queue_proteome("p1")
        assert started.get(timeout=5) == "p1"
        queue_proteome("p2")
        queue_sequence("s1")
        second = queue_sequence("s2")
        assert client.get(second).json()["waiting_for_proteome"] is True
        advance.release()
        assert started.get(timeout=5) == "s1"
        assert client.get(second).json()["waiting_for_proteome"] is False
        queue_sequence("s3")
        advance.release()
        assert started.get(timeout=5) == "s2"
        queue_sequence("s4")
        advance.release()
        assert started.get(timeout=5) == "s3"
        advance.release()
        assert started.get(timeout=5) == "p2"
        advance.release()
        assert started.get(timeout=5) == "s4"
    finally:
        advance.release(10)


# ---------------------------------------------------------------------------------------------------------- health

def test_health_reports_release_bundle_and_queue(make, monkeypatch, tmp_path):
    from mrdb_identify import tm
    from mrdb_server import app
    model = tmp_path / "tmbed-model"
    def select(mode, model):
        assert mode == "tmbed"
        assert model == tmp_path / "tmbed-model"
        return tm.Predictor("tmbed", "TMbed 1.0.2", ()), None

    monkeypatch.setattr(tm, "select", select)
    versions = {"hmmer": "3.4", "mafft": "7.526", "epa_ng": "0.3.8", "diamond": "2.1.10"}
    monkeypatch.setattr(app, "check_tools", lambda: (versions, []))
    c = make(tmbed_model=model)
    r = c.get("/api/health")
    assert r.status_code == 200
    h = r.json()
    from mrdb_identify import __version__
    assert h.pop("reference_sets") == {"E1": 76}
    assert h.pop("nearest_defaults") == {"reference_set": "E5", "max_nearest": 10, "evalue": 1e-5, "min_identity": None}
    assert h.pop("nearest_ranges")["max_nearest"] == {"min": 1, "max": 50}
    assert h.pop("tools") == {**versions, "tm_predictor": "TMbed 1.0.2"}
    assert h.pop("thresholds") == {"detection": 0.70, "member": 0.86}
    assert h.pop("models") == ["PF01036.25", "PF18761.8"]
    assert h.pop("proteome_limits") == {"max_proteins": 100_000, "max_bytes": 50_000_000, "max_upload_bytes": 50_500_000,
                                         "min_length": 30, "max_length": 5000, "rate_limit": 3, "queue_limit": 20,
                                         "max_domain": 2000, "failed_per_hour": 10, "upload_timeout_seconds": 120,
                                         "concurrent_uploads": 2,
                                         "queue_length": 0, "running": 0, "accepting_jobs": True}
    assert h == {"status": "ok", "accepting_jobs": True, "dataset_release": "1.7.0", "release_tag": "v1.7.0",
                 "bundle_manifest_sha256": "ab" * 32, "package_version": __version__, "server_version": SERVER_VERSION,
                 "tm_predictor": "TMbed 1.0.2", "tm_max_queries": 50, "tm_max_length": 1500,
                 "queue_length": 0, "running": 0, "queue_limit": 20,
                 "fasta_limits": {"max_sequences": 500, "min_length": 30, "max_length": 5000, "max_bytes": 1_000_000}}


def test_advertised_fasta_limits_match_the_submission_limits(make):
    c = make(min_length=29, max_length=5001, max_fasta_bytes=1_000_001, max_sequences=501)
    limits = c.get("/api/health").json()["fasta_limits"]
    assert limits == {"min_length": 29, "max_length": 5001, "max_bytes": 1_000_001, "max_sequences": 501}
    r = submit(c, fasta(("short", "M" * limits["min_length"]), ("long", "M" * limits["max_length"])))
    assert r.status_code == 202


def test_without_a_bundle_health_and_submission_say_unavailable(make):
    c = make(runner=FakeRunner(available=False))
    h = c.get("/api/health")
    assert h.status_code == 503 and h.json()["status"] == "unavailable" and not h.json()["accepting_jobs"]
    r = submit(c)
    assert r.status_code == 503 and r.json()["error"] == "unavailable" and int(r.headers["Retry-After"]) > 0


def test_server_version_equals_the_package_it_serves():
    from mrdb_identify import __version__
    package = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]
    server = tomllib.loads((REPO / "server" / "pyproject.toml").read_text())["project"]
    identify = tomllib.loads((REPO / "identify/pyproject.toml").read_text())["project"]
    assert identify["version"] == SERVER_VERSION == server["version"] == __version__
    assert f"mrdb-identify=={__version__}" in server["dependencies"]
    assert f"mrdb-identify=={__version__}" in package["optional-dependencies"]["identify"]


# ------------------------------------------------------------------------------------------------------ submission

def test_submission_as_text_xfasta_and_json(make, runner):
    c = make()
    for headers, body in ((TEXT, fasta(("a", SEQ))), ({"Content-Type": "text/x-fasta; charset=utf-8"}, fasta(("b", SEQ))),
                          ({"Content-Type": "application/json"}, json.dumps({"fasta": fasta(("c", SEQ))}))):
        r = c.post("/api/jobs", content=body, headers=headers)
        assert r.status_code == 202, r.text
        j = r.json()
        assert j["status"] == "queued" and j["queries"] == 1 and j["release"] == "v1.7.0"
        assert j["urls"] == {"status": f"/api/jobs/{j['id']}", "verdicts_json": f"/api/jobs/{j['id']}/verdicts.json",
                             "nearest_tsv": f"/api/jobs/{j['id']}/nearest.tsv",
                             "verdicts_tsv": f"/api/jobs/{j['id']}/verdicts.tsv"}
        assert r.headers["Location"] == j["urls"]["status"]
        assert r.headers["Cache-Control"] == "no-store"
        wait_for(c, j["id"], "done")
    assert [q.split()[0] for q in runner.calls] == [">a", ">b", ">c"]


@pytest.mark.parametrize("field,value", [("reference_set", "E6"), ("max_nearest", 1.5), ("max_nearest", True),
                                         ("evalue", 0), ("min_identity", 101)])
def test_invalid_nearest_parameters_return_a_clear_error(make, field, value):
    c = make()
    response = c.post("/api/jobs", json={"fasta": fasta(("a", SEQ)), field: value})
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_nearest_search" and field in response.json()["detail"]


def test_multipart_search_parameters_are_passed_to_runner(make, runner):
    c = make()
    fields = {"fasta": fasta(("a", SEQ)), "reference_set": "E2", "max_nearest": "2",
              "min_identity": "90", "evalue": "0.001"}
    response = c.post("/api/jobs", files={k: (None, v) for k, v in fields.items()})
    assert response.status_code == 202
    wait_for(c, response.json()["id"], "done")
    assert runner.searches == [NearestSearch("E2", 2, 0.001, 90)]


@pytest.mark.parametrize("encode", ["multipart", "urlencoded"])
def test_blank_optional_form_fields_use_the_defaults(make, runner, encode):
    c = make()
    fields = {"fasta": fasta(("a", SEQ)), "reference_set": "E3", "max_nearest": "", "evalue": "", "min_identity": ""}
    if encode == "multipart":
        response = c.post("/api/jobs", files={k: (None, v) for k, v in fields.items()})
    else:
        response = c.post("/api/jobs", data=fields)
    assert response.status_code == 202, response.text
    wait_for(c, response.json()["id"], "done")
    assert runner.searches == [NearestSearch("E3")]


@pytest.mark.parametrize(("encoding", "tm_value", "nearest_value", "expected"), [
    ("json", False, False, {"tm": False, "nearest": False}),
    ("json", True, True, {"tm": True, "nearest": True}),
    ("form", "true", "false", {"tm": True, "nearest": False}),
    ("multipart", "", "on", {"tm": False, "nearest": True}),
])
def test_job_options_are_stored_and_passed_to_the_runner(make, runner, encoding, tm_value, nearest_value, expected):
    c = make()
    fields = {"fasta": fasta(("a", SEQ)), "tm": tm_value, "nearest": nearest_value,
              "reference_set": "E2", "max_nearest": "2", "evalue": "0.001", "min_identity": "60"}
    if encoding == "multipart":
        r = c.post("/api/jobs", files={key: (None, value) for key, value in fields.items()})
    elif encoding == "form":
        r = c.post("/api/jobs", data=fields)
    else:
        r = c.post("/api/jobs", json=fields)
    assert r.status_code == 202, r.text
    job_id = r.json()["id"]
    status = wait_for(c, job_id, "done")
    directory = c.app.state.service.store.path(job_id)
    assert ("nearest_tsv" in r.json()["urls"]) == expected["nearest"]
    assert ("nearest_tsv" in status["urls"]) == expected["nearest"]
    assert "alignment_faa" not in r.json()["urls"]
    assert ("alignment_faa" in status["urls"]) == expected["nearest"]
    assert status["options"] == json.loads((directory / "status.json").read_text())["options"] == expected
    assert runner.options == [J.JobOptions(**expected)]
    assert (directory / "nearest.tsv").exists() == expected["nearest"]
    assert (directory / "alignment.faa").exists() == expected["nearest"]
    if not expected["nearest"]:
        assert c.get(f"/api/jobs/{job_id}/alignment.faa").status_code == 404


@pytest.mark.parametrize(("field", "value"), [("tm", "true"), ("tm", 1), ("nearest", None), ("nearest", [])])
def test_json_job_options_reject_non_booleans(make, field, value):
    r = make().post("/api/jobs", json={"fasta": fasta(("q", SEQ)), field: value})
    assert r.status_code == 400 and r.json()["error"] == "bad_request" and field in r.json()["detail"]


@pytest.mark.parametrize(("field", "value"), [("tm", "True"), ("nearest", "0"), ("nearest", "off")])
def test_form_job_options_reject_unknown_values(make, field, value):
    r = make().post("/api/jobs", data={"fasta": fasta(("q", SEQ)), field: value})
    assert r.status_code == 400 and r.json()["error"] == "bad_request" and field in r.json()["detail"]


def test_a_finished_job_without_nearest_tsv_does_not_advertise_it(make):
    c = make()
    j = submit(c).json()["id"]
    assert "nearest_tsv" in wait_for(c, j, "done")["urls"]
    (c.app.state.settings.data / "jobs" / j / "nearest.tsv").unlink()   # as for a job finished before PR 2
    (c.app.state.settings.data / "jobs" / j / "alignment.faa").unlink()
    urls = c.get(f"/api/jobs/{j}").json()["urls"]
    assert set(urls) == {"status", "verdicts_json", "verdicts_tsv"}


def test_alignment_is_served_for_completed_jobs_and_deleted_with_the_job(make, runner):
    runner.gate.clear()
    c = make()
    job = submit(c).json()
    path = f"/api/jobs/{job['id']}/alignment.faa"
    assert c.get(path).status_code == 404
    runner.gate.set()
    status = wait_for(c, job["id"], "done")
    assert status["urls"]["alignment_faa"] == path
    response = c.get(path)
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/plain")
    assert response.headers["cache-control"] == "no-store"
    assert response.text == ">q1|query start=1\nABC\n"
    assert c.delete(job["urls"]["status"]).status_code == 204
    assert c.get(path).status_code == 404
    assert not (c.app.state.settings.data / "jobs" / job["id"] / "alignment.faa").exists()


def test_old_jobs_without_options_default_to_both_enabled(make):
    c = make()
    job_id = submit(c).json()["id"]
    assert wait_for(c, job_id, "done")["options"] == {"tm": True, "nearest": True}
    path = c.app.state.service.store.path(job_id) / "status.json"
    data = json.loads(path.read_text())
    del data["options"]
    path.write_text(json.dumps(data))
    assert c.get(f"/api/jobs/{job_id}").json()["options"] == {"tm": True, "nearest": True}


def test_running_job_status_reads_progress_and_handles_bad_files(make, runner):
    runner.gate.clear()
    c = make()
    job_id = submit(c).json()["id"]
    url = f"/api/jobs/{job_id}"
    try:
        assert wait_for(c, job_id, "running")["stage"] is None
        directory = c.app.state.service.store.path(job_id) / "work"
        directory.mkdir(exist_ok=True)
        progress = directory / "progress.json"
        for invalid in ("{broken", "null", '{"step": "1", "of": 3}'):
            progress.write_text(invalid)
            assert c.get(url).json()["stage"] is None
        stage = {"step": 2, "of": 5, "stage": "placement", "label": "Placing on the reference tree"}
        progress.write_text(json.dumps(stage))
        assert c.get(url).json()["stage"] == stage
    finally:
        runner.gate.set()
    assert "stage" not in wait_for(c, job_id, "done")


def test_queries_faa_returns_the_stored_fasta_until_deleted_or_expired(make, runner, clock):
    runner.gate.clear()
    c = make()
    try:
        wrapped = f">q1 desc\r\n{SEQ[:20]}\r\n{SEQ[20:]}\r\n"
        job_id = submit(c, wrapped).json()["id"]
        url = f"/api/jobs/{job_id}/queries.faa"
        r = c.get(url)
        assert r.status_code == 200 and r.text == f">q1 desc\n{SEQ}\n"
        assert r.headers["Content-Type"] == "text/plain; charset=utf-8" and r.headers["Cache-Control"] == "no-store"
    finally:
        runner.gate.set()
    wait_for(c, job_id, "done")
    assert c.get(url).status_code == 200
    assert c.delete(f"/api/jobs/{job_id}").status_code == 204
    assert c.get(url).status_code == 404
    expired = submit(c).json()["id"]
    clock.advance(days=7)
    assert c.get(f"/api/jobs/{expired}/queries.faa").status_code == 404


def test_delete_removes_a_queued_job_and_rejects_unknown_ids(make, runner):
    runner.gate.clear()
    c = make()
    try:
        first = submit(c, fasta(("first", SEQ))).json()["id"]
        wait_for(c, first, "running")
        queued = submit(c, fasta(("second", SEQ))).json()["id"]
        last = submit(c, fasta(("last", SEQ))).json()["id"]
        url = f"/api/jobs/{queued}"
        assert c.get(f"/api/jobs/{last}").json()["position"] == 2
        r = c.delete(url)
        assert r.status_code == 204 and r.content == b""
        assert c.get(f"/api/jobs/{last}").json()["position"] == 1
        assert not c.app.state.service.store.path(queued).exists()
        assert c.delete(url).status_code == c.delete(f"/api/jobs/{J.new_id()}").status_code == 404
    finally:
        runner.gate.set()
    wait_for(c, last, "done")
    assert len(runner.calls) == 2


def test_the_queries_are_written_one_line_per_sequence(make, runner):
    c = make()
    wrapped = f">q1 desc\r\n{SEQ[:20]}\r\n{SEQ[20:]} \r\n\r\n>q2\n{SEQ.lower()}*\n"
    j = submit(c, wrapped).json()
    wait_for(c, j["id"], "done")
    assert j["queries"] == 2
    assert runner.calls[-1] == f">q1 desc\n{SEQ}\n>q2\n{SEQ.lower()}*\n"


@pytest.mark.parametrize("ctype", [None, "text/html"])
def test_other_media_types_are_refused_with_415(make, ctype):
    c = make()
    r = submit(c, headers={"Content-Type": ctype} if ctype else {})
    assert r.status_code == 415 and r.json()["error"] == "unsupported_media_type"


def test_more_than_1_mb_is_refused_with_413(make):
    c = make()
    n = 1_000_000 // 1000 + 1
    big = "".join(f">s{i}\n{'M' * 1000}\n" for i in range(n))
    assert len(big) > 1_000_000
    for headers, body in ((TEXT, big), ({"Content-Type": "application/json"}, json.dumps({"fasta": big}))):
        r = c.post("/api/jobs", content=body, headers=headers)
        assert r.status_code == 413 and r.json()["error"] == "too_large"
    # a JSON body just under the cap whose FASTA is over 1 MB
    over = ">a\n" + "M" * 1_000_000 + "\n"
    r = c.post("/api/jobs", content=json.dumps({"fasta": over}), headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    assert not list((c.app.state.settings.data / "jobs").iterdir())


def test_a_chunked_body_without_content_length_is_capped_while_it_is_read(make):
    c = make()
    sent = []

    def chunks(total, piece=64 * 1024):
        yield b">a\n"
        while sum(sent) < total:
            sent.append(piece)
            yield b"M" * piece

    r = c.post("/api/jobs", content=chunks(4_000_000), headers=TEXT)   # a generator: Transfer-Encoding: chunked
    assert r.status_code == 413 and r.json()["error"] == "too_large"
    assert r.request.headers.get("transfer-encoding") == "chunked" and "content-length" not in r.request.headers
    assert not list((c.app.state.settings.data / "jobs").iterdir())
    small = (f">q{i}\n{SEQ}\n".encode() for i in range(3))
    assert c.post("/api/jobs", content=small, headers=TEXT).status_code == 202


@pytest.mark.parametrize("records,code", [
    ([(f"s{i}", SEQ) for i in range(501)], "too_many_sequences"),
    ([("short", "M" * 29)], "sequence_too_short"),
    ([("long", "M" * 5001)], "sequence_too_long"),
    ([("gappy", SEQ[:20] + "--" + SEQ[20:])], "invalid_residues"),
    ([("digits", SEQ + "12")], "invalid_residues"),
    ([("dna", "ATGGCTAGCTAGGATCGATCGTAGCTAGCTAGCTAGGCTAGCTAGCGATCGA")], "nucleotide_sequence"),
    ([("rna", "AUGGCUAGCUAGGAUCGAUCGUAGCUAGCUAGCUAGGCUAGCUAGCGAUCGA")], "nucleotide_sequence"),
    ([("dup", SEQ), ("dup", SEQ)], "duplicate_id"),
    ([("stars", "***")], "empty_sequence"),
])
def test_invalid_queries_are_refused_with_400_naming_the_id_not_the_sequence(make, records, code):
    c = make()
    r = submit(c, fasta(*records))
    assert r.status_code == 400 and r.json()["error"] == code, r.text
    detail = r.json()["detail"]
    if code != "too_many_sequences":
        assert repr(records[-1][0]) in detail
    for _, s in records:
        assert s[:12] not in detail
    assert c.get("/api/health").json()["queue_length"] == 0


@pytest.mark.parametrize("text,code", [
    ("", "no_sequences"), ("\n\n", "no_sequences"), (SEQ + "\n", "invalid_fasta"),
    (f">\n{SEQ}\n", "empty_id"), (f">   \n{SEQ}\n", "empty_id"), (">q1\n", "empty_sequence"),
    (f">a\x00b\n{SEQ}\n", "invalid_fasta"), (f">a\x0cb desc\n{SEQ}\n", "invalid_fasta"),
    (f">a\x1bb\n{SEQ}\n", "invalid_fasta"), (f">a\u2028\n{SEQ}\n", "invalid_fasta"),
    (f">a\n{SEQ[:20]}\x0b{SEQ[20:]}\n", "invalid_residues"), (f">a\n{SEQ}\x00\n", "invalid_residues"),
])
def test_malformed_fasta_is_refused_with_400(make, text, code):
    r = submit(make(), text)
    assert r.status_code == 400 and r.json()["error"] == code


def test_a_tab_in_a_header_is_allowed(make, runner):
    c = make()
    j = submit(c, f">q1\tdescription\n{SEQ}\n").json()
    wait_for(c, j["id"], "done")
    assert runner.calls[-1] == f">q1\tdescription\n{SEQ}\n"


def test_the_length_and_count_limits_are_inclusive(make):
    c = make()
    assert submit(c, fasta(("min", "M" * 30), ("max", "M" * 5000))).status_code == 202
    assert submit(c, fasta(*[(f"s{i}", SEQ) for i in range(500)])).status_code == 202


def test_bad_json_and_bad_utf8_are_refused_with_400(make):
    c = make()
    nested = "[" * 100_000 + "]" * 100_000   # deep enough for a RecursionError in the JSON decoder
    for body in ("{", "[]", json.dumps({"fasta": 3}), json.dumps({"sequences": ">a\nMMM"}), nested,
                 '{"fasta": ' + nested + "}"):
        r = c.post("/api/jobs", content=body, headers={"Content-Type": "application/json"})
        assert r.status_code == 400 and r.json()["error"] == "bad_request"
    r = c.post("/api/jobs", content=b">a\n\xff\xfe" + SEQ.encode(), headers=TEXT)
    assert r.status_code == 400 and r.json()["error"] == "invalid_fasta"
    r = c.post("/api/jobs", content=json.dumps({"fasta": f">a\ud800\n{SEQ}\n"}),
               headers={"Content-Type": "application/json"})
    assert r.status_code == 400 and r.json()["error"] == "invalid_fasta"


def test_limits_come_from_the_environment(tmp_path):
    s = Settings.from_env({"MRDB_DATA": str(tmp_path), "MRDB_MAX_SEQUENCES": "3", "MRDB_MIN_LENGTH": "10",
                           "MRDB_MAX_LENGTH": "100", "MRDB_MAX_FASTA_BYTES": "2000", "MRDB_RATE_LIMIT": "2",
                           "MRDB_QUEUE_LIMIT": "4", "MRDB_RETENTION_DAYS": "1", "MRDB_TRUSTED_PROXIES": "10.0.0.0/8 ::1",
                           "MRDB_CORS_ORIGINS": "https://a.example, https://b.example", "MRDB_JOB_TIMEOUT": "60", "MRDB_TM_MAX": "5", "MRDB_TM_MAX_LENGTH": "800"})
    assert (s.max_sequences, s.min_length, s.max_length, s.max_fasta_bytes, s.rate_limit, s.queue_limit,
            s.retention_days, s.job_timeout, s.tm_max, s.tm_max_length) == (3, 10, 100, 2000, 2, 4, 1, 60, 5, 800)
    assert s.trusted_proxies == ("10.0.0.0/8", "::1") and s.cors_origins == ("https://a.example", "https://b.example")
    d = Settings.from_env({})
    assert (d.max_sequences, d.min_length, d.max_length, d.max_fasta_bytes, d.rate_limit, d.queue_limit,
            d.retention_days, d.job_timeout, d.tm_max, d.tm_max_length, d.release, d.trusted_proxies, d.cors_origins) == \
        (500, 30, 5000, 1_000_000, 10, 20, 7, 1800, 50, 1500, "v2.2.0", (), ("https://congjianl.github.io",))
    proteome = Settings.from_env({"MRDB_PROTEOME_MAX_DOMAIN": "9", "MRDB_PROTEOME_FAILED_PER_HOUR": "12",
                                  "MRDB_PROTEOME_UPLOAD_TIMEOUT": "75"})
    assert (proteome.proteome_limits.max_domain, proteome.proteome_failed_per_hour,
            proteome.proteome_upload_timeout) == (9, 12, 75)


# ------------------------------------------------------------------------------------------------------ rate limit

def test_ten_submissions_per_hour_per_address(make, clock):
    c = make()
    for _ in range(10):
        assert submit(c).status_code == 202
    r = submit(c)
    assert r.status_code == 429 and r.json()["error"] == "rate_limited"
    assert 0 < int(r.headers["Retry-After"]) <= 3600
    other = TestClient(c.app, client=("203.0.113.9", 1))   # another address is not limited
    assert submit(other).status_code == 202
    clock.advance(seconds=3601)
    assert submit(c).status_code == 202


def test_refused_submissions_do_not_count(make):
    c = make()
    for _ in range(15):
        assert submit(c, ">a\nMM\n").status_code == 400
    assert submit(c).status_code == 202


def test_forwarded_for_is_ignored_unless_the_peer_is_a_trusted_proxy(make):
    c = make(client=("192.0.2.10", 1))   # not a trusted proxy: every request is 192.0.2.10
    for i in range(10):
        assert submit(c, headers={**TEXT, "X-Forwarded-For": f"203.0.113.{i}"}).status_code == 202
    assert submit(c, headers={**TEXT, "X-Forwarded-For": "203.0.113.200"}).status_code == 429


def test_forwarded_for_from_a_trusted_proxy_names_the_client(tmp_path, make):
    c = make(client=("172.30.0.2", 1), trusted_proxies=("172.30.0.0/24",), data=tmp_path / "d2")
    for _ in range(10):
        assert submit(c, headers={**TEXT, "X-Forwarded-For": "203.0.113.5"}).status_code == 202
    assert submit(c, headers={**TEXT, "X-Forwarded-For": "203.0.113.5"}).status_code == 429
    assert submit(c, headers={**TEXT, "X-Forwarded-For": "203.0.113.6"}).status_code == 202


class Req:
    def __init__(self, peer, xff=()):
        self.client = type("C", (), {"host": peer})()
        self.headers = type("H", (), {"getlist": lambda self, k: list(xff)})()


def test_client_ip_rules():
    import ipaddress
    nets = (ipaddress.ip_network("172.30.0.0/24"), ipaddress.ip_network("127.0.0.1/32"))
    assert client_ip(Req("192.0.2.1", ["203.0.113.5"]), nets) == "192.0.2.1"        # untrusted peer
    assert client_ip(Req("172.30.0.2", ["203.0.113.5"]), ()) == "172.30.0.2"         # no proxies configured
    assert client_ip(Req("172.30.0.2", ["203.0.113.5"]), nets) == "203.0.113.5"
    # a client cannot prepend an address: the right-most untrusted one counts
    assert client_ip(Req("172.30.0.2", ["1.1.1.1, 203.0.113.5"]), nets) == "203.0.113.5"
    assert client_ip(Req("172.30.0.2", ["1.1.1.1", "203.0.113.5, 127.0.0.1"]), nets) == "203.0.113.5"
    assert client_ip(Req("172.30.0.2", ["junk, 203.0.113.5"]), nets) == "203.0.113.5"
    assert client_ip(Req("172.30.0.2", ["203.0.113.5, junk"]), nets) == "172.30.0.2"
    assert client_ip(Req("172.30.0.2", []), nets) == "172.30.0.2"
    assert client_ip(Req("172.30.0.2", ["172.30.0.3"]), nets) == "172.30.0.2"
    # one address in any spelling is one rate-limit bucket
    v6 = (ipaddress.ip_network("::1/128"),)
    assert client_ip(Req("::1", ["2001:DB8:0:0::1"]), v6) == client_ip(Req("::1", ["2001:db8::1"]), v6) == "2001:db8::1"


def test_rate_limiter_window(clock):
    rl = RateLimiter(2, clock)
    assert rl.acquire("a")[0] == 0
    clock.advance(seconds=600)
    assert rl.acquire("a")[0] == 0
    assert rl.retry_after("a") == 3000 and rl.retry_after("b") == 0
    assert rl.acquire("a") == (3000, None)   # refused: nothing recorded
    clock.advance(seconds=3000)
    assert rl.retry_after("a") == 0


def test_rate_limiter_acquire_is_atomic_and_release_gives_the_slot_back(clock):
    from concurrent.futures import ThreadPoolExecutor
    rl = RateLimiter(10, clock)
    barrier = threading.Barrier(50)

    def go(_):
        barrier.wait()
        return rl.acquire("a")

    with ThreadPoolExecutor(50) as ex:
        got = list(ex.map(go, range(50)))
    ok = [stamp for wait, stamp in got if wait == 0]
    assert len(ok) == 10 and all(w > 0 and s is None for w, s in got if s is None)
    rl.release("a", ok[0])
    assert rl.retry_after("a") == 0 and rl.acquire("a")[0] == 0 and rl.retry_after("a") > 0


def test_rate_limiter_drops_expired_addresses_and_a_zero_limit_refuses_all(clock):
    rl = RateLimiter(10, clock)
    rl.PRUNE_AT = 100
    for i in range(500):
        rl.acquire(f"198.51.100.{i % 250}-{i}")
    assert rl.addresses() > 100
    clock.advance(seconds=3601)
    rl.acquire("203.0.113.1")
    assert rl.addresses() == 1
    zero = RateLimiter(0, clock)
    assert zero.retry_after("a") == 3600 and zero.acquire("a") == (3600, None)


def test_a_zero_rate_limit_refuses_every_submission(make):
    r = submit(make(rate_limit=0))
    assert r.status_code == 429 and r.headers["Retry-After"] == "3600"


def test_concurrent_submissions_from_one_address_cannot_pass_the_limit(make, runner):
    """All requests pass the early check together (as when they arrive at once); the atomic acquire right before
    queueing still lets only 10 through."""
    from concurrent.futures import ThreadPoolExecutor
    runner.gate.clear()
    c = make(queue_limit=100)
    c.app.state.limiter.retry_after = lambda ip: 0   # every request passes the fast path
    barrier = threading.Barrier(16)

    def go(_):
        barrier.wait()
        return submit(c).status_code

    with ThreadPoolExecutor(16) as ex:
        codes = list(ex.map(go, range(16)))
    runner.gate.set()
    assert sorted(codes) == [202] * 10 + [429] * 6
    assert len(list((c.app.state.settings.data / "jobs").iterdir())) == 10


def test_concurrent_submissions_without_patching_stay_within_the_limit(make):
    from concurrent.futures import ThreadPoolExecutor
    c = make(queue_limit=100)
    with ThreadPoolExecutor(20) as ex:
        codes = list(ex.map(lambda _: submit(c).status_code, range(20)))
    assert sorted(codes) == [202] * 10 + [429] * 10


def test_a_submission_refused_by_a_full_queue_uses_no_quota(make, runner):
    """The queue fills between the early check and queueing: the rate-limit slot is given back."""
    runner.gate.clear()
    c = make(rate_limit=3, queue_limit=1)
    first = submit(c).json()["id"]
    wait_for(c, first, "running")
    second = submit(c).json()["id"]                 # 2 of 3 used; the queue is now full
    c.app.state.service.full = lambda: False        # as if the queue filled after the early check
    for _ in range(3):
        r = submit(c)
        assert r.status_code == 503 and r.json()["error"] == "busy"
    runner.gate.set()
    wait_for(c, second, "done")
    assert submit(c).status_code == 202             # the 3rd slot is still free
    assert submit(c).status_code == 429


# ----------------------------------------------------------------------------------------------------------- queue

def test_a_full_queue_gives_503_busy(make, runner):
    runner.gate.clear()
    c = make(queue_limit=2, rate_limit=100)
    first = submit(c).json()["id"]
    wait_for(c, first, "running")
    a, b = submit(c).json(), submit(c).json()
    assert (a["position"], b["position"]) == (1, 2)
    r = submit(c)
    assert r.status_code == 503 and r.json()["error"] == "busy" and int(r.headers["Retry-After"]) > 0
    assert "local option" in r.json()["detail"]
    h = c.get("/api/health").json()
    assert (h["queue_length"], h["running"], h["accepting_jobs"]) == (2, 1, False)
    runner.gate.set()
    for j in (first, a["id"], b["id"]):
        wait_for(c, j, "done")
    assert submit(c).status_code == 202


# ------------------------------------------------------------------------------------------------------- lifecycle

def test_job_lifecycle_queued_running_done(make, runner, clock):
    runner.gate.clear()
    c = make()
    j = submit(c, fasta(("q1", SEQ), ("q2", SEQ))).json()
    second = submit(c).json()
    s = wait_for(c, j["id"], "running")
    assert s["started"] and s["finished"] is None and s["position"] is None
    q = c.get(f"/api/jobs/{second['id']}").json()
    assert q["status"] == "queued" and q["position"] == 1 and q["started"] is None
    for name in ("verdicts.json", "verdicts.tsv"):
        r = c.get(f"/api/jobs/{j['id']}/{name}")
        assert r.status_code == 409 and r.json()["error"] == "not_done"
        assert c.get(f"/api/jobs/{second['id']}/{name}").status_code == 409
    runner.gate.set()
    s = wait_for(c, j["id"], "done")
    assert s["queries"] == 2 and s["error"] is None
    iso = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
    for k in ("submitted", "started", "finished", "expires"):
        assert iso.fullmatch(s[k]), k
    assert s["submitted"] == "2026-12-01T12:00:00Z" and s["expires"] == "2026-12-08T12:00:00Z"
    rj = c.get(f"/api/jobs/{j['id']}/verdicts.json")
    assert rj.status_code == 200 and rj.headers["content-type"].startswith("application/json")
    assert rj.content == (c.app.state.settings.data / "jobs" / j["id"] / "verdicts.json").read_bytes()
    rt = c.get(f"/api/jobs/{j['id']}/verdicts.tsv")
    assert rt.status_code == 200 and rt.headers["content-type"].startswith("text/tab-separated-values")
    assert rt.text == "query\tdetection\nq1\ttype_I_rhodopsin\n"
    assert all(not w.exists() for w in runner.workdirs)   # the per-job work directory is removed


def test_a_failed_job_reports_a_user_safe_error(make, runner):
    runner.fail = "identification took longer than 15 minutes and was stopped"
    c = make()
    j = submit(c).json()
    s = wait_for(c, j["id"], "failed")
    assert s["error"] == runner.fail and s["finished"]
    assert c.get(f"/api/jobs/{j['id']}/verdicts.json").status_code == 409
    d = c.app.state.settings.data / "jobs" / j["id"]
    assert not (d / "verdicts.json").exists() and not (d / "work").exists()


def test_an_unexpected_runner_error_fails_the_job_without_its_message(make, runner):
    runner.crash = True
    c = make()
    j = submit(c).json()
    s = wait_for(c, j["id"], "failed")
    assert s["error"] == J.INTERNAL_ERROR and MARKER_ID not in json.dumps(s)
    assert submit(c).status_code == 202   # the worker keeps running


def test_storage_failure_does_not_log_the_job_id_or_leave_a_partial_job(make, monkeypatch, caplog):
    c = make(rate_limit=1)
    store = c.app.state.service.store
    full_id = J.new_id()

    def write_failure(job):
        raise OSError(28, "No space left on device", str(store.path(job.id) / "status.json"))

    with monkeypatch.context() as m:
        m.setattr(J, "new_id", lambda: full_id)
        m.setattr(store, "save", write_failure)
        r = submit(c)
        assert r.status_code == 500 and r.json()["error"] == "internal"
    assert not store.path(full_id).exists()
    assert full_id not in caplog.text and full_id not in r.text
    assert submit(c).status_code == 202


def test_a_new_job_always_reports_its_queue_position(make):
    c = make(rate_limit=100)
    for _ in range(30):   # on an idle server the worker takes each job at once
        j = submit(c).json()
        assert j["status"] == "queued" and isinstance(j["position"], int) and j["position"] >= 1
        wait_for(c, j["id"], "done")


def test_a_verdict_file_gone_from_disk_gives_the_same_404(make):
    c = make()
    j = submit(c).json()["id"]
    wait_for(c, j, "done")
    (c.app.state.settings.data / "jobs" / j / "verdicts.json").unlink()
    r = c.get(f"/api/jobs/{j}/verdicts.json")
    unknown = c.get(f"/api/jobs/{J.new_id()}/verdicts.json")
    assert r.status_code == unknown.status_code == 404 and r.content == unknown.content


def test_there_is_no_job_listing(make):
    c = make()
    submit(c)
    r = c.get("/api/jobs")
    assert r.status_code in (404, 405) and "id" not in r.text


# ----------------------------------------------------------------------------------------------- 404s and expiry

def test_unknown_malformed_and_expired_ids_give_identical_404s(make, clock):
    c = make()
    j = submit(c).json()
    wait_for(c, j["id"], "done")
    clock.advance(days=7)   # expires exactly 7 days after submission; not yet deleted from disk
    assert (c.app.state.settings.data / "jobs" / j["id"]).is_dir()
    ids = [j["id"], J.new_id(), "short", "..%2F..%2Fetc", "a" * 32 + "x"]
    for suffix in ("", "/verdicts.json", "/verdicts.tsv"):
        rs = [c.get(f"/api/jobs/{i}{suffix}") for i in ids]
        assert {r.status_code for r in rs} == {404}
        assert len({r.content for r in rs}) == 1, [r.content for r in rs]
        assert len({tuple(sorted((k, v) for k, v in r.headers.items() if k != "date")) for r in rs}) == 1


def test_expired_jobs_are_deleted_by_cleanup(make, clock):
    c = make()
    old = submit(c).json()["id"]
    wait_for(c, old, "done")
    clock.advance(days=6, hours=23)
    new = submit(c).json()["id"]
    wait_for(c, new, "done")
    svc = c.app.state.service
    assert svc.cleanup() == 0
    clock.advance(hours=1)
    assert svc.cleanup() == 1
    root = c.app.state.settings.data / "jobs"
    assert not (root / old).exists() and (root / new).exists()
    stray = root / J.new_id()   # a directory without a status is deleted once it is old
    stray.mkdir()
    os.utime(stray, (clock.now.timestamp() - 8 * 86400,) * 2)
    assert svc.cleanup() == 1 and not stray.exists()


def test_cleanup_runs_on_startup(tmp_path, make, clock):
    store = J.JobStore(tmp_path / "data")
    job = store.create(fasta(("q1", SEQ)), 1, "v1.7.0", clock.now - timedelta(days=8), timedelta(days=7))
    make()
    time.sleep(0.2)
    assert not store.path(job.id).exists()


# --------------------------------------------------------------------------------------------------------- restart

def test_restart_requeues_queued_and_running_jobs_once(tmp_path, make, runner, clock):
    store = J.JobStore(tmp_path / "data")
    t = clock.now - timedelta(minutes=10)
    search = NearestSearch("E2", 4, 0.1, 75)
    queued = store.create(fasta(("a", SEQ)), 1, "v1.7.0", t, timedelta(days=7), nearest_search=search)
    once = store.create(fasta(("b", SEQ)), 1, "v1.7.0", t - timedelta(minutes=1), timedelta(days=7))
    once.status, once.started, once.attempts = J.RUNNING, J.iso(t), 1
    store.save(once)
    twice = store.create(fasta(("c", SEQ)), 1, "v1.7.0", t, timedelta(days=7))
    twice.status, twice.started, twice.attempts = J.RUNNING, J.iso(t), 2
    store.save(twice)
    done = store.create(fasta(("d", SEQ)), 1, "v1.7.0", t, timedelta(days=7))
    done.status = J.DONE
    store.save(done)
    (store.path(done.id) / "run.log").write_text(MARKER_ID)
    for job in (once, twice):   # what the interrupted runs left behind
        d = store.path(job.id)
        (d / "work").mkdir()
        (d / "work" / "e1.dmnd").write_text("x")
        (d / "verdicts.tsv.part").write_text("x")
        (d / "verdicts.json.part").write_text("x")
    c = make()
    assert wait_for(c, once.id, "done")
    assert wait_for(c, queued.id, "done")
    f = wait_for(c, twice.id, "failed")
    assert f["error"] == J.RESTART_ERROR
    assert [x.split()[0] for x in runner.calls] == [">b", ">a"]   # submission order; done jobs are not rerun
    assert runner.searches == [NearestSearch(), search]
    assert store.load(once.id).attempts == 2
    assert not (store.path(done.id) / "run.log").exists()
    d = store.path(twice.id)
    assert not (d / "work").exists() and not list(d.glob("*.part"))


@pytest.mark.parametrize(("release", "digest"), [("v1.6.2", None), ("v1.7.0", "cd" * 32)])
def test_restart_fails_a_job_submitted_against_a_different_bundle(tmp_path, make, runner, clock, release, digest):
    store = J.JobStore(tmp_path / "data")
    job = store.create(fasta(("old", SEQ)), 1, release, clock.now, timedelta(days=7), digest)
    assert wait_for(make(), job.id, "failed")["error"] == J.RELEASE_ERROR
    assert runner.calls == []


def test_a_runner_result_from_a_different_bundle_is_never_published(make, runner):
    runner.output_manifest_sha256 = "cd" * 32
    c = make()
    job = submit(c).json()
    assert wait_for(c, job["id"], "failed")["error"] == J.RELEASE_ERROR
    assert c.get(job["urls"]["verdicts_json"]).status_code == 409
    assert c.get(job["urls"]["verdicts_tsv"]).status_code == 409


# ------------------------------------------------------------------------------------------------------------- IDs

def test_job_ids_have_at_least_128_bits_and_are_url_safe(make):
    assert J.ID_BYTES * 8 >= 128
    ids = {J.new_id() for _ in range(2000)}
    assert len(ids) == 2000 and all(J.ID_RE.fullmatch(i) for i in ids)
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{32}", i) for i in ids)
    c = make()
    j = submit(c).json()["id"]
    assert J.ID_RE.fullmatch(j) and (c.app.state.settings.data / "jobs" / j).is_dir()


# ------------------------------------------------------------------------------------------------------------ CORS

def test_cors_allows_only_the_configured_origins(make):
    c = make()
    pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
    ok = c.options("/api/jobs", headers={"Origin": "https://congjianl.github.io", **pre})
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == "https://congjianl.github.io"
    assert set(ok.headers["access-control-allow-methods"].replace(" ", "").split(",")) == {"GET", "POST", "DELETE"}
    bad = c.options("/api/jobs", headers={"Origin": "https://evil.example", **pre})
    assert bad.status_code == 400 and "access-control-allow-origin" not in bad.headers
    delete = c.options("/api/jobs", headers={"Origin": "https://congjianl.github.io",
                                             "Access-Control-Request-Method": "DELETE"})
    assert delete.status_code == 200
    g = c.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in g.headers
    g = c.get("/api/health", headers={"Origin": "https://congjianl.github.io"})
    assert g.headers["access-control-allow-origin"] == "https://congjianl.github.io"
    r = submit(c, headers={**TEXT, "Origin": "https://congjianl.github.io"})
    assert r.status_code == 202 and "Location" in r.headers["access-control-expose-headers"]
    assert "access-control-allow-credentials" not in r.headers


# --------------------------------------------------------------------------------------------------------- privacy

CLIENT_LOGGERS = ("httpx", "httpcore")   # the test's own HTTP client, not the server


def server_records(records):
    return [r for r in records if not r.name.startswith(CLIENT_LOGGERS)]


def assert_no_marker(records):
    for rec in server_records(records):
        text = " ".join([rec.getMessage(), str(rec.args), rec.exc_text or "", str(rec.exc_info or "")])
        assert MARKER_ID not in text and MARKER_SEQ not in text, text


def test_no_sequence_or_query_id_in_any_log_record(make, runner, caplog):
    caplog.set_level(logging.DEBUG)
    c = make()
    good = fasta((MARKER_ID, MARKER_SEQ))
    j = submit(c, good).json()
    wait_for(c, j["id"], "done")
    c.get(f"/api/jobs/{j['id']}/verdicts.json")
    for bad in (fasta((MARKER_ID, MARKER_SEQ), (MARKER_ID, MARKER_SEQ)), fasta((MARKER_ID, MARKER_SEQ + "123")),
                fasta((MARKER_ID, "M" * 5001)), MARKER_SEQ):
        assert submit(c, bad).status_code == 400
    c.post("/api/jobs", content=json.dumps({"fasta": good, "x": MARKER_ID}), headers={"Content-Type": "application/json"})
    runner.crash = True
    j = submit(c, good).json()
    wait_for(c, j["id"], "failed")
    assert caplog.records   # the server does log, just never this
    assert_no_marker(caplog.records)
    assert all(j["id"] not in r.getMessage() for r in server_records(caplog.records))   # only a short prefix of job IDs


class LiveServer:
    """A real Uvicorn server on a free local port, with the server's own settings (uvicorn_config)."""

    def __init__(self, app):
        import uvicorn
        self.cfg = uvicorn_config(app, "127.0.0.1", 0)
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.base = f"http://127.0.0.1:{self.sock.getsockname()[1]}"
        self.server = uvicorn.Server(self.cfg)

    def __enter__(self):
        import httpx
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [self.sock]}, daemon=True)
        self.thread.start()
        end = time.time() + 10
        while not self.server.started and time.time() < end:
            time.sleep(0.05)
        assert self.server.started
        # trust_env=False: an HTTP_PROXY in the environment must not route 127.0.0.1 through a proxy
        self.http = httpx.Client(base_url=self.base, trust_env=False, timeout=10)
        return self.http

    def __exit__(self, *exc):
        self.http.close()
        self.server.should_exit = True
        self.thread.join(10)


def test_uvicorn_runs_without_access_log_or_proxy_header_rewriting(tmp_path, runner, caplog):
    """A real Uvicorn server on a local port: its records, too, never carry the query."""
    caplog.set_level(logging.DEBUG)
    live = LiveServer(create_app(Settings(data=tmp_path / "data"), runner=runner))
    assert live.cfg.access_log is False and live.cfg.proxy_headers is False and live.cfg.log_config is None
    with live as http:
        r = http.post(f"/api/jobs?{MARKER_ID}", content=fasta((MARKER_ID, MARKER_SEQ)), headers=TEXT)
        assert r.status_code == 202
        jid = r.json()["id"]
        end = time.time() + 10
        while http.get(f"/api/jobs/{jid}").json()["status"] != "done" and time.time() < end:
            time.sleep(0.05)
        assert http.get(f"/api/jobs/{jid}/verdicts.tsv").status_code == 200
    names = {r.name for r in caplog.records}
    assert "uvicorn.access" not in names
    assert_no_marker(caplog.records)


def test_over_uvicorn_forwarded_for_counts_only_from_a_trusted_proxy(tmp_path, runner):
    """Uvicorn passes the socket peer through unchanged; the app alone decides whether X-Forwarded-For counts."""
    untrusted = create_app(Settings(data=tmp_path / "a", rate_limit=1), runner=runner)
    with LiveServer(untrusted) as http:   # the peer 127.0.0.1 is not trusted: both requests are 127.0.0.1
        assert submit(http, headers={**TEXT, "X-Forwarded-For": "203.0.113.1"}).status_code == 202
        assert submit(http, headers={**TEXT, "X-Forwarded-For": "203.0.113.2"}).status_code == 429
    trusted = create_app(Settings(data=tmp_path / "b", rate_limit=1, trusted_proxies=("127.0.0.1",)), runner=runner)
    with LiveServer(trusted) as http:   # 127.0.0.1 is the trusted proxy: the forwarded address is the client
        assert submit(http, headers={**TEXT, "X-Forwarded-For": "203.0.113.1"}).status_code == 202
        assert submit(http, headers={**TEXT, "X-Forwarded-For": "203.0.113.2"}).status_code == 202
        assert submit(http, headers={**TEXT, "X-Forwarded-For": "203.0.113.1"}).status_code == 429


# ---------------------------------------------------------------------------------------------------------- runner

def fake_python(tmp_path, body):
    p = tmp_path / "fakepython"
    p.write_text("#!/bin/sh\n" + body + "\n")
    p.chmod(0o755)
    return str(p)


def make_runner(tmp_path, body, timeout=60):
    r = SubprocessRunner("v1.7.0", threads=2, timeout=timeout, python=fake_python(tmp_path, body))
    r._info = dict(RELEASE, bundle_dir=str(tmp_path / "bundle"))
    return r


def test_the_runner_runs_mrdb_identify_on_the_served_bundle_without_logging(tmp_path, capfd):
    r = make_runner(tmp_path, f'echo "$@" > "$(dirname "$0")/args"; echo "$@"; echo "{MARKER_SEQ}" >&2; exit 0')
    r.run(tmp_path / "q.faa", tmp_path / "v.tsv", tmp_path / "v.json", tmp_path / "w")
    assert (tmp_path / "args").read_text().split() == [
        "-m", "mrdb_identify", str(tmp_path / "q.faa"), "-o", str(tmp_path / "v.tsv"), "--json",
        str(tmp_path / "v.json"), "--release", str(tmp_path / "bundle"), "--threads", "2", "--workdir",
        str(tmp_path / "w"), "--reference-set", "E5", "--max-nearest", "10", "--evalue", "1e-05", "--tm", "tmbed", "--tm-max", "50",
        "--tm-max-length", "1500", "--progress", str(tmp_path / "w" / "progress.json"),
        "--alignment-out", str(tmp_path / "w" / "alignment.faa")]
    assert capfd.readouterr() == ("", "")
    assert not list(tmp_path.rglob("*.log"))


def test_the_runner_omits_alignment_output_when_nearest_search_is_disabled(tmp_path):
    r = make_runner(tmp_path, "exit 0")
    args = r.command(tmp_path / "q.faa", tmp_path / "v.tsv", tmp_path / "v.json", tmp_path / "w",
                     options=J.JobOptions(nearest=False))
    assert "--no-nearest" in args and "--alignment-out" not in args


def test_a_failing_run_raises_a_message_without_its_output(tmp_path):
    r = make_runner(tmp_path, f'echo "{MARKER_ID}" >&2; exit 3')
    with pytest.raises(J.RunFailed) as e:
        r.run(tmp_path / "q.faa", tmp_path / "v.tsv", tmp_path / "v.json", tmp_path / "w")
    assert "exit status 3" in str(e.value) and MARKER_ID not in str(e.value)


def test_a_run_over_the_timeout_is_stopped_with_its_children(tmp_path):
    pidfile = tmp_path / "child.pid"
    r = make_runner(tmp_path, f'sleep 60 & echo $! > "{pidfile}"; wait', timeout=1)
    t0 = time.time()
    with pytest.raises(J.RunFailed) as e:
        r.run(tmp_path / "q.faa", tmp_path / "v.tsv", tmp_path / "v.json", tmp_path / "w")
    assert time.time() - t0 < 30 and "longer than" in str(e.value)
    time.sleep(0.2)
    assert gone(int(pidfile.read_text()))


def test_the_timeout_message_says_seconds_or_minutes(tmp_path):
    from mrdb_server.runner import duration
    assert (duration(1), duration(45), duration(60), duration(90), duration(900)) == \
        ("1 second", "45 seconds", "1 minute", "90 seconds", "15 minutes")
    r = make_runner(tmp_path, "sleep 30", timeout=1)
    with pytest.raises(J.RunFailed, match="longer than 1 second and"):
        r.run(tmp_path / "q.faa", tmp_path / "v.tsv", tmp_path / "v.json", tmp_path / "w")


def gone(pid):
    """True when `pid` has exited. A killed process whose parent has not reaped it yet (a zombie, e.g. under a
    container's PID 1) counts as gone."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z"
    except OSError:
        return False


def test_cancel_kills_the_running_identification_and_refuses_new_ones(tmp_path):
    pidfile = tmp_path / "child.pid"
    r = make_runner(tmp_path, f'sleep 60 & echo $! > "{pidfile}"; wait')
    errors = []

    def run():
        try:
            r.run(tmp_path / "q.faa", tmp_path / "v.tsv", tmp_path / "v.json", tmp_path / "w")
        except Exception as e:
            errors.append(e)

    t = threading.Thread(target=run)
    t.start()
    end = time.time() + 10
    while not pidfile.exists() or not pidfile.read_text().strip():
        assert time.time() < end
        time.sleep(0.02)
    r.cancel()
    t.join(10)
    assert not t.is_alive() and len(errors) == 1 and isinstance(errors[0], J.Cancelled)
    time.sleep(0.2)
    assert gone(int(pidfile.read_text()))
    with pytest.raises(J.Cancelled):
        r.run(tmp_path / "q.faa", tmp_path / "v.tsv", tmp_path / "v.json", tmp_path / "w")


def test_delete_kills_the_running_job_process_group_and_the_next_job_finishes(make, tmp_path):
    child_file = tmp_path / "child.pid"
    leader_file = tmp_path / "leader.pid"
    result = json.dumps({"bundle": {"manifest_sha256": RELEASE["manifest_sha256"]}, "verdicts": []})
    runner = make_runner(tmp_path, f'''
if [ ! -e "{child_file}" ]; then
    echo "$$" > "{leader_file}"
    sleep 60 &
    echo "$!" > "{child_file}"
    wait
else
    printf 'query\\n' > "$5"
    printf 'query\\n' > "${{5%/*}}/verdicts_nearest.tsv"
    printf '%s\\n' '{result}' > "$7"
fi
''')
    c = make(runner=runner)
    first = submit(c).json()["id"]
    end = time.monotonic() + 5
    while not child_file.exists() or not child_file.read_text().strip():
        assert time.monotonic() < end
        time.sleep(0.02)
    second = submit(c).json()["id"]
    assert c.delete(f"/api/jobs/{first}").status_code == 204
    assert not c.app.state.service.store.path(first).exists()
    assert c.get(f"/api/jobs/{first}/queries.faa").status_code == 404
    assert wait_for(c, second, "done")["error"] is None
    while not all(gone(int(path.read_text())) for path in (leader_file, child_file)):
        assert time.monotonic() < end
        time.sleep(0.02)


@pytest.fixture
def paused_delete(make, tmp_path, monkeypatch):
    pidfile = tmp_path / "leader.pid"
    runner = make_runner(tmp_path, f'echo "$$" > "{pidfile}"; exec sleep 60')
    runner._info["reference_sets"] = {"E1": 76}
    client = make(runner=runner)
    job_id = submit(client).json()["id"]
    end = time.monotonic() + 5
    while not pidfile.exists() or not pidfile.read_text().strip():
        assert time.monotonic() < end
        time.sleep(0.02)
    entered, release = threading.Event(), threading.Event()
    signals = []
    killpg = os.killpg

    def slow_kill(pid, sig):
        signals.append(pid)
        entered.set()
        release.wait(10)
        killpg(pid, sig)

    monkeypatch.setattr(runner_module.os, "killpg", slow_kill)
    url = f"/api/jobs/{job_id}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(client.delete, url)
        try:
            assert entered.wait(5)
            yield client, job_id, url, pool, first, release, signals
        finally:
            release.set()


def test_concurrent_deletes_signal_a_running_job_once(paused_delete, monkeypatch):
    client, job_id, url, pool, first, release, signals = paused_delete
    service = client.app.state.service
    get = service.get
    second_entered = threading.Event()

    def observe_lookup(id):
        if id == job_id:
            second_entered.set()
        return get(id)

    monkeypatch.setattr(service, "get", observe_lookup)
    second = pool.submit(client.delete, url)
    assert second_entered.wait(5)
    assert not second.done()
    release.set()
    assert sorted([first.result(5).status_code, second.result(5).status_code]) == [204, 404]
    assert len(signals) == 1
    assert not service.store.path(job_id).exists()


def test_health_and_submission_continue_while_delete_waits(paused_delete):
    client, _, _, pool, first, release, _ = paused_delete
    assert pool.submit(client.get, "/api/health").result(5).status_code == 200
    assert pool.submit(submit, client).result(5).status_code == 202
    assert not first.done()
    release.set()
    assert first.result(5).status_code == 204


def test_kill_group_tolerates_finished_groups_and_permission_errors(monkeypatch):
    signalled, waited = [], []

    def killpg(pid, sig):
        signalled.append(pid)
        raise PermissionError() if pid == 2 else ProcessLookupError()

    monkeypatch.setattr(runner_module.os, "killpg", killpg)
    runner_module.kill_group(SimpleNamespace(pid=1, returncode=0, wait=lambda: waited.append(1)))
    runner_module.kill_group(SimpleNamespace(pid=2, returncode=None, wait=lambda: waited.append(2)))
    runner_module.kill_group(SimpleNamespace(pid=3, returncode=None, wait=lambda: waited.append(3)))
    assert signalled == [2, 3] and waited == [2, 3]


@pytest.mark.skipif(not hasattr(os, "waitid"), reason="needs os.waitid (Linux) to wait without reaping")
def test_tools_left_running_by_a_finished_identification_are_killed(tmp_path):
    pidfile = tmp_path / "straggler.pid"
    script = tmp_path / "fake.sh"
    script.write_text(f'#!/bin/sh\nsleep 60 &\necho $! > "{pidfile}"\nexit 0\n')
    script.chmod(0o755)
    p = subprocess.Popen([str(script)], start_new_session=True)
    end = time.time() + 10
    while not runner_module.exited(p) and time.time() < end:
        time.sleep(0.05)
    runner_module.kill_group(p)
    assert p.returncode == 0
    straggler = int(pidfile.read_text())
    end = time.time() + 5
    while time.time() < end:
        try:
            os.kill(straggler, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        raise AssertionError("the background tool outlived the identification")


def test_stopping_the_server_kills_the_running_job_which_runs_again_after_a_restart(tmp_path, clock, runner):
    pidfile = tmp_path / "child.pid"
    slow = make_runner(tmp_path, f'sleep 60 & echo $! > "{pidfile}"; wait')
    data = tmp_path / "data"
    c = TestClient(create_app(Settings(data=data), runner=slow, clock=clock), client=("198.51.100.7", 1))
    c.__enter__()
    j = submit(c).json()["id"]
    wait_for(c, j, "running")
    end = time.time() + 10
    while not pidfile.exists() or not pidfile.read_text().strip():
        assert time.time() < end
        time.sleep(0.02)
    t0 = time.time()
    c.__exit__(None, None, None)   # lifespan shutdown: JobService.stop() cancels the run
    assert time.time() - t0 < 5
    time.sleep(0.2)
    assert gone(int(pidfile.read_text()))
    d = data / "jobs" / j
    status = json.loads((d / "status.json").read_text())
    assert (status["status"], status["attempts"], status["finished"]) == ("running", 1, None)
    assert not (d / "work").exists() and not list(d.glob("*.part"))
    c2 = TestClient(create_app(Settings(data=data), runner=runner, clock=clock))
    with c2:
        assert wait_for(c2, j, "done")["error"] is None
    assert json.loads((d / "status.json").read_text())["attempts"] == 2


def test_without_a_bundle_the_runner_is_unavailable(tmp_path, monkeypatch):
    monkeypatch.setenv("MRDB_CACHE", str(tmp_path / "empty"))
    with pytest.raises(Unavailable, match="mrdb-identify fetch v1.7.0"):
        SubprocessRunner("v1.7.0").release()
    with pytest.raises(Unavailable):
        SubprocessRunner(str(tmp_path)).release()   # a directory that is not a bundle


def test_mrdb_server_help_needs_no_bundle():
    import subprocess
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO / "identify" / "src"), str(REPO / "src"), str(REPO / "server" / "src")]),
               MRDB_CACHE="/nonexistent")
    r = subprocess.run([sys.executable, "-m", "mrdb_server", "--help"], capture_output=True, text=True, env=env)
    assert r.returncode == 0 and "mrdb-server" in r.stdout
