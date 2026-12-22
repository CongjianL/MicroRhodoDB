"""Identification bundles (identify/src/mrdb_identify/bundle.py, docs/adr/0002): built from a release, checked on
fetch and on open, and identifying exactly as the repository checkout does.

Environment:
    MRDB_DB    v1.7.0 release database (default releases/v1.7.0/db/microrhododb_v1.7.0.sqlite)

The build tests need the release database; the identification test also needs the pinned tools (workflow/envs).
"""
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tarfile

import pytest

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(REPO, "identify", "src"))
from mrdb_identify import bundle as B  # noqa: E402

DB = os.environ.get("MRDB_DB", os.path.join(REPO, "releases/v1.7.0/db/microrhododb_v1.7.0.sqlite"))
RELEASE = os.path.join(REPO, "releases", "v1.7.0")
REFPKG = os.path.join(REPO, "refpkg", "MR_RT_003")
QUERIES = os.path.join(REPO, "tests", "data", "identify", "queries.faa")
TOOLS = ("hmmalign", "hmmsearch", "diamond", "mafft", "epa-ng")
PIN_SQLITE = "3.54.1"   # the SQLite the pins in bundles.json were built with (workflow/envs, osx-arm64)

needs_db = pytest.mark.skipif(not os.path.exists(DB), reason=f"release database not found: {DB} (set MRDB_DB)")
needs_tools = pytest.mark.skipif(any(shutil.which(t) is None for t in TOOLS), reason="pinned tools not on PATH")


@pytest.fixture(scope="module")
def archive(tmp_path_factory):
    if not os.path.exists(DB):
        pytest.skip(f"release database not found: {DB}")
    return B.build(RELEASE, DB, REFPKG, tmp_path_factory.mktemp("bundle"))


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv("MRDB_CACHE", str(tmp_path / "cache"))
    return tmp_path / "cache"


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def unpack(archive, dest):
    with tarfile.open(archive) as t:
        t.extractall(dest, filter="data")
    return dest / archive.name[: -len(".tar.gz")]


# ------------------------------------------------------------------------------------------------------------ build

@needs_db
def test_the_archive_is_a_function_of_its_inputs(archive, tmp_path):
    again = B.build(RELEASE, DB, REFPKG, tmp_path)
    assert sha(again) == sha(archive)


@needs_db
def test_the_archive_equals_the_pinned_one_when_built_with_the_same_sqlite(archive):
    pin = B.known()["v1.7.0"]
    if sqlite3.sqlite_version != PIN_SQLITE:
        pytest.skip(f"SQLite {sqlite3.sqlite_version} may write other bytes than {PIN_SQLITE}")
    assert (archive.name, os.path.getsize(archive), sha(archive)) == (pin["file"], pin["size"], pin["sha256"])


@needs_db
def test_the_manifest_names_the_release_and_the_full_database(archive, tmp_path):
    m = json.loads((unpack(archive, tmp_path) / "MANIFEST.json").read_text())
    assert (m["release_tag"], m["dataset_release"]) == ("v1.7.0", "1.7.0")
    assert m["source_database"] == {"file": os.path.basename(DB), "sha256": sha(DB), "size": os.path.getsize(DB)}


@needs_db
def test_the_slim_database_holds_the_release_rows_unchanged(archive, tmp_path):
    slim = unpack(archive, tmp_path) / B.DB_FILE
    full = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    small = sqlite3.connect(f"file:{slim}?mode=ro", uri=True)
    for t, cols in B.SLIM_TABLES.items():
        q = f"select {', '.join(cols)} from {t} order by {', '.join(cols)}"
        assert small.execute(q).fetchall() == full.execute(q).fetchall(), t
        typed = f"select {', '.join(f'typeof({c})' for c in cols)} from {t} order by {', '.join(cols)}"
        assert small.execute(typed).fetchall() == full.execute(typed).fetchall(), t


# ------------------------------------------------------------------------------------------------------- open, fetch

@needs_db
def test_open_refuses_a_bundle_with_a_changed_file(archive, tmp_path):
    root = unpack(archive, tmp_path)
    B.Bundle.open(root)
    with open(root / "scorer" / "seed_meta.tsv", "a") as f:
        f.write("x\n")
    with pytest.raises(B.BundleError, match="seed_meta.tsv"):
        B.Bundle.open(root)


def mirror(tmp_path, archive, tag="v1.7.0"):
    d = tmp_path / "mirror" / tag
    d.mkdir(parents=True)
    shutil.copyfile(archive, d / archive.name)
    return (tmp_path / "mirror").as_uri()


def pin_to(monkeypatch, archive, tag="v1.7.0"):
    monkeypatch.setattr(B, "known", lambda: {tag: {"file": archive.name, "sha256": sha(archive),
                                                   "size": os.path.getsize(archive)}})


@needs_db
def test_fetch_installs_from_the_first_mirror_that_has_the_pinned_archive(archive, tmp_path, cache, monkeypatch):
    pin_to(monkeypatch, archive)
    monkeypatch.setenv("MRDB_BUNDLE_BASE_URLS", f"{(tmp_path / 'nowhere').as_uri()} {mirror(tmp_path, archive)}")
    b = B.fetch("1.7.0", log=lambda s: None)
    assert b.scorer_root == cache / "bundles" / "v1.7.0"
    assert b.source_db_sha256 == sha(DB)
    assert B.installed("v1.7.0") == b
    assert B.fetch("v1.7.0", log=lambda s: None) == b      # idempotent


@needs_db
def test_fetch_cli_installs_the_pinned_archive_from_a_directory(archive, cache, monkeypatch):
    from mrdb_identify.cli import main
    pin_to(monkeypatch, archive)
    assert main(["fetch", "v1.7.0", "--from", str(archive.parent)]) == 0
    assert B.installed("v1.7.0").scorer_root == cache / "bundles" / "v1.7.0"


@needs_db
def test_fetch_refuses_an_archive_that_differs_from_the_pin(archive, tmp_path, cache, monkeypatch):
    monkeypatch.setattr(B, "known", lambda: {"v1.7.0": {"file": archive.name, "sha256": "0" * 64,
                                                        "size": os.path.getsize(archive)}})
    with pytest.raises(B.BundleError, match="SHA-256"):
        B.fetch("v1.7.0", archive=archive)
    assert B.installed("v1.7.0") is None


@needs_db
def test_fetch_replaces_a_damaged_installation(archive, tmp_path, cache, monkeypatch):
    pin_to(monkeypatch, archive)
    b = B.fetch("v1.7.0", archive=archive)
    (b.scorer / "seeds.faa").write_text(">x\nM\n")
    with pytest.raises(B.BundleError):
        B.installed("v1.7.0")
    assert B.fetch("v1.7.0", archive=archive) == B.installed("v1.7.0")


@needs_db
@pytest.mark.parametrize("bad_manifest", ["{", "[]", '{"format": "microrhododb-identify-bundle", "format_version": "1.0.0"}'])
def test_fetch_replaces_a_malformed_manifest(archive, cache, monkeypatch, bad_manifest):
    pin_to(monkeypatch, archive)
    b = B.fetch("v1.7.0", archive=archive)
    (b.scorer_root / B.MANIFEST).write_text(bad_manifest)
    with pytest.raises(B.BundleError, match="fetch the bundle again"):
        B.installed("v1.7.0")
    assert B.fetch("v1.7.0", archive=archive) == b


def test_fetch_refuses_a_release_without_a_known_bundle(cache):
    with pytest.raises(B.BundleError, match="v0.9.0"):
        B.fetch("v0.9.0")


def test_this_package_version_pins_the_v162_and_v170_bundles():
    assert sorted(B.known()) == ["v1.6.2", "v1.7.0", "v2.1.0", "v2.2.0"]
    assert all(pin["file"] == B.archive_name(tag) for tag, pin in B.known().items())


def test_public_bundle_download_urls(monkeypatch):
    monkeypatch.delenv("MRDB_BUNDLE_BASE_URLS", raising=False)
    assert B.base_urls() == [
        "https://microrhododb.org/downloads",
        "https://github.com/CongjianL/MicroRhodoDB/releases/download",
    ]


@needs_db
@pytest.mark.parametrize("valid_fallback", [True, False])
def test_fetch_verifies_the_project_download_and_github_fallback(archive, cache, monkeypatch, valid_fallback):
    pin_to(monkeypatch, archive)
    monkeypatch.delenv("MRDB_BUNDLE_BASE_URLS", raising=False)
    seen = []

    def download(url, dest):
        seen.append(url)
        shutil.copyfile(archive, dest)
        if url.startswith(B.PROJECT_DOWNLOADS) or not valid_fallback:
            # Corrupt the content without changing the size to exercise the SHA-256 check.
            with dest.open("r+b") as f:
                f.write(b"invalid")

    monkeypatch.setattr(B, "_download", download)
    if valid_fallback:
        assert B.fetch("v1.7.0").scorer_root == cache / "bundles" / "v1.7.0"
    else:
        with pytest.raises(B.BundleError, match="SHA-256") as error:
            B.fetch("v1.7.0")
        assert str(error.value).count("SHA-256") == 2
        assert B.installed("v1.7.0") is None
    assert seen == [f"{base}/v1.7.0/{archive.name}" for base in B.base_urls()]


@needs_db
def test_a_release_tag_means_the_installed_bundle_outside_a_checkout(archive, cache, monkeypatch):
    from mrdb_identify import run
    monkeypatch.setattr(run, "CHECKOUT", None)
    with pytest.raises(FileNotFoundError, match="mrdb-identify fetch v1.7.0"):
        run.resolve("v1.7.0")
    pin_to(monkeypatch, archive)
    b = B.fetch("v1.7.0", archive=archive)
    assert run.resolve("1.7.0") == b
    with pytest.raises(ValueError, match="--db"):
        run.resolve(str(b.scorer_root), db_path=DB)


# --------------------------------------------------------------------------------------------- identification

@needs_db
@needs_tools
def test_a_bundle_identifies_exactly_as_the_checkout(archive, tmp_path):
    from mrdb_identify import run_identification
    from mrdb_identify.table import verdict_document
    root = unpack(archive, tmp_path)
    a = run_identification(QUERIES, db_path=DB, release_dir=RELEASE, workdir=str(tmp_path / "a"))
    b = run_identification(QUERIES, release_dir=str(root), workdir=str(tmp_path / "b"))
    assert b.verdicts == a.verdicts
    da, db = verdict_document(a.verdicts, a.db, a.bundle, a.nearest_search), verdict_document(b.verdicts, b.db, b.bundle, b.nearest_search)
    assert da["bundle"] is None
    assert db["bundle"] == {"format_version": "1.0.0",
                            "manifest_sha256": sha(root / "MANIFEST.json")}
    assert {k: v for k, v in db.items() if k != "bundle"} == {k: v for k, v in da.items() if k != "bundle"}
