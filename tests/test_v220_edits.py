"""Signed evidence edits and chained decisions of the v2.2.0 build (pipeline/v220/build_v220.py)."""

import sqlite3
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "pipeline" / "v220"))
import build_v220 as build  # noqa: E402
import function_calls_v220 as fc  # noqa: E402

SIGN = dict(rule="R", rationale="why", decided_by="CongJian Li", decided_at="2026-12-22", approval="approved")


def edit(n, table, key, field, old, new):
    return dict(decision_id=f"X-{n}", mrdb_acc="MRDB000001", table_name=table, row_key=key, field=field,
                old_value=old, new_value=new, **SIGN)


@pytest.fixture
def con():
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript("""
        CREATE TABLE measurement (measurement_id INTEGER PRIMARY KEY, source_acc TEXT, value_text TEXT, value_num REAL);
        CREATE TABLE measurement_publication (measurement_id INTEGER REFERENCES measurement, publication_id INTEGER,
            counts_as_support INTEGER, PRIMARY KEY (measurement_id, publication_id));
        CREATE TABLE source_entry (source_acc TEXT PRIMARY KEY, pdb_crossrefs TEXT);
        CREATE TABLE source_entry_pdb (source_acc TEXT, pdb_id TEXT, PRIMARY KEY (source_acc, pdb_id));
        INSERT INTO measurement VALUES (1, 'A', 'Cl-', NULL), (2, 'A', NULL, 470.0), (3, 'A', 'x', NULL);
        INSERT INTO measurement_publication VALUES (1, 9, 1);
        INSERT INTO source_entry VALUES ('A', ''), ('B', NULL);
        INSERT INTO source_entry_pdb VALUES ('A', '1ABC');
    """)
    return con


def test_an_edit_changes_its_cell_only_from_the_recorded_value(con):
    build.apply_edits(con, [edit(1, "measurement", "measurement_id=1", "value_text", "Cl-", "Na+"),
                            edit(2, "measurement", "measurement_id=2", "value_num", "470", "460"),
                            edit(3, "measurement_publication", "measurement_id=1;publication_id=9", "counts_as_support",
                                 "1", "0")], print)
    assert con.execute("SELECT value_text FROM measurement WHERE measurement_id = 1").fetchone() == ("Na+",)
    assert con.execute("SELECT value_num FROM measurement WHERE measurement_id = 2").fetchone() == (460.0,)
    assert con.execute("SELECT counts_as_support FROM measurement_publication").fetchone() == (0,)
    with pytest.raises(ValueError, match="expected 'Cl-'"):
        build.apply_edits(con, [edit(4, "measurement", "measurement_id=1", "value_text", "Cl-", "H+")], print)


def test_empty_text_and_null_are_told_apart(con):
    build.apply_edits(con, [edit(1, "source_entry", "source_acc=A", "pdb_crossrefs", "''", "1ABC"),
                            edit(2, "source_entry", "source_acc=B", "pdb_crossrefs", "", "''")], print)
    assert dict(con.execute("SELECT source_acc, pdb_crossrefs FROM source_entry")) == {"A": "1ABC", "B": ""}
    with pytest.raises(ValueError):
        build.apply_edits(con, [edit(3, "source_entry", "source_acc=B", "pdb_crossrefs", "", "x")], print)


def test_row_edits_add_key_only_rows_and_remove_rows(con):
    build.apply_edits(con, [edit(1, "source_entry_pdb", "source_acc=A;pdb_id=2XYZ", "(row)", "absent", "present"),
                            edit(2, "source_entry_pdb", "source_acc=A;pdb_id=1ABC", "(row)", "present", "absent"),
                            edit(3, "measurement", "measurement_id=3", "(row)", "present", "absent")], print)
    assert con.execute("SELECT pdb_id FROM source_entry_pdb").fetchall() == [("2XYZ",)]
    assert con.execute("SELECT count(*) FROM measurement WHERE measurement_id = 3").fetchone() == (0,)
    with pytest.raises(ValueError, match="still has publication links"):
        build.apply_edits(con, [edit(4, "measurement", "measurement_id=1", "(row)", "present", "absent")], print)
    with pytest.raises(ValueError, match="key-only"):
        build.apply_edits(con, [edit(5, "measurement", "measurement_id=7", "(row)", "absent", "present")], print)


def test_an_edit_names_its_table_by_its_key():
    with pytest.raises(ValueError, match="not editable"):
        build.parse_key(edit(1, "measurement", "source_acc=A", "value_text", "", ""))
    with pytest.raises(ValueError, match="not editable"):
        build.parse_key(edit(1, "function_call", "mrdb_acc=MRDB000001", "func_class", "", ""))


def decision(n, field, old, new):
    return dict(decision_id=f"D-{n}", mrdb_acc="MRDB000001", table_name="function_call", field=field, old_value=old,
                new_value=new, **SIGN)


def write(tmp_path, rows):
    path = tmp_path / "decisions.tsv"
    lines = ["\t".join(build.v210.FIELDS)] + ["\t".join(r[f] for f in build.v210.FIELDS) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_a_later_decision_may_change_a_cell_again_from_its_new_value(tmp_path):
    rows = [decision(1, "basis", "a", "b"), decision(2, "basis", "b", "c")]
    assert build.read_decisions(write(tmp_path, rows)) == rows
    with pytest.raises(ValueError, match="earlier decision"):
        build.read_decisions(write(tmp_path, [decision(1, "basis", "a", "b"), decision(2, "basis", "a", "c")]))


def test_a_signed_e2_call_passes_when_every_donor_agrees():
    e2 = dict(evidence_level="E2", func_class="proton_pump")
    assert fc.agrees(e2, {("MRDB1", "proton_pump_outward"), ("MRDB2", "proton_pump_outward")})
    assert not fc.agrees(e2, {("MRDB1", "proton_pump_outward"), ("MRDB2", "anion_pump")})
    assert not fc.agrees(e2, set()) and not fc.agrees(dict(e2, evidence_level="E4"), {("MRDB1", "proton_pump_outward")})
    assert fc.mrdb_v160_lib.EXP2V14["ion_channel"] == "light_gated_channel"
