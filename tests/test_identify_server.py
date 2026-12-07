"""The identification server (server/, docs/adr/0002) with a fake runner: no tools, bundle or database needed.

Covers every submission limit and its error code, the rate limit per client IP and when X-Forwarded-For is trusted,
the queue limit, the job lifecycle, identical 404s for unknown and expired jobs, expiry, restart recovery, job IDs,
CORS, and that no sequence or query ID reaches a log record. tests/test_identify_server_e2e.py runs the real runner.

Needs fastapi, uvicorn, httpx (server/pyproject.toml); skipped without them.
"""
import json
import logging
import os
import re
import socket
import sys
import threading
import time
import tomllib
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
for p in (REPO / "src", REPO / "server" / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
warnings.filterwarnings("ignore", message=".*httpx2.*")   # starlette 1.10 TestClient prefers httpx2; httpx works
from fastapi.testclient import TestClient  # noqa: E402

from mrdb_server import __version__ as SERVER_VERSION  # noqa: E402
from mrdb_server import jobs as J  # noqa: E402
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

    def release(self):
        if not self.available:
            raise Unavailable("no bundle")
        return RELEASE

    def run(self, queries, out_tsv, out_json, workdir, log_path):
        self.calls.append(Path(queries).read_text())
        Path(workdir).mkdir(parents=True, exist_ok=True)
        (Path(workdir) / "scratch").write_text("x")
        self.workdirs.append(Path(workdir))
        assert self.gate.wait(20)
        if self.crash:
            raise RuntimeError(f"crash with {MARKER_ID}")
        if self.fail:
            raise J.RunFailed(self.fail)
        Path(out_tsv).write_text("query\tdetection\nq1\ttype_I_rhodopsin\n")
        Path(out_json).write_text(json.dumps({"format": "microrhododb-identify-verdicts", "verdicts": []}) + "\n")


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


# ---------------------------------------------------------------------------------------------------------- health

def test_health_reports_release_bundle_and_queue(make):
    c = make()
    r = c.get("/api/health")
    assert r.status_code == 200
    h = r.json()
    from microrhododb.api import __version__
    assert h == {"status": "ok", "accepting_jobs": True, "dataset_release": "1.7.0", "release_tag": "v1.7.0",
                 "bundle_manifest_sha256": "ab" * 32, "package_version": __version__, "server_version": SERVER_VERSION,
                 "queue_length": 0, "running": 0, "queue_limit": 20}


def test_without_a_bundle_health_and_submission_say_unavailable(make):
    c = make(runner=FakeRunner(available=False))
    h = c.get("/api/health")
    assert h.status_code == 503 and h.json()["status"] == "unavailable" and not h.json()["accepting_jobs"]
    r = submit(c)
    assert r.status_code == 503 and r.json()["error"] == "unavailable" and int(r.headers["Retry-After"]) > 0


def test_server_version_equals_the_package_it_serves():
    from microrhododb.api import __version__
    py = tomllib.loads((REPO / "server" / "pyproject.toml").read_text())["project"]
    assert SERVER_VERSION == py["version"] == __version__
    assert f"microrhododb=={__version__}" in py["dependencies"]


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
                             "verdicts_tsv": f"/api/jobs/{j['id']}/verdicts.tsv"}
        assert r.headers["Location"] == j["urls"]["status"]
        assert r.headers["Cache-Control"] == "no-store"
        wait_for(c, j["id"], "done")
    assert [q.split()[0] for q in runner.calls] == [">a", ">b", ">c"]


def test_the_queries_are_written_one_line_per_sequence(make, runner):
    c = make()
    wrapped = f">q1 desc\r\n{SEQ[:20]}\r\n{SEQ[20:]} \r\n\r\n>q2\n{SEQ.lower()}*\n"
    j = submit(c, wrapped).json()
    wait_for(c, j["id"], "done")
    assert j["queries"] == 2
    assert runner.calls[-1] == f">q1 desc\n{SEQ}\n>q2\n{SEQ.lower()}*\n"


@pytest.mark.parametrize("ctype", [None, "application/x-www-form-urlencoded", "multipart/form-data", "text/html"])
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
])
def test_malformed_fasta_is_refused_with_400(make, text, code):
    r = submit(make(), text)
    assert r.status_code == 400 and r.json()["error"] == code


def test_the_length_and_count_limits_are_inclusive(make):
    c = make()
    assert submit(c, fasta(("min", "M" * 30), ("max", "M" * 5000))).status_code == 202
    assert submit(c, fasta(*[(f"s{i}", SEQ) for i in range(500)])).status_code == 202


def test_bad_json_and_bad_utf8_are_refused_with_400(make):
    c = make()
    for body in ("{", "[]", json.dumps({"fasta": 3}), json.dumps({"sequences": ">a\nMMM"})):
        r = c.post("/api/jobs", content=body, headers={"Content-Type": "application/json"})
        assert r.status_code == 400 and r.json()["error"] == "bad_request"
    r = c.post("/api/jobs", content=b">a\n\xff\xfe" + SEQ.encode(), headers=TEXT)
    assert r.status_code == 400 and r.json()["error"] == "invalid_fasta"


def test_limits_come_from_the_environment(tmp_path):
    s = Settings.from_env({"MRDB_DATA": str(tmp_path), "MRDB_MAX_SEQUENCES": "3", "MRDB_MIN_LENGTH": "10",
                           "MRDB_MAX_LENGTH": "100", "MRDB_MAX_FASTA_BYTES": "2000", "MRDB_RATE_LIMIT": "2",
                           "MRDB_QUEUE_LIMIT": "4", "MRDB_RETENTION_DAYS": "1", "MRDB_TRUSTED_PROXIES": "10.0.0.0/8 ::1",
                           "MRDB_CORS_ORIGINS": "https://a.example, https://b.example", "MRDB_JOB_TIMEOUT": "60"})
    assert (s.max_sequences, s.min_length, s.max_length, s.max_fasta_bytes, s.rate_limit, s.queue_limit,
            s.retention_days, s.job_timeout) == (3, 10, 100, 2000, 2, 4, 1, 60)
    assert s.trusted_proxies == ("10.0.0.0/8", "::1") and s.cors_origins == ("https://a.example", "https://b.example")
    d = Settings.from_env({})
    assert (d.max_sequences, d.min_length, d.max_length, d.max_fasta_bytes, d.rate_limit, d.queue_limit,
            d.retention_days, d.job_timeout, d.release, d.trusted_proxies, d.cors_origins) == \
        (500, 30, 5000, 1_000_000, 10, 20, 7, 900, "v1.7.0", (), ("https://congjianl.github.io",))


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


def test_rate_limiter_window(clock):
    rl = RateLimiter(2, clock)
    rl.hit("a")
    clock.advance(seconds=600)
    rl.hit("a")
    assert rl.retry_after("a") == 3000 and rl.retry_after("b") == 0
    clock.advance(seconds=3000)
    assert rl.retry_after("a") == 0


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
    queued = store.create(fasta(("a", SEQ)), 1, "v1.7.0", t, timedelta(days=7))
    once = store.create(fasta(("b", SEQ)), 1, "v1.7.0", t - timedelta(minutes=1), timedelta(days=7))
    once.status, once.started, once.attempts = J.RUNNING, J.iso(t), 1
    store.save(once)
    twice = store.create(fasta(("c", SEQ)), 1, "v1.7.0", t, timedelta(days=7))
    twice.status, twice.started, twice.attempts = J.RUNNING, J.iso(t), 2
    store.save(twice)
    done = store.create(fasta(("d", SEQ)), 1, "v1.7.0", t, timedelta(days=7))
    done.status = J.DONE
    store.save(done)
    c = make()
    assert wait_for(c, once.id, "done")
    assert wait_for(c, queued.id, "done")
    f = wait_for(c, twice.id, "failed")
    assert f["error"] == J.RESTART_ERROR
    assert [x.split()[0] for x in runner.calls] == [">b", ">a"]   # submission order; done jobs are not rerun
    assert store.load(once.id).attempts == 2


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
    assert set(ok.headers["access-control-allow-methods"].replace(" ", "").split(",")) == {"GET", "POST"}
    bad = c.options("/api/jobs", headers={"Origin": "https://evil.example", **pre})
    assert bad.status_code == 400 and "access-control-allow-origin" not in bad.headers
    delete = c.options("/api/jobs", headers={"Origin": "https://congjianl.github.io",
                                             "Access-Control-Request-Method": "DELETE"})
    assert delete.status_code == 400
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


def test_uvicorn_runs_without_access_log_or_proxy_header_rewriting(tmp_path, runner, caplog):
    """A real Uvicorn server on a local port: its records, too, never carry the query."""
    import httpx
    import uvicorn
    caplog.set_level(logging.DEBUG)
    app = create_app(Settings(data=tmp_path / "data"), runner=runner)
    cfg = uvicorn_config(app, "127.0.0.1", 0)
    assert cfg.access_log is False and cfg.proxy_headers is False and cfg.log_config is None
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(cfg)
    t = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    t.start()
    try:
        end = time.time() + 10
        while not server.started and time.time() < end:
            time.sleep(0.05)
        base = f"http://127.0.0.1:{port}"
        r = httpx.post(f"{base}/api/jobs?{MARKER_ID}", content=fasta((MARKER_ID, MARKER_SEQ)), headers=TEXT)
        assert r.status_code == 202
        jid = r.json()["id"]
        end = time.time() + 10
        while httpx.get(f"{base}/api/jobs/{jid}").json()["status"] != "done" and time.time() < end:
            time.sleep(0.05)
        assert httpx.get(f"{base}/api/jobs/{jid}/verdicts.tsv").status_code == 200
    finally:
        server.should_exit = True
        t.join(10)
    names = {r.name for r in caplog.records}
    assert "uvicorn.access" not in names
    assert_no_marker(caplog.records)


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


def test_the_runner_runs_mrdb_identify_on_the_served_bundle(tmp_path):
    r = make_runner(tmp_path, 'echo "$@" > "$(dirname "$0")/args"; echo "q-secret" ; exit 0')
    r.run(tmp_path / "q.faa", tmp_path / "v.tsv", tmp_path / "v.json", tmp_path / "w", tmp_path / "run.log")
    assert (tmp_path / "args").read_text().split() == [
        "-m", "microrhododb.identify", str(tmp_path / "q.faa"), "-o", str(tmp_path / "v.tsv"), "--json",
        str(tmp_path / "v.json"), "--release", str(tmp_path / "bundle"), "--threads", "2", "--workdir",
        str(tmp_path / "w")]
    assert (tmp_path / "run.log").read_text() == "q-secret\n"


def test_a_failing_run_raises_a_message_without_its_output(tmp_path):
    r = make_runner(tmp_path, f'echo "{MARKER_ID}" >&2; exit 3')
    with pytest.raises(J.RunFailed) as e:
        r.run(tmp_path / "q.faa", tmp_path / "v.tsv", tmp_path / "v.json", tmp_path / "w", tmp_path / "run.log")
    assert "exit status 3" in str(e.value) and MARKER_ID not in str(e.value)


def test_a_run_over_the_timeout_is_stopped_with_its_children(tmp_path):
    pidfile = tmp_path / "child.pid"
    r = make_runner(tmp_path, f'sleep 60 & echo $! > "{pidfile}"; wait', timeout=1)
    t0 = time.time()
    with pytest.raises(J.RunFailed) as e:
        r.run(tmp_path / "q.faa", tmp_path / "v.tsv", tmp_path / "v.json", tmp_path / "w", tmp_path / "run.log")
    assert time.time() - t0 < 30 and "longer than" in str(e.value)
    child = int(pidfile.read_text())
    time.sleep(0.2)
    with pytest.raises(ProcessLookupError):
        os.kill(child, 0)


def test_without_a_bundle_the_runner_is_unavailable(tmp_path, monkeypatch):
    monkeypatch.setenv("MRDB_CACHE", str(tmp_path / "empty"))
    with pytest.raises(Unavailable, match="mrdb-identify fetch v1.7.0"):
        SubprocessRunner("v1.7.0").release()
    with pytest.raises(Unavailable):
        SubprocessRunner(str(tmp_path)).release()   # a directory that is not a bundle


def test_mrdb_server_help_needs_no_bundle():
    import subprocess
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO / "src"), str(REPO / "server" / "src")]),
               MRDB_CACHE="/nonexistent")
    r = subprocess.run([sys.executable, "-m", "mrdb_server", "--help"], capture_output=True, text=True, env=env)
    assert r.returncode == 0 and "mrdb-server" in r.stdout
