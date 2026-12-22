"""Identification against v2 core files: the current-value adapter (bundle.V2_ROWS) and the bundles built from them.

A v2 core file keys every call on the record, and its v_master is a compatibility view that keeps the v1.7.0 values
(docs/adr/0005). Identification must read the current values, from the file itself and from its bundle alike.

Environment:
    MRDB_DB220              v2.2.0 core file (snakemake all_v220); the tests on real data are skipped without it
    MRDB_IDENTIFY_GATE=1    also identify every record against the v2.2.0 bundle (several minutes; pinned tools); with it
                            set, a missing core file or tool fails the run instead of skipping the release checks
"""
import json
import os
import shutil
import sqlite3
import sys
import tarfile
from contextlib import closing
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "identify" / "src"))
from mrdb_identify import bundle as B  # noqa: E402
from mrdb_identify import reference_sets, run  # noqa: E402

CORE = os.environ.get("MRDB_DB220")
SCORER, REFPKG = REPO / "releases" / "v1.7.0", REPO / "refpkg" / "MR_RT_005"
TOOLS = ("hmmalign", "hmmsearch", "diamond", "mafft", "epa-ng")
needs_core = pytest.mark.skipif(not CORE, reason="set MRDB_DB220 to a v2.2.0 core file")
GATE = os.environ.get("MRDB_IDENTIFY_GATE") == "1"


@pytest.mark.skipif(not GATE, reason="opt-in: set MRDB_IDENTIFY_GATE=1")
def test_the_release_gate_has_its_inputs():
    """The release gate is opted into, so its inputs must be there: the checks below skip without them."""
    assert CORE and Path(CORE).is_file(), "set MRDB_DB220 to the v2.2.0 core file"
    assert [t for t in TOOLS if shutil.which(t) is None] == [], "pinned tools not on PATH"

SMALL_CORE = """
    CREATE TABLE release_metadata (key TEXT PRIMARY KEY, value TEXT);
    INSERT INTO release_metadata VALUES ('version', '2.2.0'), ('schema_revision', 'v210.1');
    CREATE TABLE record (mrdb_acc TEXT PRIMARY KEY, sequence TEXT, is_engineered INTEGER);
    INSERT INTO record VALUES ('R1', 'MKAA', 0), ('R2', 'MKCC', 0), ('R3', 'MKDD', 0), ('R4', 'MKEE', 0);
    CREATE TABLE source_entry (source_acc TEXT PRIMARY KEY, mrdb_acc TEXT);
    INSERT INTO source_entry VALUES ('P02945', 'R1'), ('B2', 'R1'), ('C1', 'R2'), ('D1', 'R3'), ('E1', 'R4');
    CREATE TABLE membership (mrdb_acc TEXT PRIMARY KEY, membership_status TEXT);
    INSERT INTO membership VALUES ('R1', 'typeI_member_core'), ('R2', 'typeI_candidate'),
        ('R3', 'heliorhodopsin'), ('R4', 'decoy_or_rejected');
    CREATE TABLE function_call (mrdb_acc TEXT PRIMARY KEY, func_class TEXT, evidence_level TEXT, helixc_motif TEXT);
    INSERT INTO function_call VALUES ('R1', 'proton_pump', 'E1', 'DTD'), ('R2', 'unresolved', 'E5', 'DVQ'),
        ('R3', 'unresolved', 'E5', NULL), ('R4', 'unresolved', 'E5', NULL);
    CREATE TABLE clade_assignment (mrdb_acc TEXT, tree_id TEXT, model TEXT, basis TEXT, clade_id TEXT, clade_label TEXT,
        subclade_id TEXT, subclade_label TEXT, is_current INTEGER);
    INSERT INTO clade_assignment VALUES ('R1', 'MR_RT_005', 'Q_pfam_F_I_R8', 'reference_tip', 'C1', NULL, 'C1.01', NULL, 1),
        ('R1', 'MR_RT_003', 'Q_pfam_F_R9', 'placement', 'OLD', NULL, NULL, NULL, 0),
        ('R2', 'MR_RT_005', 'Q_pfam_F_I_R8', 'placement', NULL, NULL, NULL, NULL, 1),
        ('R2', 'MR_RT_004', 'Q_pfam_F_R9', 'placement', 'OTHER', NULL, NULL, NULL, 0),
        ('R3', 'MR_RT_005', 'Q_pfam_F_I_R8', 'outgroup_tip', NULL, 'outgroup', NULL, NULL, 1),
        ('R4', 'MR_RT_005', 'Q_pfam_F_I_R8', 'placement', NULL, NULL, NULL, NULL, 1);
    CREATE TABLE tree (tree_id TEXT PRIMARY KEY, role TEXT);
    INSERT INTO tree VALUES ('MR_RT_003', 'superseded'), ('MR_RT_004', 'supplementary'), ('MR_RT_005', 'canonical_release');
    CREATE TABLE clade_tip (tree_id TEXT, source_acc TEXT);
    INSERT INTO clade_tip VALUES ('MR_RT_005', 'P02945'), ('MR_RT_003', 'B2');
    CREATE TABLE tree_node (tree_id TEXT, tip_accession TEXT);
    INSERT INTO tree_node VALUES ('MR_RT_005', 'P02945'), ('MR_RT_005', 'D1'), ('MR_RT_003', 'B2'), ('MR_RT_004', 'C1');
    CREATE TABLE record_domain (mrdb_acc TEXT, domain_index INTEGER, model TEXT, retinal_site_residue TEXT,
        retinal_site_position INTEGER, site_source TEXT);
    INSERT INTO record_domain VALUES ('R1', 1, 'PF01036', 'K', 2, 'alignment'), ('R3', 1, 'PF18761', 'K', 3, 'curated');
    CREATE VIEW v_master AS SELECT source_acc, mrdb_acc, 'STALE v1.7.0 VALUE' AS membership_status FROM source_entry;
"""
MASTER = [   # source_acc, mrdb_acc, status, function, level, clade, subclade, motif, engineered
    ("B2", "R1", "typeI_member_core", "proton_pump", "E1", "C1", "C1.01", "DTD", 0),
    ("C1", "R2", "typeI_candidate", "unresolved", "E5", None, None, "DVQ", 0),
    ("D1", "R3", "heliorhodopsin", "unresolved", "E5", None, None, None, 0),
    ("E1", "R4", "decoy_or_rejected", "unresolved", "E5", None, None, None, 0),
    ("P02945", "R1", "typeI_member_core", "proton_pump", "E1", "C1", "C1.01", "DTD", 0)]


@pytest.fixture
def small_core(tmp_path):
    path = tmp_path / "core.sqlite"
    with closing(sqlite3.connect(path)) as con:
        con.executescript(SMALL_CORE)
    return path


def rows(db, table):
    columns = ", ".join(B.SLIM_TABLES[table])
    with closing(B.connect_ro(db)) as con:
        return con.execute(f"SELECT {columns} FROM {table} ORDER BY 1").fetchall()


def unpack(archive, dest):
    with tarfile.open(archive) as t:
        t.extractall(dest, filter="data")
    return dest / archive.name[: -len(".tar.gz")]


def test_a_v2_core_is_read_at_its_current_values(small_core, tmp_path):
    slim = tmp_path / "slim.sqlite"
    B.build_slim_db(small_core, slim)
    for db in (small_core, slim):
        assert rows(db, "v_master") == MASTER                      # not the compatibility view's
        assert rows(db, "protein")[0] == ("B2", "MKAA")
        # P02945 is the tree tip; its identical entry B2 is not, and the outgroup tip D1 has no clade row.
        assert rows(db, "record_clade") == [("B2", "placement"), ("C1", "placement"), ("E1", "placement"),
                                            ("P02945", "reference_tip")]
        assert run.curated_sites(db) == {"R3": ("PF18761", "K", 3)}
        assert (B.dataset_release(db), run.release_version(db)) == ("2.2.0", (2, 2, 0))
        assert B.br_sequence(db) == "MKAA"
        with closing(B.connect_ro(db)) as con:
            assert [m[0] for m in reference_sets.members(con, "E5")] == ["R1", "R2", "R3"]   # rejected R4 is left out
            (same,) = run.identical_records(con, {"q": "MKAA"}).values()
            assert [(r.source_acc, r.is_reference_tip) for r in same] == [("B2", False), ("P02945", True)]


def test_a_core_before_record_domain_has_no_curated_sites(small_core, tmp_path):
    with closing(sqlite3.connect(small_core)) as con:
        con.executescript("DROP TABLE record_domain; UPDATE release_metadata SET value = '2.0.1' WHERE key = 'version'")
    B.build_slim_db(small_core, tmp_path / "slim.sqlite")
    assert run.curated_sites(tmp_path / "slim.sqlite") == run.curated_sites(small_core) == {}


def test_a_v2_bundle_has_its_own_format_version(small_core, tmp_path):
    """Package versions that know only format 1.0.0 would apply the v1.7.0 rules, so they must refuse it."""
    archive = B.build(tmp_path / "no-scorer-here", small_core, REFPKG, tmp_path / "out", scorer_dir=SCORER)
    assert archive.name == "mrdb-identify-bundle_v2.2.0.tar.gz"
    root = unpack(archive, tmp_path)
    b = B.Bundle.open(root)
    assert b.provenance()["format_version"] == b.format_version == B.FORMAT_VERSION_V2 != B.FORMAT_VERSION
    assert run.domain_rules(b) is True
    assert b.tree.tree_id == b.refpkg.name == "MR_RT_005" and all((b.refpkg / f).is_file() for f in b.tree.files)
    manifest = json.loads((root / "MANIFEST.json").read_text())
    (root / "MANIFEST.json").write_text(json.dumps({**manifest, "format_version": "1.2.0"}))
    with pytest.raises(B.BundleError):
        B.Bundle.open(root)


def test_a_release_is_placed_on_its_own_tree(small_core, tmp_path):
    """The canonical tree the database names decides; another package or an unknown tree is refused."""
    old = REPO / "refpkg" / "MR_RT_003"
    assert B.canonical_tree(small_core).tree_id == "MR_RT_005"
    with pytest.raises(ValueError, match="needs the reference package MR_RT_005, not MR_RT_003"):
        B.build(tmp_path, small_core, old, tmp_path / "out", scorer_dir=SCORER)
    with pytest.raises(ValueError, match="is placed on MR_RT_005, not on MR_RT_003"):
        run.resolve(str(tmp_path), small_core, old)
    assert run.resolve(str(tmp_path), small_core).refpkg == REFPKG
    with closing(sqlite3.connect(small_core)) as con:      # as in v2.0.1
        con.executescript("UPDATE tree SET role = 'x'; UPDATE tree SET role = 'canonical_release' WHERE tree_id = 'MR_RT_003'")
    assert run.resolve(str(tmp_path), small_core).refpkg == old
    with closing(sqlite3.connect(small_core)) as con:
        con.executescript("UPDATE tree SET tree_id = 'MR_RT_006' WHERE role = 'canonical_release'")
    with pytest.raises(ValueError, match="cannot place queries on its reference tree .MR_RT_006."):
        B.canonical_tree(small_core)


def test_a_v2_release_directory_needs_no_database_or_scorer_option(small_core, tmp_path, monkeypatch):
    """Its db/ also holds the audit file, and it has no scorer/: the core file is read with the frozen v1.7.0 scorer."""
    monkeypatch.delenv("MRDB_DB", raising=False)
    db = tmp_path / "v2.2.0" / "db"
    db.mkdir(parents=True)
    core = db / "microrhododb_v2.2.0.sqlite"
    shutil.copy(small_core, core)
    for other in ("microrhododb_v2.2.0_audit.sqlite", "microrhododb_env_v0.3.0.sqlite"):
        (db / other).write_bytes(b"")
    b = run.resolve(str(db.parent))
    assert (b.db, b.scorer_root, b.refpkg) == (core, SCORER, REFPKG)
    second = db / "microrhododb_v2.1.1.sqlite"
    shutil.copy(small_core, second)
    with pytest.raises(FileNotFoundError, match="expected one release database"):
        run.resolve(str(db.parent))


def test_without_a_release_a_database_is_read_as_its_own(small_core, monkeypatch):
    """The default release is for installed bundles; a database given alone, here or in MRDB_DB, names its release."""
    monkeypatch.delenv("MRDB_DB", raising=False)
    b = run.resolve(db_path=str(small_core))
    assert (Path(b.db), b.scorer_root, b.refpkg) == (small_core, SCORER, REFPKG)
    monkeypatch.setenv("MRDB_DB", str(small_core))
    assert run.resolve() == b
    monkeypatch.delenv("MRDB_DB")
    monkeypatch.setenv("MRDB_CACHE", str(small_core.parent / "empty"))
    assert run.DEFAULT_TAG == "v2.2.0"
    if not (REPO / "releases/v2.2.0/db/microrhododb_v2.2.0.sqlite").is_file():
        with pytest.raises(FileNotFoundError, match="mrdb-identify fetch v2.2.0"):
            run.resolve()


# ------------------------------------------------------------------------------------------------------- v2.2.0 data

@pytest.fixture(scope="module")
def v220(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("v220")
    return unpack(B.build(tmp, CORE, REFPKG, tmp, scorer_dir=SCORER), tmp)


@needs_core
def test_the_v220_bundle_is_the_pinned_one(tmp_path):
    import hashlib
    if sqlite3.sqlite_version != "3.54.1":
        pytest.skip("another SQLite writes a slim database with other bytes")
    archive = B.build(tmp_path, CORE, REFPKG, tmp_path, scorer_dir=SCORER)
    pin = B.known()["v2.2.0"]
    assert (archive.name, archive.stat().st_size, hashlib.sha256(archive.read_bytes()).hexdigest()) == (
        pin["file"], pin["size"], pin["sha256"])


@needs_core
def test_the_v220_bundle_holds_the_current_calls(v220):
    for table in ("protein", "v_master", "record_clade"):
        assert rows(v220 / B.DB_FILE, table) == rows(CORE, table), table
    with closing(sqlite3.connect(f"file:{CORE}?mode=ro", uri=True)) as con:
        status = dict(con.execute("SELECT mrdb_acc, membership_status FROM membership"))
        stale = dict(con.execute("SELECT mrdb_acc, membership_status FROM v_master"))
    found = {r[1]: r[2] for r in rows(v220 / B.DB_FILE, "v_master")}
    assert found == status
    assert sum(found[a] != stale[a] for a in found) == 39          # the status changes the signed decisions make
    assert run.curated_sites(v220 / B.DB_FILE) == {"MRDB005113": ("PF18761", "K", 329)}


@needs_core
@pytest.mark.skipif(any(shutil.which(t) is None for t in TOOLS), reason="pinned tools not on PATH")
def test_the_website_sample_is_what_this_version_writes(v220, tmp_path):
    """web/tests/fixtures/identify/verdicts_v2.2.0.json is the verdict file of the five sample queries, as in
    tests/test_identify_cli.py for v1.7.0."""
    from mrdb_identify.table import verdict_document
    want = json.loads((REPO / "web/tests/fixtures/identify/verdicts_v2.2.0.json").read_text())
    r = run.run_identification(REPO / "tests/data/identify/queries.faa", release_dir=str(v220), workdir=str(tmp_path),
                               nearest=reference_sets.NearestSearch(), tm_mode="none")
    got = json.loads(json.dumps(verdict_document(r.verdicts, r.db, r.bundle, r.nearest_search)))
    for key in ("format", "schema_version", "dataset_release", "database_sha256", "nearest_search", "verdicts"):
        assert got[key] == want[key], key
    assert got["bundle"]["format_version"] == want["bundle"]["format_version"]
    assert got["tool"]["package_version"] == want["tool"]["package_version"]


@needs_core
@pytest.mark.skipif(os.environ.get("MRDB_IDENTIFY_GATE") != "1", reason="opt-in: set MRDB_IDENTIFY_GATE=1")
@pytest.mark.skipif(any(shutil.which(t) is None for t in TOOLS), reason="pinned tools not on PATH")
def test_every_record_is_identified_as_the_release_calls_it(v220, tmp_path):
    """A query identical to a record gets its score, helix-C motif, retinal lysine, family, E2 function (as the hint;
    engineered constructs differ from their reference's motif by design), no function hint at all for a record that is
    not a Type-I member (the release E2 rule calls members only; signed E1/E2 calls on non-members included),
    and its clade and subclade except at the placement cut-offs (the tolerance of tests/test_identify_release_gate.py)."""
    with closing(sqlite3.connect(f"file:{CORE}?mode=ro", uri=True)) as con:
        records = {r[0]: r[1:] for r in con.execute("""
            SELECT m.mrdb_acc, r.sequence, m.membership_status, m.membership_score, q.has_retinal_lysine,
                   f.helixc_motif, a.clade_id, a.subclade_id, a.clade_lwr, a.subclade_lwr, a.lwr_weighted_pendant,
                   CASE WHEN f.evidence_level = 'E2' AND r.is_engineered = 0 THEN f.func_class END,
                   d.status_group = 'member'
            FROM membership m JOIN record r USING (mrdb_acc) JOIN record_qc q USING (mrdb_acc)
            JOIN status_definition d ON d.status = m.membership_status
            LEFT JOIN function_call f USING (mrdb_acc)
            LEFT JOIN clade_assignment a
                ON a.mrdb_acc = m.mrdb_acc AND a.tree_id = 'MR_RT_005' AND a.is_current = 1""")}
    queries = tmp_path / "records.faa"
    run.write_fasta(queries, {acc: r[0] for acc, r in records.items()})
    result = run.run_identification(queries, release_dir=str(v220), nearest=None, tm_mode="none",
                                    threads=int(os.environ.get("MRDB_THREADS", "8")))
    verdicts = {v.query: v for v in result.verdicts}
    assert verdicts.keys() == records.keys()
    wrong, at_cutoff = [], []
    for acc, (_, status, score, lysine, motif, clade, subclade, lwr, sublwr, pendant, e2, is_member) in records.items():
        v = verdicts[acc]
        checks = {
            "status": any(r.mrdb_acc == acc and r.membership_status == status for r in v.identical_records),
            "score": abs(v.membership_score - score) <= 1e-3
            and all((v.membership_score >= t) == (score >= t) for t in (0.70, 0.86)),
            "heliorhodopsin": (v.detection == "heliorhodopsin") == (status == "heliorhodopsin"),
            "type_I": v.detection == "type_I_rhodopsin" if status.startswith("typeI_member") else
            v.detection != "type_I_rhodopsin" or status.startswith("typeI_candidate"),
            "lysine": bool(v.retinal_lysine) == bool(lysine),
            "motif": v.helixC_motif is None or v.helixC_motif == motif,
            "E2 function": (e2 is None or v.function_hint == e2) if is_member else v.function_hint is None,
        }
        wrong += [(acc, name) for name, ok in checks.items() if not ok]
        if v.detection == "type_I_rhodopsin" and (v.clade_id, v.subclade_id) != (clade, subclade):
            near = any(w is not None and abs(w - 0.9) <= 0.02 for w in (lwr, sublwr)) or pendant is not None and abs(pendant - 1.0) <= 0.05
            (at_cutoff if near else wrong).append((acc, "clade"))
    print(f"\n{len(records)} records identified; clade differs at a cut-off for {at_cutoff}")
    assert wrong == []
