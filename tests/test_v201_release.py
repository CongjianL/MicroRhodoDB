"""Release checks for the v2.0.1 correction release against the immutable v2.0.0 core and audit files."""

import csv
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "pipeline" / "v200"))
sys.path.insert(0, str(REPO / "pipeline" / "v201"))
import build_v201  # noqa: E402
from v200_lib import ident, sha256  # noqa: E402

DECISIONS = REPO / "curation" / "v201" / "curation_v201_signed.tsv"
# Tables whose contents may differ from v2.0.0; every other table and view must be identical.
CORE_CHANGED = {"function_call", "compat_entry_v1", "release_metadata", "build_provenance", "data_dictionary"}
AUDIT_CHANGED = {"curation_decision", "release_metadata", "data_dictionary"}


def release_path(variable):
    value = os.environ.get(variable)
    if not value:
        pytest.skip(f"Set {variable} to the file under test")
    path = Path(value).resolve()
    assert path.is_file(), path
    return path


def pair(new_variable, old_variable):
    new, old = release_path(new_variable), release_path(old_variable)
    con = sqlite3.connect(new.as_uri() + "?mode=ro", uri=True)
    con.execute("ATTACH DATABASE ? AS old", (old.as_uri() + "?mode=ro",))
    return con


@pytest.fixture(scope="module")
def core():
    with closing(pair("MRDB_DB201", "MRDB_BASE_DB200")) as con:
        yield con


@pytest.fixture(scope="module")
def audit():
    with closing(pair("MRDB_AUDIT201", "MRDB_BASE_AUDIT200")) as con:
        yield con


@pytest.fixture(scope="module")
def decisions():
    with DECISIONS.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def objects(con, schema):
    return dict(con.execute(f"SELECT name, sql FROM {schema}.sqlite_schema WHERE type IN ('table', 'view', 'index')"))


def differences(con, name):
    q = 'SELECT count(*) FROM (SELECT * FROM main.{0} EXCEPT SELECT * FROM old.{0})'
    p = 'SELECT count(*) FROM (SELECT * FROM old.{0} EXCEPT SELECT * FROM main.{0})'
    return con.execute(q.format(ident(name))).fetchone()[0] + con.execute(p.format(ident(name))).fetchone()[0]


def test_inputs_are_the_published_v200_files():
    assert sha256(release_path("MRDB_BASE_DB200")) == build_v201.BASE_CORE_SHA256
    assert sha256(release_path("MRDB_BASE_AUDIT200")) == build_v201.BASE_AUDIT_SHA256


@pytest.mark.parametrize("fixture, changed", [("core", CORE_CHANGED), ("audit", AUDIT_CHANGED)])
def test_only_expected_objects_change(request, fixture, changed):
    con = request.getfixturevalue(fixture)
    assert con.execute("PRAGMA main.integrity_check").fetchall() == [("ok",)]
    assert con.execute("PRAGMA main.foreign_key_check").fetchall() == []
    assert objects(con, "main") == objects(con, "old"), "schema changed"
    names = [name for (name,) in con.execute("SELECT name FROM main.sqlite_schema WHERE type IN ('table', 'view')")]
    touched = {name for name in names if differences(con, name)}
    assert touched <= changed, touched - changed


def test_function_call_changes_only_the_signed_cells(core, decisions):
    expected = {(d["mrdb_acc"], d["field"]): (d["old_value"], d["new_value"]) for d in decisions}
    columns = [row[1] for row in core.execute("PRAGMA main.table_info(function_call)")]
    found = {}
    for column in columns:
        for acc, new, old in core.execute(f"""
            SELECT n.mrdb_acc, n.{ident(column)}, o.{ident(column)}
            FROM main.function_call n JOIN old.function_call o USING (mrdb_acc)
            WHERE n.{ident(column)} IS NOT o.{ident(column)}
        """):
            found[(acc, column)] = (old, new)
    assert found == expected
    assert core.execute("SELECT count(*) FROM main.function_call").fetchone() == \
        core.execute("SELECT count(*) FROM old.function_call").fetchone()


def test_conflict_detail_follows_the_evidence_entry(core):
    # MRDB001838 takes its evidence from E1 entry A0A411LJN5; no E1 record keeps an E2 action.
    rows = core.execute("""
        SELECT f.mrdb_acc, f.evidence_level, f.call_conflict_detail
        FROM main.function_call f WHERE f.mrdb_acc = 'MRDB001838'
    """).fetchall()
    assert rows == [("MRDB001838", "E1", "v14=proton_pump; motif=sensory_like; action=flag_only_E1")]
    assert core.execute("""
        SELECT count(*) FROM main.function_call
        WHERE evidence_level = 'E1' AND call_conflict_detail LIKE '%action=flag_only_E2'
    """).fetchone() == (0,)


def test_compatibility_views_are_unchanged(core):
    views = [name for (name,) in core.execute("SELECT name FROM main.sqlite_schema WHERE type = 'view'")]
    assert views
    for view in views:
        assert differences(core, view) == 0, view


def test_metadata_and_provenance(core, audit):
    meta = dict(core.execute("SELECT key, value FROM main.release_metadata"))
    assert meta["version"] == "2.0.1" and meta["schema_revision"] == "v200.1"
    assert (meta["base_release"], meta["base_release_sha256"]) == ("2.0.0", build_v201.BASE_CORE_SHA256)
    assert meta["release_date"] == build_v201.RELEASE_DATE
    ameta = dict(audit.execute("SELECT key, value FROM main.release_metadata"))
    assert ameta["version"] == "2.0.1" and ameta["base_release_sha256"] == build_v201.BASE_AUDIT_SHA256
    assert ameta["core_sha256"] == sha256(release_path("MRDB_DB201"))
    assert dict(core.execute("SELECT table_name, release FROM main.build_provenance WHERE release = '2.0.1'")) == {
        "compat_entry_v1": "2.0.1", "function_call": "2.0.1", "release_metadata": "2.0.1"}
    for con in (core, audit):
        assert con.execute("SELECT DISTINCT release FROM main.data_dictionary").fetchall() == [("2.0.1",)]
        for name, n in con.execute("SELECT DISTINCT object_name, n_rows FROM main.data_dictionary "
                                   "WHERE object_name <> 'data_dictionary'").fetchall():
            assert con.execute(f"SELECT count(*) FROM main.{ident(name)}").fetchone()[0] == n, name


def test_decisions_are_recorded_in_the_audit(audit, decisions):
    rows = audit.execute("""
        SELECT decision_id, mrdb_acc, table_name, field, old_value, new_value, rule, rationale, decided_by,
               decided_at, approval
        FROM main.curation_decision WHERE release = '2.0.1' ORDER BY decision_id
    """).fetchall()
    assert rows == [tuple(d[f] for f in build_v201.FIELDS) for d in decisions]
    assert all(d["decided_by"] and d["decided_by"] != "UNSIGNED" for d in decisions)
    assert audit.execute("SELECT count(*) FROM main.curation_decision WHERE release <> '2.0.1'").fetchone() == \
        audit.execute("SELECT count(*) FROM old.curation_decision").fetchone()


def test_v170_tables_are_still_reconstructed_exactly():
    report = release_path("MRDB_LOSSLESS201")
    with report.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    assert len(rows) == 100
    assert all(row["equal"] == "yes" for row in rows), [row["object"] for row in rows if row["equal"] != "yes"]
