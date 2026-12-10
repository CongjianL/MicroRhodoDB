"""Reference-set membership, cached FASTA inputs and deterministic nearest-record ranks."""
import hashlib
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "identify/src"))
from mrdb_identify import bundle as B, cli, reference_sets as refs


@pytest.fixture
def bundle(tmp_path):
    root = tmp_path / "bundle"
    root.mkdir()
    db = root / "identify.sqlite"
    with closing(sqlite3.connect(db)) as con:
        con.executescript("""
            create table release_metadata (release, key, value);
            insert into release_metadata values ('1.7.0', 'version', '1.7.0');
            create table v_master (source_acc, mrdb_acc, evidence_level, membership_status,
                                   func_class, clade_id, subclade_id, is_engineered);
            create table protein (source_acc, sequence);
        """)
        for source, acc, level, status, engineered in [
            ("Z", "MRDB000001", "E1", "core", None), ("A", "MRDB000001", "E4", "core", 0),
            ("D", "MRDB000002", "E1", "decoy_or_rejected", 0), ("X", "MRDB000003", "E1", "core", 1),
            ("B", "MRDB000004", "E2", "core", 0), ("C", "MRDB000005", "E3", "core", 0),
        ]:
            con.execute("insert into protein values (?, 'MFG')", (source,))
            con.execute("insert into v_master values (?,?,?,?,null,null,null,?)", (source, acc, level, status, engineered))
        con.commit()
    return B.Bundle(root, root, db, "a" * 64)


@pytest.mark.parametrize("tag", ["v1.6.2", "v1.7.0"])
def test_release_reference_set_sizes(tag):
    bundle = B.installed(tag)
    if bundle is None:
        pytest.skip(f"install the pinned {tag} bundle in MRDB_CACHE")
    with closing(B.connect_ro(bundle.db)) as con:
        assert [len(refs.members(con, level)) for level in refs.LEVELS] == [76, 174, 1306, 2308, 5191]


def test_membership_uses_best_level_and_keeps_all_eligible_source_ids(bundle):
    with closing(B.connect_ro(bundle.db)) as con:
        assert refs.members(con, "E1") == [("MRDB000001", "MFG", "E1", "core", None, None, None, ("A", "Z"))]
        assert [r[0] for r in refs.members(con, "E5")] == ["MRDB000001", "MRDB000004", "MRDB000005"]


def test_exports_are_deterministic_and_equal_cache_inputs(bundle, tmp_path, monkeypatch):
    cache, prebuilt = tmp_path / "build", tmp_path / "prebuilt"
    monkeypatch.setenv("MRDB_REFSET_CACHE", str(cache))
    monkeypatch.setenv("MRDB_CACHE", str(prebuilt))
    monkeypatch.setattr(cli, "resolve", lambda _: bundle)
    monkeypatch.setattr(refs, "diamond_version", lambda: "2.1.10")
    inputs = []

    def makedb(command, check):
        assert command[:3] == ["diamond", "makedb", "--in"]
        inputs.append(Path(command[3]).read_bytes())
        Path(command[5]).write_bytes(b"database")

    monkeypatch.setattr(refs.subprocess, "run", makedb)
    for attempt in ("one", "two"):
        directory = tmp_path / attempt
        assert cli.main(["reference-sets", "--export", str(directory), "--build"]) == 0
        files = sorted(directory.glob("*.faa"))
        assert [f.read_bytes() for f in files] == inputs
        for f in files:
            assert Path(str(f) + ".sha256").read_text() == f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n"
    assert inputs[0] == b">MRDB000001 E1\nMFG\n"
    # The second export reuses the cache. A read-only image can serve the same files.
    shutil.copytree(cache, prebuilt / "reference_sets")
    assert refs.database(bundle, "E1").parent == prebuilt / "reference_sets"
    assert len(inputs) == 5


def test_nearest_sorts_by_bits_then_evalue_then_accession_before_limiting(bundle, tmp_path, monkeypatch):
    monkeypatch.setattr(refs, "database", lambda b, level: tmp_path / "reference.dmnd")
    monkeypatch.setattr(refs, "diamond_version", lambda: "2.1.10")

    def blastp(command, check):
        assert command[command.index("--max-hsps") + 1] == "1"
        assert command[command.index("-k") + 1] == "0"
        assert command[command.index("--id") + 1] == "20"
        Path(command[command.index("-o") + 1]).write_text(
            "q\tMRDB000005\t91\t100\t2e-30\t80\n"
            "q\tMRDB000004\t91\t100\t1e-30\t80\n"
            "other\tMRDB000004\t60\t80\t1e-20\t30\n"
            "other\tMRDB000001\t90\t99\t2e-15\t90\n"
            "q\tMRDB000001\t90.93\t100\t1e-30\t79\n")
    monkeypatch.setattr(refs.subprocess, "run", blastp)
    hits, info = refs.nearest(bundle, "q.faa", refs.NearestSearch("E3", 2, 1e-5, 20), tmp_path, 4)
    assert [r.mrdb_acc for r in hits["q"]] == ["MRDB000001", "MRDB000004"]
    assert (hits["q"][0].identity, hits["q"][0].query_coverage) == (0.9093, 0.79)
    assert [r.mrdb_acc for r in hits["other"]] == ["MRDB000001", "MRDB000004"]
    assert info["reference_set_size"] == 3


@pytest.mark.parametrize("kwargs", [
    {"reference_set": "E0"}, {"max_nearest": 0}, {"max_nearest": 51}, {"max_nearest": 1.5}, {"max_nearest": True},
    {"evalue": 0}, {"evalue": 10.01}, {"evalue": float("nan")}, {"min_identity": -1},
    {"min_identity": 100.1}, {"min_identity": float("inf")},
])
def test_invalid_search_parameters(kwargs):
    with pytest.raises(ValueError):
        refs.NearestSearch(**kwargs)
