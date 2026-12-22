"""Online equals local (docs/adr/0002): an identification job on the server, with the real runner and an
identification bundle (v2.2.0, the release served, and v1.7.0), gives the verdict file and TSV that `mrdb-identify` gives when run directly on that bundle.

Needs the pinned tools (workflow/envs/identify.yml), fastapi/uvicorn/httpx (server/pyproject.toml) and the
bundle, taken from the first of:
    MRDB_CACHE                  a cache with the bundle installed (`mrdb-identify fetch <tag>`)
    MRDB_BUNDLE_ARCHIVE         a local mrdb-identify-bundle_<tag>.tar.gz, or the directory with them
    work/identify_bundles/      of this checkout (tools/build_identify_bundle.py writes it there)
A release is skipped when its bundle is not present.
"""
import gzip
import json
import os
import shutil
import subprocess
import sys
import time
import warnings
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
for p in (REPO / "identify" / "src", REPO / "src", REPO / "server" / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
warnings.filterwarnings("ignore", message=".*httpx2.*")
from fastapi.testclient import TestClient  # noqa: E402

from mrdb_identify import bundle as B  # noqa: E402
from mrdb_server.app import create_app  # noqa: E402
from mrdb_server.settings import Settings  # noqa: E402

E5_RECORDS = {"v2.2.0": 5172, "v1.7.0": 5191}   # release tag -> size of the E5 reference set
QUERIES = REPO / "tests" / "data" / "identify" / "queries.faa"
TOOLS = ("hmmalign", "hmmsearch", "diamond", "mafft", "epa-ng")
pytestmark = pytest.mark.skipif(any(shutil.which(t) is None for t in TOOLS), reason="pinned tools not on PATH")


@pytest.fixture(scope="module", params=E5_RECORDS)
def bundle_dir(request, tmp_path_factory):
    tag = request.param
    mp = pytest.MonkeyPatch()
    try:
        if os.environ.get("MRDB_CACHE") and B.installed(tag):
            return B.installed(tag).scorer_root
        archive = Path(os.environ.get("MRDB_BUNDLE_ARCHIVE") or REPO / "work" / "identify_bundles")
        if archive.is_dir():
            archive /= B.archive_name(tag)
        if archive.name != B.archive_name(tag) or not archive.is_file():
            pytest.skip(f"no {tag} identification bundle: set MRDB_CACHE or MRDB_BUNDLE_ARCHIVE")
        mp.setenv("MRDB_CACHE", str(tmp_path_factory.mktemp("cache")))
        return B.fetch(tag, archive=archive, log=lambda s: None).scorer_root
    finally:
        mp.undo()


def completed_job(client, job):
    end = time.monotonic() + 15 * 60
    while (status := client.get(job["urls"]["status"]).json())["status"] not in ("done", "failed"):
        assert time.monotonic() < end, "the job did not finish in 15 minutes"
        time.sleep(0.1)
    assert status["status"] == "done", status
    return status


def test_online_proteome_uses_the_cli_and_removes_the_upload(bundle_dir, tmp_path):
    settings = Settings(data=tmp_path / "data", release=str(bundle_dir), threads=2, tm="none")
    with TestClient(create_app(settings)) as client:
        uploaded = gzip.compress(QUERIES.read_bytes() + b">short\nMKW\n")
        response = client.post("/api/proteome-jobs", content=uploaded, headers={"Content-Type": "application/gzip"})
        assert response.status_code == 202, response.text
        job = response.json()
        status = completed_job(client, job)
        online = client.get(status["urls"]["verdicts_json"]).json()
        summary = client.get(status["urls"]["summary_json"]).json()
        assert client.get(status["urls"]["alignment_faa"]).status_code == 200
        assert not (settings.data / "jobs" / job["id"] / "proteome.faa").exists()
        assert client.get(f"{status['urls']['status']}/queries.faa").status_code == 404
    assert summary == {
        "total_proteins": 6, "with_domain": 4, "without_domain": 1, "too_short": 1, "too_long": 0,
        "nucleotide_like": 0,
        "novel_family_hits": [{"query": "q_A0A0G4E9A8", "novel_family_hit": "bestrhodopsin"}],
    }
    assert online["alignment_faa"] == "alignment.faa"
    assert online["tm_prediction"]["mode"] == "none"
    assert len(online["verdicts"]) == summary["with_domain"]


def test_online_domain_cap_reports_count_before_downstream_identification(bundle_dir, tmp_path):
    from test_identify_server import wait_for

    settings = Settings(data=tmp_path, release=str(bundle_dir), threads=2, tm="none", proteome_max_domain=2)
    with TestClient(create_app(settings)) as client:
        response = client.post("/api/proteome-jobs", content=QUERIES.read_bytes(),
                               headers={"Content-Type": "text/x-fasta"})
        assert response.status_code == 202, response.text
        job = response.json()
        failed = wait_for(client, job["id"], "failed")
        assert "Found 4 proteins with a rhodopsin domain. The limit is 2." in failed["error"]
        assert "mrdb-identify proteome INPUT.faa -o verdicts.tsv" in failed["error"]
        assert {p.name for p in (tmp_path / "jobs" / job["id"]).iterdir()} == {"status.json"}


def test_an_online_job_equals_a_local_identification(bundle_dir, tmp_path, monkeypatch):
    # the runner starts `python -m mrdb_identify`: from this checkout, as installed in the image
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(REPO / "identify" / "src"), str(REPO / "src"), os.environ.get("PYTHONPATH", "")]))
    monkeypatch.delenv("MRDB_DB", raising=False)
    missing = tmp_path / "missing-tmbed-model"
    monkeypatch.setenv("MRDB_TMBED_MODEL", str(missing))
    app = create_app(Settings(data=tmp_path / "data", release=str(bundle_dir), threads=2, tmbed_model=missing))
    with TestClient(app) as c:
        health = c.get("/api/health").json()
        manifest = json.loads((Path(bundle_dir) / "MANIFEST.json").read_text())
        tag = manifest["release_tag"]
        assert (health["status"], health["dataset_release"], health["release_tag"]) == ("ok", tag[1:], tag)
        assert health["bundle_manifest_sha256"] == B.Bundle.open(bundle_dir).manifest_sha256
        assert health["reference_sets"]["E5"] == E5_RECORDS[tag]
        assert health["tm_predictor"] is None
        assert health["thresholds"] == {"detection": 0.70, "member": 0.86}
        assert {"PF01036.25", "PF18761.8"} <= set(health["models"])
        assert health["accepting_jobs"] is True
        r = c.post("/api/jobs", data={"fasta": QUERIES.read_text(), "reference_set": "E3", "max_nearest": "3",
                                      "min_identity": "40", "evalue": "0.01"})
        assert r.status_code == 202, r.text
        job = r.json()
        status = completed_job(c, job)
        assert status["options"] == {"tm": True, "nearest": True}
        online_json = c.get(f"/api/jobs/{job['id']}/verdicts.json").json()
        assert health["tools"] == {**online_json["tools"], "tm_predictor": None}
        for verdict in online_json["verdicts"]:
            if verdict["detection"] == "not_a_rhodopsin":
                assert verdict["tm_status"] == "not_applicable"
            else:
                assert verdict["tm_status"] == "not_run"
                assert verdict["tm_note"]
            assert verdict["tm_helices"] is None
        online_nearest = c.get(job["urls"]["nearest_tsv"]).content
        alignment = c.get(status["urls"]["alignment_faa"])
        assert alignment.status_code == 200 and online_json["alignment_faa"] == "alignment.faa"
        online_tsv = c.get(f"/api/jobs/{job['id']}/verdicts.tsv").content
        assert not (tmp_path / "data" / "jobs" / job["id"] / "work").exists()

    local = tmp_path / "local"
    local.mkdir()
    subprocess.run([sys.executable, "-m", "mrdb_identify", str(QUERIES), "-o", str(local / "v.tsv"),
                    "--json", str(local / "v.json"), "--release", str(bundle_dir), "--threads", "2",
                    "--reference-set", "E3", "--max-nearest", "3", "--min-identity", "40", "--evalue", "0.01",
                    "--tm", "tmbed", "--tm-max", "50", "--tm-max-length", "1500"],
                   check=True, capture_output=True)
    local_json = json.loads((local / "v.json").read_text())
    for k in ("verdicts", "nearest_search", "dataset_release", "database_sha256", "bundle", "tools", "tm_prediction",
              "detection_threshold", "member_threshold"):
        assert online_json[k] == local_json[k], k
    assert online_json["bundle"]["manifest_sha256"] == B.Bundle.open(bundle_dir).manifest_sha256
    assert len(online_json["verdicts"]) == job["queries"] == 5
    assert online_nearest == (local / "v_nearest.tsv").read_bytes()
    assert local_json["alignment_faa"] == "v_alignment.faa"
    assert alignment.content == (local / "v_alignment.faa").read_bytes()
    assert online_tsv == (local / "v.tsv").read_bytes()


def test_optional_stages_leave_the_identification_and_enabled_nearest_records_identical(bundle_dir, tmp_path):
    settings = Settings(data=tmp_path, release=str(bundle_dir), threads=2, tmbed_model=tmp_path / "missing-model")
    with TestClient(create_app(settings)) as client:
        def run(options):
            response = client.post("/api/jobs", json={"fasta": QUERIES.read_text(), **options})
            assert response.status_code == 202, response.text
            job = response.json()
            status = completed_job(client, job)
            payload = client.get(job["urls"]["verdicts_json"]).json()
            nearest = client.get(f"{job['urls']['status']}/nearest.tsv")
            return status, payload, nearest

        _, baseline, baseline_tsv = run({})
        _, tm_off, tm_off_tsv = run({"tm": False})
        status, both_off, both_off_tsv = run({"tm": False, "nearest": False})
        assert baseline_tsv.status_code == tm_off_tsv.status_code == 200
        assert baseline_tsv.content == tm_off_tsv.content
        assert both_off_tsv.status_code == 404 and "nearest_tsv" not in status["urls"]
        assert both_off["nearest_search"] is both_off["alignment_faa"] is None
        assert both_off["tm_prediction"] == {"mode": "none", "predictor": None, "max_queries": 50, "max_length": 1500}
        assert all(verdict["nearest_records"] is None for verdict in both_off["verdicts"])

    def bytewise_fields(document, omitted_file_fields, omitted_query_fields):
        return json.dumps({**{k: v for k, v in document.items() if k not in omitted_file_fields},
                           "verdicts": [{k: v for k, v in row.items() if k not in omitted_query_fields}
                                        for row in document["verdicts"]]}).encode()

    assert bytewise_fields(tm_off, {"tm_prediction"}, {"tm_note"}) == bytewise_fields(baseline, {"tm_prediction"}, {"tm_note"})
    assert bytewise_fields(both_off, {"nearest_search", "alignment_faa"}, {"nearest_records"}) == bytewise_fields(
        tm_off, {"nearest_search", "alignment_faa"}, {"nearest_records"})
