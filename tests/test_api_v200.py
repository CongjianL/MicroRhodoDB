"""Read-only API checks on MRDB_DB200, with MRDB_AUDIT200 and MRDB_DB170 when available."""

import os
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
import microrhododb as mrdb  # noqa: E402

pytestmark = pytest.mark.skipif(not os.getenv("MRDB_DB200"), reason="Set MRDB_DB200 to the v2.2.0 core file")


@pytest.fixture
def core(monkeypatch):
    monkeypatch.delenv("MRDB_AUDIT", raising=False)
    return Path(os.environ["MRDB_DB200"]).resolve()


@pytest.fixture
def db(core):
    with mrdb.MicroRhodoDB(core) as handle:
        yield handle


@pytest.fixture
def audit():
    if not os.getenv("MRDB_AUDIT200"):
        pytest.skip("Set MRDB_AUDIT200 to the v2.2.0 audit file")
    return Path(os.environ["MRDB_AUDIT200"]).resolve()


def test_release_and_read_only_connection(core):
    assert mrdb.DEFAULT_DB_PATH == REPO / "releases/v2.2.0/db/microrhododb_v2.2.0.sqlite"
    with mrdb.MicroRhodoDB(core) as db:
        md = dict(db.release_metadata().itertuples(index=False, name=None))
        assert md["schema_revision"] == mrdb.SCHEMA_REVISION == "v210.1"
        assert md["version"] == mrdb.__version__ == "2.2.0"
        assert db.version() == {"api": "2.2.0", "database_release": "2.2.0", "schema_revision": "v210.1"}
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            db.con.execute("CREATE TABLE probe(x)")
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        db.version()


def test_core_path_precedence_and_uri_escaping(core, monkeypatch, tmp_path):
    monkeypatch.setattr(mrdb.api, "DEFAULT_DB_PATH", core)
    monkeypatch.delenv("MRDB_DB", raising=False)
    with mrdb.MicroRhodoDB() as db:
        assert db.db_path == str(core)
    path = tmp_path / "db #1?%20.sqlite"
    shutil.copyfile(core, path)
    monkeypatch.setenv("MRDB_DB", str(path))
    with mrdb.MicroRhodoDB() as db:
        assert db.db_path == str(path.resolve())
    missing = tmp_path / "missing.sqlite"
    with pytest.raises(FileNotFoundError, match="db_path="):
        mrdb.MicroRhodoDB(missing)
    monkeypatch.setenv("MRDB_DB", str(missing))
    with pytest.raises(FileNotFoundError, match="MRDB_DB="):
        mrdb.MicroRhodoDB()
    db = mrdb.MicroRhodoDB(core)
    assert db.db_path == str(core)
    db.close()
    assert not missing.exists()


def test_v201_files_are_read(monkeypatch):
    """v2.0.x files have the older schema revision and every table the API reads."""
    monkeypatch.delenv("MRDB_AUDIT", raising=False)
    path = os.getenv("MRDB_BASE_DB201")
    if not path:
        pytest.skip("Set MRDB_BASE_DB201 to the v2.0.1 core file")
    with mrdb.MicroRhodoDB(path) as db:
        assert db.version() == {"api": "2.2.0", "database_release": "2.0.1", "schema_revision": "v200.1"}
        assert len(db.records()) == 5299 and len(db.members()) == 2995


def test_v170_requires_older_package(monkeypatch):
    monkeypatch.delenv("MRDB_AUDIT", raising=False)
    path = os.getenv("MRDB_DB170")
    if not path:
        pytest.skip("Set MRDB_DB170 to the v1.7.0 release database")
    with pytest.raises(ValueError, match=r"v1\.x databases with microrhododb==1\.7\.3"):
        mrdb.MicroRhodoDB(path)


def test_no_compatibility_objects(db):
    source = (REPO / "src/microrhododb/api.py").read_text().lower()
    deprecated = db.con.execute("SELECT DISTINCT object_name FROM data_dictionary WHERE object_group = 'deprecated'")
    names = {name.lower() for (name,) in deprecated}
    assert len(names) == 10
    assert not {name for name in names if name in source}


def test_controlled_values(db):
    statuses = db.con.execute("SELECT status, is_member, is_candidate FROM status_definition").fetchall()
    assert set(mrdb.MEMBER_STATUSES) == {s for s, member, _ in statuses if member}
    assert set(mrdb.CANDIDATE_STATUSES) == {s for s, _, candidate in statuses if candidate}
    assert set(mrdb.OTHER_STATUSES) == {s for s, member, candidate in statuses if not member and not candidate}
    levels = db.con.execute("SELECT evidence_level FROM evidence_level_definition")
    assert set(mrdb.EVIDENCE_LEVELS) == {level for (level,) in levels}


def test_records_and_source_entries(db):
    records = db.records()
    assert len(records) == records.mrdb_acc.nunique() == records.sequence.nunique() == 5299
    assert records.columns.is_unique
    counted = db.counted()
    assert len(counted) == 5292
    assert counted.equals(db.records(counted=True))
    assert counted.equals(db.records(engineered=False))
    assert len(db.engineered()) == 7
    assert db.engineered().equals(db.records(counted=False))
    assert db.records(counted=True, engineered=True).empty
    entries = db.source_entries()
    assert len(entries) == entries.source_acc.nunique() == 5466
    assert set(entries.mrdb_acc) == set(records.mrdb_acc)
    assert set(db.source_entries("MRDB000001").source_acc) == {"P02945", "B0R5N9"}


def test_record_filters(db):
    records = db.records()
    for method, statuses in (
        (db.members, mrdb.MEMBER_STATUSES),
        (db.candidates, mrdb.CANDIDATE_STATUSES),
        (db.boundary_family, ["boundary_family"]),
        (db.heliorhodopsins, ["heliorhodopsin"]),
    ):
        expected = records[records.membership_status.isin(statuses)]
        assert list(method().mrdb_acc) == list(expected.mrdb_acc)
        assert list(method(include_engineered=False).mrdb_acc) == list(expected[expected.is_engineered == 0].mrdb_acc)
    actual = db.records(membership_status="typeI_member_core", evidence_level="E1", counted=True)
    expected = records.query("membership_status == 'typeI_member_core' and evidence_level == 'E1' and is_engineered == 0")
    assert len(actual) > 0 and list(actual.mrdb_acc) == list(expected.mrdb_acc)
    assert db.records(membership_status=[]).empty
    assert db.records(evidence_level="E1' OR 1=1 --").empty


def test_get_returns_one_record_and_all_its_source_entries(db):
    record = db.get("MRDB000001")
    assert record == db.get("P02945") == db.get("B0R5N9")
    assert record["mrdb_acc"] == "MRDB000001"
    assert {entry["source_acc"] for entry in record["source_entries"]} == {"P02945", "B0R5N9"}
    assert db.get("unknown") is None
    # The assayed source entry gives the record E1 even when the representative was E2.
    assert db.get("H2F487")["evidence_level"] == "E1"


def test_fasta(db):
    expected = dict(db.con.execute("SELECT mrdb_acc, sequence FROM record ORDER BY mrdb_acc"))
    assert db.fasta() == "".join(f">{acc}\n{seq}\n" for acc, seq in expected.items())
    one = f">MRDB000001\n{expected['MRDB000001']}\n"
    assert db.fasta(["P02945", "B0R5N9", "MRDB000001", "unknown"]) == one
    assert db.fasta("P02945") == one
    assert db.fasta([]) == ""


def test_function_calls(db):
    assert len(db.function_evidence()) == 5292
    assert len(db.function_evidence(level="E1")) == 117
    calls = db.function_evidence(include_engineered=True)
    assert len(calls) == 5299
    pumps = calls.query("evidence_level == 'E1' and func_class == 'proton_pump' and is_engineered == 0")
    assert list(db.function_evidence(level="E1", func_class="proton_pump").mrdb_acc) == list(pumps.mrdb_acc)
    assert list(db.call_conflicts().mrdb_acc) == list(calls[calls.call_conflict == 1].mrdb_acc)


def test_measurements_and_publications(db):
    measurements = db.measurements()
    assert len(measurements) == measurements.measurement_id.nunique() == 724
    assert len(db.measurements("MRDB000001")) == 15
    assert len(db.measurements("P02945")) == 11
    links = db.publications()
    expected = db.con.execute("SELECT measurement_id, publication_id FROM measurement_publication WHERE is_active = 1")
    assert len(links) == 349
    assert set(zip(links.measurement_id, links.publication_id)) == set(expected)
    assert set(db.publications("MRDB000001").source_acc) == {"P02945", "B0R5N9"}
    assert set(db.publications("P02945").source_acc) == {"P02945"}


def test_dictionary_and_watchlist(db):
    assert len(db.data_dictionary()) == db.con.execute("SELECT count(*) FROM data_dictionary").fetchone()[0]
    columns = [row[1] for row in db.con.execute("PRAGMA table_info(record)")]
    assert list(db.data_dictionary("record").column_name) == columns
    assert len(db.novel_family_candidates()) == 181


def test_audit_required(db):
    for method in (db.loco_validation, db.novel_family_funnel):
        with pytest.raises(RuntimeError, match="audit_path.*MRDB_AUDIT"):
            method()


def test_audit_path_and_read_only_access(core, audit, monkeypatch, tmp_path):
    monkeypatch.setenv("MRDB_AUDIT", str(audit))
    missing = tmp_path / "missing.sqlite"
    with pytest.raises(FileNotFoundError, match="audit_path="):
        mrdb.MicroRhodoDB(core, audit_path=missing)
    with mrdb.MicroRhodoDB(core) as db:
        assert len(db.loco_validation()) == 21
        assert len(db.loco_validation("1.5.0_sensitivity")) == 105
        assert len(db.novel_family_funnel()) == 5
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            db.con.execute("CREATE TABLE audit.probe(x)")
    monkeypatch.setenv("MRDB_AUDIT", str(missing))
    with pytest.raises(FileNotFoundError, match="MRDB_AUDIT="):
        mrdb.MicroRhodoDB(core)
    with mrdb.MicroRhodoDB(core, audit_path=audit) as db:
        assert len(db.novel_family_funnel()) == 5


def test_core_and_audit_files_are_distinct(core, audit):
    with pytest.raises(ValueError, match="core file"):
        mrdb.MicroRhodoDB(audit)
    with pytest.raises(ValueError, match="audit file"):
        mrdb.MicroRhodoDB(core, audit_path=core)


def test_empty_mrdb_audit_counts_as_unset(core, monkeypatch):
    monkeypatch.setenv("MRDB_AUDIT", "")
    with mrdb.MicroRhodoDB(core) as db:
        assert db.audit_path is None
        with pytest.raises(RuntimeError, match="audit_path.*MRDB_AUDIT"):
            db.loco_validation()


def test_audit_file_of_another_core_or_release_is_refused(core, audit, tmp_path):
    for key, value, message in (("core_sha256", "0" * 64, "different core file"), ("version", "2.0.2", "release 2.0.2")):
        other = tmp_path / f"{key}_audit.sqlite"
        shutil.copy(audit, other)
        con = sqlite3.connect(other)
        con.execute("UPDATE release_metadata SET value = ? WHERE key = ?", (value, key))
        con.commit()
        con.close()
        with pytest.raises(ValueError, match=message):
            mrdb.MicroRhodoDB(core, audit_path=other)
    with mrdb.MicroRhodoDB(core, audit_path=audit) as db:
        assert len(db.novel_family_funnel()) == 5


def test_audit_file_without_a_valid_core_sha256_is_refused(core, audit, tmp_path):
    for name, sql, args in (("missing", "DELETE FROM release_metadata WHERE key = 'core_sha256'", ()),
                            ("short", "UPDATE release_metadata SET value = ? WHERE key = 'core_sha256'", ("ba05fcac",)),
                            ("upper", "UPDATE release_metadata SET value = upper(value) WHERE key = 'core_sha256'", ())):
        other = tmp_path / f"{name}_audit.sqlite"
        shutil.copy(audit, other)
        con = sqlite3.connect(other)
        con.execute(sql, args)
        con.commit()
        con.close()
        with pytest.raises(ValueError, match="core_sha256 is missing or invalid"):
            mrdb.MicroRhodoDB(core, audit_path=other)
