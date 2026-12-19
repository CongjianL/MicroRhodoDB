"""Release checks for v2.1.0 against the immutable v2.0.1 core and audit files (docs/adr/0006, curation/v210/).

Environment: MRDB_DB210 / MRDB_AUDIT210 (the build under test), MRDB_BASE_DB201 / MRDB_BASE_AUDIT201 (published v2.0.1)
and MRDB_LOSSLESS210 (pipeline/v200/reconstruct_v170.py report on the build).
"""

import csv
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "pipeline" / "v200"))
sys.path.insert(0, str(REPO / "pipeline" / "v210"))
import build_v210  # noqa: E402
from compat_v200 import VIEWS  # noqa: E402
from v200_lib import ident, sha256  # noqa: E402

# Tables whose contents may differ from v2.0.1 (record_domain is new); every other table and view must be identical,
# except the two current views built on the changed tables.
CORE_CHANGED = {"function_call", "membership", "record_qc", "record_architecture_flag", "compat_entry_v1",
                "status_definition", "vocabulary", "release_metadata", "build_provenance", "data_dictionary",
                "structure", "v_status_counts"}
AUDIT_CHANGED = {"curation_decision", "value_history", "v170_row_change", "release_metadata", "data_dictionary"}
# Record counts by status with the signed decisions (the curation review's expectation).
STATUS_COUNTS = {"typeI_member_core": 2619, "typeI_member_architecture_supported": 373, "typeI_member_curated": 4,
                 "typeI_candidate": 214, "typeI_candidate_architecture_supported": 273,
                 "typeI_candidate_unresolved": 856, "boundary_family": 487, "heliorhodopsin": 353,
                 "decoy_or_rejected": 120}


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
    with closing(pair("MRDB_DB210", "MRDB_BASE_DB201")) as con:
        yield con


@pytest.fixture(scope="module")
def audit():
    with closing(pair("MRDB_AUDIT210", "MRDB_BASE_AUDIT201")) as con:
        yield con


@pytest.fixture(scope="module")
def decisions():
    return build_v210.read_decisions(build_v210.DECISIONS)


def objects(con, schema):
    return dict(con.execute(f"SELECT name, sql FROM {schema}.sqlite_schema WHERE type IN ('table', 'view', 'index')"))


def differences(con, name):
    q = 'SELECT count(*) FROM (SELECT * FROM main.{0} EXCEPT SELECT * FROM old.{0})'
    p = 'SELECT count(*) FROM (SELECT * FROM old.{0} EXCEPT SELECT * FROM main.{0})'
    return con.execute(q.format(ident(name))).fetchone()[0] + con.execute(p.format(ident(name))).fetchone()[0]


def test_inputs_are_the_published_v201_files():
    assert sha256(release_path("MRDB_BASE_DB201")) == build_v210.BASE_CORE_SHA256
    assert sha256(release_path("MRDB_BASE_AUDIT201")) == build_v210.BASE_AUDIT_SHA256


@pytest.mark.parametrize("fixture, changed, added", [("core", CORE_CHANGED, {"record_domain"}),
                                                     ("audit", AUDIT_CHANGED, set())])
def test_only_expected_objects_change(request, fixture, changed, added):
    con = request.getfixturevalue(fixture)
    assert con.execute("PRAGMA main.integrity_check").fetchall() == [("ok",)]
    assert con.execute("PRAGMA main.foreign_key_check").fetchall() == []
    new, old = objects(con, "main"), objects(con, "old")
    assert {name for name in new if name not in old and not name.startswith("sqlite_autoindex")} == added
    assert {k: v for k, v in new.items() if k in old} == old, "schema of an existing object changed"
    names = [name for (name,) in con.execute("SELECT name FROM main.sqlite_schema WHERE type IN ('table', 'view')")]
    touched = {name for name in names if name not in added and differences(con, name)}
    assert touched <= changed, touched - changed


def test_the_decisions_change_exactly_their_cells(core, decisions):
    expected = {(d["mrdb_acc"], d["table_name"], d["field"]): d for d in decisions
                if d["table_name"] != "record_architecture_flag"}
    found = {}
    for table in {d["table_name"] for d in expected.values()}:
        for column in [row[1] for row in core.execute(f"PRAGMA main.table_info({ident(table)})")]:
            for acc, new, old in core.execute(f"""
                SELECT n.mrdb_acc, n.{ident(column)}, o.{ident(column)}
                FROM main.{ident(table)} n JOIN old.{ident(table)} o USING (mrdb_acc)
                WHERE n.{ident(column)} IS NOT o.{ident(column)}
            """):
                found[(acc, table, column)] = (old, new)
    assert found.keys() == expected.keys()
    for key, (old, new) in found.items():
        d = expected[key]
        assert ("" if old is None else str(old)) == d["old_value"] or float(old) == float(d["old_value"]), key
        assert ("" if new is None else str(new)) == d["new_value"] or float(new) == float(d["new_value"]), key
    flags = set(core.execute("SELECT mrdb_acc, flag FROM main.record_architecture_flag EXCEPT "
                             "SELECT mrdb_acc, flag FROM old.record_architecture_flag").fetchall())
    assert flags == {(d["mrdb_acc"], d["new_value"]) for d in decisions
                     if d["table_name"] == "record_architecture_flag"}


def test_status_counts(core):
    assert dict(core.execute("SELECT membership_status, count(*) FROM main.membership GROUP BY 1")) == STATUS_COUNTS


def test_record_domain(core):
    assert core.execute("SELECT count(*), count(DISTINCT mrdb_acc), sum(is_primary), sum(is_call_domain) "
                        "FROM main.record_domain").fetchone() == (5303, 5299, 5299, 5299)
    assert core.execute("SELECT mrdb_acc, domain_index, retinal_site_position FROM main.record_domain "
                        "WHERE is_call_domain AND NOT is_primary").fetchall() == [("MRDB001935", 2, 603)]
    assert core.execute("SELECT mrdb_acc, retinal_site_residue, retinal_site_position FROM main.record_domain "
                        "WHERE site_source = 'curated'").fetchall() == [("MRDB005113", "K", 329)]
    assert core.execute("SELECT count(*) FROM main.record_domain WHERE n_pieces > 1 AND is_primary"
                        ).fetchone() == (55,)
    # Every record the decisions credit with a lysine has one at the retinal site of its call domain.
    lysine = {acc for (acc,) in core.execute("SELECT mrdb_acc FROM main.record_qc WHERE has_retinal_lysine = 1")}
    calls = {acc for (acc,) in core.execute("SELECT mrdb_acc FROM main.record_domain "
                                            "WHERE is_call_domain AND retinal_site_residue = 'K'")}
    assert lysine == calls


def test_compatibility_views_keep_v170(core):
    for view in VIEWS:
        assert differences(core, view) == 0, view


def test_vocabulary_and_definitions(core):
    rows = {(r["table_name"], r["column_name"], r["value"]) for r in build_v210.read_tsv(build_v210.DEFINITIONS)
            if r["kind"] == "vocabulary"}
    assert rows <= set(core.execute("SELECT table_name, column_name, value FROM main.vocabulary").fetchall())
    definition = dict(core.execute("SELECT status, definition FROM main.status_definition"))
    assert "heliorhodopsin_retinal_site_lacking_homolog" in definition["boundary_family"]
    assert "retinal lysine" in definition["decoy_or_rejected"]


def test_metadata_and_provenance(core, audit):
    meta = dict(core.execute("SELECT key, value FROM main.release_metadata"))
    assert meta["version"] == "2.1.0" and meta["schema_revision"] == "v210.1"
    assert (meta["base_release"], meta["base_release_sha256"]) == ("2.0.1", build_v210.BASE_CORE_SHA256)
    ameta = dict(audit.execute("SELECT key, value FROM main.release_metadata"))
    assert ameta["version"] == "2.1.0" and ameta["base_release_sha256"] == build_v210.BASE_AUDIT_SHA256
    assert ameta["core_sha256"] == sha256(release_path("MRDB_DB210"))
    assert {t for (t,) in core.execute("SELECT table_name FROM main.build_provenance WHERE release = '2.1.0'")} == {
        "compat_entry_v1", "function_call", "membership", "record_architecture_flag", "record_domain", "record_qc",
        "release_metadata", "status_definition", "vocabulary"}
    for con in (core, audit):
        assert con.execute("SELECT DISTINCT release FROM main.data_dictionary").fetchall() == [("2.1.0",)]
        for name, n in con.execute("SELECT DISTINCT object_name, n_rows FROM main.data_dictionary "
                                   "WHERE object_name <> 'data_dictionary'").fetchall():
            assert con.execute(f"SELECT count(*) FROM main.{ident(name)}").fetchone()[0] == n, name


def test_decisions_are_recorded_in_the_audit(audit, decisions):
    rows = audit.execute("""
        SELECT decision_id, mrdb_acc, table_name, field, old_value, new_value, rule, rationale, decided_by,
               decided_at, approval
        FROM main.curation_decision WHERE release = '2.1.0' ORDER BY decision_id
    """).fetchall()
    assert rows == sorted(tuple(d[f] for f in build_v210.FIELDS) for d in decisions)
    assert audit.execute("SELECT count(*) FROM main.curation_decision WHERE release <> '2.1.0'").fetchone() == \
        audit.execute("SELECT count(*) FROM old.curation_decision").fetchone()
    for table in ("value_history", "v170_row_change"):   # only additions
        assert audit.execute(f"SELECT count(*) FROM (SELECT * FROM old.{table} EXCEPT SELECT * FROM main.{table})"
                             ).fetchone() == (0,)


def test_v170_tables_are_still_reconstructed_exactly():
    report = release_path("MRDB_LOSSLESS210")
    with report.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    assert len(rows) == 100
    assert all(row["equal"] == "yes" for row in rows), [row["object"] for row in rows if row["equal"] != "yes"]


# ------------------------------------------------------------------------- builder rules (no release files needed)

def test_decisions_must_be_signed_and_distinct(tmp_path):
    rows = list(csv.DictReader(build_v210.DECISIONS.open(encoding="utf-8", newline=""), delimiter="\t"))

    def write(edit):
        path = tmp_path / "d.tsv"
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, build_v210.FIELDS, delimiter="\t", lineterminator="\n")
            w.writeheader()
            w.writerows(edit([dict(r) for r in rows[:3]]))
        return path

    assert len(build_v210.read_decisions(write(lambda r: r))) == 3
    with pytest.raises(ValueError, match="not signed"):
        build_v210.read_decisions(write(lambda r: [{**r[0], "decided_by": "UNSIGNED"}, *r[1:]]))
    with pytest.raises(ValueError, match="duplicate decision_id"):
        build_v210.read_decisions(write(lambda r: [r[0], {**r[1], "decision_id": r[0]["decision_id"]}]))
    with pytest.raises(ValueError, match="same cell"):
        build_v210.read_decisions(write(lambda r: [r[0], {**r[0], "decision_id": "X"}]))


def test_values_are_typed_by_the_column():
    assert build_v210.typed("", "TEXT") is None and build_v210.typed("0.8701", "REAL") == 0.8701
    assert build_v210.typed("1", "INTEGER") == 1 and build_v210.typed("K", "TEXT") == "K"


def test_a_decision_on_a_changed_value_is_refused():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE membership (mrdb_acc TEXT PRIMARY KEY, membership_score REAL, status_reason TEXT)")
    con.execute("INSERT INTO membership VALUES ('M1', 0.62, NULL)")
    decision = {"decision_id": "X1", "mrdb_acc": "M1", "table_name": "membership", "field": "membership_score",
                "old_value": "0.6201", "new_value": "0.8701"}
    with pytest.raises(ValueError, match="expected '0.6201'"):
        build_v210.apply_decisions(con, [decision], print)
    build_v210.apply_decisions(con, [{**decision, "old_value": "0.62"},
                                     {**decision, "decision_id": "X2", "field": "status_reason", "old_value": "",
                                      "new_value": "TANDEM"}], lambda *_: None)
    assert con.execute("SELECT membership_score, status_reason FROM membership").fetchone() == (0.8701, "TANDEM")
