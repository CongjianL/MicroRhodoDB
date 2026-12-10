"""Online equals local (docs/adr/0002): an identification job on the server, with the real runner and the v1.7.0
identification bundle, gives the verdict file and TSV that `mrdb-identify` gives when run directly on that bundle.

Needs the pinned tools (workflow/envs/identify.yml), fastapi/uvicorn/httpx (server/pyproject.toml) and the v1.7.0
bundle, taken from the first of:
    MRDB_CACHE                  a cache with the v1.7.0 bundle installed (`mrdb-identify fetch v1.7.0`)
    MRDB_BUNDLE_ARCHIVE         a local mrdb-identify-bundle_v1.7.0.tar.gz
    work/identify_bundles/      of this checkout (tools/build_identify_bundle.py writes it there)
Skipped when none is present.
"""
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

TAG = "v1.7.0"
QUERIES = REPO / "tests" / "data" / "identify" / "queries.faa"
TOOLS = ("hmmalign", "hmmsearch", "diamond", "mafft", "epa-ng")
pytestmark = pytest.mark.skipif(any(shutil.which(t) is None for t in TOOLS), reason="pinned tools not on PATH")


@pytest.fixture(scope="module")
def bundle_dir(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    try:
        if os.environ.get("MRDB_CACHE") and B.installed(TAG):
            return B.installed(TAG).scorer_root
        archive = os.environ.get("MRDB_BUNDLE_ARCHIVE") or REPO / "work" / "identify_bundles" / B.archive_name(TAG)
        if not Path(archive).is_file():
            pytest.skip(f"no {TAG} identification bundle: set MRDB_CACHE or MRDB_BUNDLE_ARCHIVE")
        mp.setenv("MRDB_CACHE", str(tmp_path_factory.mktemp("cache")))
        return B.fetch(TAG, archive=archive, log=lambda s: None).scorer_root
    finally:
        mp.undo()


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
        assert (health["status"], health["dataset_release"], health["release_tag"]) == ("ok", "1.7.0", TAG)
        assert health["bundle_manifest_sha256"] == B.Bundle.open(bundle_dir).manifest_sha256
        assert manifest["release_tag"] == TAG
        assert health["reference_sets"]["E5"] == 5191
        assert health["tm_predictor"] is None
        assert health["accepting_jobs"] is True
        r = c.post("/api/jobs", data={"fasta": QUERIES.read_text(), "reference_set": "E3", "max_nearest": "3",
                                      "min_identity": "40", "evalue": "0.01"})
        assert r.status_code == 202, r.text
        job = r.json()
        end = time.time() + 15 * 60
        while (s := c.get(f"/api/jobs/{job['id']}").json())["status"] not in ("done", "failed"):
            assert time.time() < end, "the job did not finish in 15 minutes"
            time.sleep(1)
        assert s["status"] == "done", s
        online_json = c.get(f"/api/jobs/{job['id']}/verdicts.json").json()
        for verdict in online_json["verdicts"]:
            if verdict["detection"] == "not_a_rhodopsin":
                assert verdict["tm_status"] == "not_applicable"
            else:
                assert verdict["tm_status"] == "not_run"
                assert verdict["tm_note"]
            assert verdict["tm_helices"] is None
        online_nearest = c.get(job["urls"]["nearest_tsv"]).content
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
    for k in ("verdicts", "nearest_search", "dataset_release", "database_sha256", "bundle"):
        assert online_json[k] == local_json[k], k
    assert online_json["bundle"]["manifest_sha256"] == B.Bundle.open(bundle_dir).manifest_sha256
    assert len(online_json["verdicts"]) == job["queries"] == 5
    assert online_nearest == (local / "v_nearest.tsv").read_bytes()
    assert online_tsv == (local / "v.tsv").read_bytes()
