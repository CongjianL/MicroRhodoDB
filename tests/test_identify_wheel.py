"""The local option without a repository checkout (docs/adr/0002): the package is built as a wheel and installed into
a fresh virtual environment; `mrdb-identify fetch` installs the v1.7.0 bundle from a mirror and `mrdb-identify`
identifies the test queries in a directory outside the repository, with the same verdicts as the checkout.

Environment:
    MRDB_DB    v1.7.0 release database (default releases/v1.7.0/db/microrhododb_v1.7.0.sqlite)

Needs the release database (to build the bundle), the pinned tools on PATH, and the SQLite the bundle pins were made
with (another SQLite may write a slim database with other bytes, which fetch would rightly refuse).
"""
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys

import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(REPO, "identify", "src"))
from mrdb_identify import bundle as B  # noqa: E402

DB = os.environ.get("MRDB_DB", os.path.join(REPO, "releases/v1.7.0/db/microrhododb_v1.7.0.sqlite"))
QUERIES = os.path.join(REPO, "tests", "data", "identify", "queries.faa")
TOOLS = ("hmmalign", "hmmsearch", "diamond", "mafft", "epa-ng")

pytestmark = [
    pytest.mark.skipif(not os.path.exists(DB), reason=f"release database not found: {DB} (set MRDB_DB)"),
    pytest.mark.skipif(any(shutil.which(t) is None for t in TOOLS), reason="pinned tools not on PATH"),
]


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    assert r.returncode == 0, f"{cmd}\n{r.stdout}\n{r.stderr}"
    return r


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    t = tmp_path_factory.mktemp("wheel")
    archive = B.build(os.path.join(REPO, "releases", "v1.7.0"), DB, os.path.join(REPO, "refpkg", "MR_RT_003"),
                      t / "mirror" / "v1.7.0")
    if hashlib.sha256(archive.read_bytes()).hexdigest() != B.known()["v1.7.0"]["sha256"]:
        pytest.skip(f"SQLite {sqlite3.sqlite_version} builds a bundle other than the pinned one")
    src = t / "src"   # build from a copy, so the build leaves nothing in the repository
    src.mkdir()
    for f in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy(os.path.join(REPO, "identify", f), src / f)
    shutil.copytree(os.path.join(REPO, "identify", "src"), src / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
    run([sys.executable, "-m", "pip", "wheel", str(src), "--no-deps", "--no-build-isolation", "-q", "-w", str(t / "dist")])
    (whl,) = (t / "dist").glob("mrdb_identify-*.whl")
    run([sys.executable, "-m", "venv", str(t / "venv")])
    py = t / "venv" / "bin" / "python"
    run([str(py), "-m", "pip", "install", "-q", str(whl)])
    work = t / "work"
    work.mkdir()
    shutil.copy(QUERIES, work / "queries.faa")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "MRDB_DB")}
    env.update(MRDB_CACHE=str(t / "cache"), MRDB_BUNDLE_BASE_URLS=(t / "mirror").as_uri())
    return dict(py=py, bin=t / "venv" / "bin", work=work, env=env, cache=t / "cache")


def test_the_installed_package_is_not_the_checkout(installed):
    r = run([str(installed["py"]), "-I", "-c", "import mrdb_identify.run as r; print(r.__file__); print(r.CHECKOUT)"],
            cwd=installed["work"], env=installed["env"])
    path, checkout = r.stdout.split()
    assert not path.startswith(REPO) and checkout == "None"


def test_fetch_then_identify_outside_the_checkout_gives_the_checkouts_verdicts(installed, tmp_path):
    exe = str(installed["bin"] / "mrdb-identify")
    kw = dict(cwd=installed["work"], env=installed["env"])
    run([exe, "fetch", "v1.7.0"], **kw)
    assert (installed["cache"] / "bundles" / "v1.7.0" / "MANIFEST.json").is_file()
    run([exe, "queries.faa", "--release", "v1.7.0", "-o", "v.tsv", "--json", "v.json"], **kw)
    doc = json.loads((installed["work"] / "v.json").read_text())

    from mrdb_identify import run_identification
    from mrdb_identify.table import verdict_document
    ref = run_identification(QUERIES, db_path=DB, release_dir=os.path.join(REPO, "releases", "v1.7.0"),
                             workdir=str(tmp_path / "ref"))
    want = json.loads(json.dumps(verdict_document(ref.verdicts, ref.db, ref.bundle, ref.nearest_search)))
    assert doc["verdicts"] == want["verdicts"]
    assert (doc["dataset_release"], doc["database_sha256"]) == (want["dataset_release"], want["database_sha256"])
    assert doc["bundle"]["manifest_sha256"] == hashlib.sha256(
        (installed["cache"] / "bundles" / "v1.7.0" / "MANIFEST.json").read_bytes()).hexdigest()
    assert (doc["tool"]["git_commit"], doc["tool"]["git_dirty"]) == (None, None)


def test_wheel_metadata_and_compatibility_import(tmp_path):
    from email.parser import BytesParser
    from pathlib import Path
    from zipfile import ZipFile

    dist = tmp_path / "wheels"
    source = Path(REPO)
    for name, project in (("api", source), ("identify", source / "identify")):
        copy = tmp_path / name
        copy.mkdir()
        for file in ("pyproject.toml", "LICENSE", "README.md"):
            shutil.copy(project / file, copy / file)
        shutil.copytree(project / "src", copy / "src", ignore=shutil.ignore_patterns("*.egg-info", "__pycache__"))
        run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "-w", str(dist), str(copy)])

    def metadata(wheel):
        with ZipFile(wheel) as archive:
            info, = (path for path in archive.namelist() if path.endswith(".dist-info/METADATA"))
            return BytesParser().parsebytes(archive.read(info))

    core, = dist.glob("microrhododb-*.whl")
    identify, = dist.glob("mrdb_identify-*.whl")
    assert metadata(core)["Version"] == "2.1.0"
    assert metadata(identify)["Version"] == "2.1.0"
    assert 'mrdb-identify==2.1.0; extra == "identify"' in metadata(core).get_all("Requires-Dist")
    assert "six>=1.16" in metadata(identify).get_all("Requires-Dist")
    assert all("microrhododb" not in dep for dep in metadata(identify).get_all("Requires-Dist"))

    # Put the built packages ahead of any checkout import paths; block the optional
    # package explicitly to exercise the missing-extra message on developer machines.
    check = """
import sys
sys.path[:0] = sys.argv[1:]
sys.modules["mrdb_identify"] = None
try:
    import microrhododb.identify
except ImportError as exc:
    assert 'pip install "microrhododb[identify]"' in str(exc), exc
else:
    raise AssertionError("missing optional dependency should raise ImportError")
del sys.modules["mrdb_identify"]
from microrhododb.identify import identify, run_identification, NearestSearch
import mrdb_identify
assert identify is mrdb_identify.identify and run_identification is mrdb_identify.run_identification
assert NearestSearch is mrdb_identify.NearestSearch
"""
    target = tmp_path / "installed"
    run([sys.executable, "-m", "pip", "install", "--target", str(target), "--no-deps", str(core), str(identify)])
    run([sys.executable, "-I", "-c", check, str(target)], cwd=tmp_path)
