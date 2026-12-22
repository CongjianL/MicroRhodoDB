#!/usr/bin/env python3
"""Build MicroRhodoDB v2.2.0 from the immutable v2.1.0 core and audit files.

v2.2.0 corrects function calls. Trees, clades, membership and schema (v210.1) are those of v2.1.0.

  1. Verify the v2.1.0 SHA-256 checksums and copy both files (the inputs are opened read-only).
  2. Snapshot the v1.7.0 compatibility views and the reconstructed v1.7.0 tables.
  3. Apply each signed decision of curation/v220/, only if the current value equals the recorded old value. A later
     decision may change a cell again, from the value an earlier one gave it.
  4. Add the evidence of the new E1 records (curation/v220/evidence/, one file per table) and the new vocabulary, then
     apply the signed edits of existing evidence rows (evidence_edits_v220_signed.tsv), each again only if the row
     holds the recorded old value.
  5. Run the E2, E3 and clade-consensus rules again with the new E1 records (function_calls_v220.py). A call that a
     signed decision sets stays as signed.
  6. Keep v1.7.0 exact, record the decisions in audit.curation_decision (release 2.2.0), and update release_metadata,
     build_provenance and the data dictionaries. Check integrity, foreign keys and vocabulary.
"""
import argparse
import csv
import logging
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
for folder in ("v200", "v210", "v220"):
    sys.path.insert(0, str(ROOT / "pipeline" / folder))
import build_v210 as v210  # noqa: E402
import function_calls_v210  # noqa: E402
import function_calls_v220 as function_calls  # noqa: E402
import reference_tree_v210 as reference_tree  # noqa: E402
from reconstruct_v170 import Reconstruction  # noqa: E402
from v170_projections import PROJECTIONS  # noqa: E402
from v200_lib import export_dictionary, ident, sha256  # noqa: E402

RELEASE = "2.2.0"
SCHEMA = "v210.1"
BASE = "2.1.0"
BASE_CORE_SHA256 = "f915f77ecd4da074f9fa584d5eb6803e489fb4f093346051584b36bd4ccf1d46"
BASE_AUDIT_SHA256 = "3856cb1512d232a3d151728ad51722c5c1649f8eaf8d1e88fb1e3ce09264846e"
SCRIPT = "pipeline/v220/build_v220.py"
CURATION = ROOT / "curation" / "v220"
DECISIONS = CURATION / "curation_v220_signed.tsv"
EDITS = CURATION / "evidence_edits_v220_signed.tsv"
DEFINITIONS = CURATION / "definitions_v220.tsv"
EVIDENCE = CURATION / "evidence"
EVIDENCE_TABLES = ("publication", "pdb_structure", "characterized_entry", "measurement",
                   "measurement_publication")   # in insert order
EDIT_FIELDS = ("decision_id", "mrdb_acc", "table_name", "row_key", "field", "old_value", "new_value", "rule", "rationale",
               "decided_by", "decided_at", "approval")
# The evidence tables an edit may change, by their key. "(row)" adds a row of a key-only table or removes a row.
EDIT_KEYS = {"measurement": ("measurement_id",), "measurement_publication": ("measurement_id", "publication_id"),
             "characterized_entry": ("source_acc",), "source_entry": ("source_acc",),
             "source_entry_pdb": ("source_acc", "pdb_id"), "source_entry_structure": ("source_acc",)}
ROW, PRESENT, ABSENT, EMPTY = "(row)", "present", "absent", "''"


def read_decisions(path):
    """The signed decisions. Unlike v2.1.0, a cell may be changed twice if the later decision starts from the value the
    earlier one set (a later signed set that builds on an earlier one)."""
    rows = v210.read_tsv(path)
    with Path(path).open(encoding="utf-8", newline="") as stream:
        header = tuple(next(csv.reader(stream, delimiter="\t")))
    if header != v210.FIELDS:
        raise ValueError(f"{path}: columns {header} != {list(v210.FIELDS)}")
    check_signed(rows, path)
    last = {}
    for r in rows:
        cell = (r["mrdb_acc"], r["table_name"], r["field"], r["new_value"] if (r["table_name"], r["field"]) == v210.FLAG
                else "")
        if cell in last and last[cell] != r["old_value"]:
            raise ValueError(f"{r['decision_id']}: {cell} was set to {last[cell]!r} by an earlier decision")
        last[cell] = r["new_value"]
    return rows


def check_signed(rows, path):
    for row in rows:
        if not row["decided_by"] or row["decided_by"] == "UNSIGNED" or not row["decided_at"] or not row["approval"]:
            raise ValueError(f"{row['decision_id']} is not signed")
    if len({row["decision_id"] for row in rows}) != len(rows):
        raise ValueError(f"{path}: duplicate decision_id")


def parse_key(edit):
    """'measurement_id=12;publication_id=15' -> {'measurement_id': '12', 'publication_id': '15'}, checked against the table."""
    key = dict(part.split("=", 1) for part in edit["row_key"].split(";"))
    if tuple(key) != EDIT_KEYS.get(edit["table_name"]):
        raise ValueError(f"{edit['decision_id']}: {edit['table_name']} is not editable by {edit['row_key']}")
    return key


def read_edits(path=EDITS):
    with Path(path).open(encoding="utf-8", newline="") as stream:
        header = tuple(next(csv.reader(stream, delimiter="\t")))
    if header != EDIT_FIELDS:
        raise ValueError(f"{path}: columns {header} != {list(EDIT_FIELDS)}")
    rows = v210.read_tsv(path)
    check_signed(rows, path)
    last = {}
    for r in rows:
        parse_key(r)
        cell = (r["table_name"], r["row_key"], r["field"])
        if cell in last and last[cell] != r["old_value"]:
            raise ValueError(f"{r['decision_id']}: {cell} was set to {last[cell]!r} by an earlier edit")
        last[cell] = r["new_value"]
        if r["field"] == ROW and {r["old_value"], r["new_value"]} != {PRESENT, ABSENT}:
            raise ValueError(f"{r['decision_id']}: a row edit goes from present to absent or back")
    return rows


def apply_edits(con, edits, log):
    """Apply the signed edits of existing evidence rows in file order, each only if the row holds the old value."""
    for e in edits:
        table, key, field = e["table_name"], parse_key(e), e["field"]
        types = v210.declared_types(con, table)
        where = " AND ".join(f"{ident(k)} = ?" for k in key)
        values = [v210.typed(v, types[k]) for k, v in key.items()]
        exists = con.execute(f"SELECT 1 FROM {ident(table)} WHERE {where}", values).fetchone() is not None
        if field == ROW:
            if exists != (e["old_value"] == PRESENT):
                raise ValueError(f"{e['decision_id']}: {table} {e['row_key']} is {'present' if exists else 'absent'}")
            if e["new_value"] == ABSENT:
                if table == "measurement" and con.execute(
                        "SELECT 1 FROM measurement_publication WHERE measurement_id = ?", values).fetchone():
                    raise ValueError(f"{e['decision_id']}: measurement {e['row_key']} still has publication links")
                con.execute(f"DELETE FROM {ident(table)} WHERE {where}", values)
            else:
                if set(types) != set(key):
                    raise ValueError(f"{e['decision_id']}: only a row of a key-only table can be added by an edit")
                con.execute(f"INSERT INTO {ident(table)} ({', '.join(map(ident, key))}) VALUES "
                            f"({', '.join('?' * len(key))})", values)
            log(f"{e['decision_id']}: {table} {e['row_key']} {e['old_value']} -> {e['new_value']}")
            continue
        if field not in types or field in key:
            raise ValueError(f"{e['decision_id']}: {table}.{field} is not an editable column")
        row = con.execute(f"SELECT {ident(field)} FROM {ident(table)} WHERE {where}", values).fetchone()
        if row is None or not v210.same(row[0], stored(e["old_value"], types[field])):
            raise ValueError(f"{e['decision_id']}: {table}.{field} of {e['row_key']} is {row}, expected {e['old_value']!r}")
        con.execute(f"UPDATE {ident(table)} SET {ident(field)} = ? WHERE {where}",
                    [stored(e["new_value"], types[field]), *values])
        log(f"{e['decision_id']}: {table}.{field} of {e['row_key']}: {e['old_value']!r} -> {e['new_value']!r}")


def stored(value, declared):
    """An edit value as stored: an empty cell is NULL and the token '' an empty string (source_entry.pdb_crossrefs holds
    both)."""
    return "" if value == EMPTY else v210.typed(value, declared)


def audit_edit(con, e):
    """The audit.curation_decision row of an evidence edit: object is the row key; the measurement and publication of a
    link are kept as assertion_id and publication_id."""
    key = parse_key(e)
    measurement = int(key["measurement_id"]) if "measurement_id" in key else None
    source = key.get("source_acc")
    if source is None and measurement is not None:
        row = con.execute("SELECT source_acc FROM measurement WHERE measurement_id = ?", (measurement,)).fetchone()
        source = row[0] if row else None
    return (RELEASE, e["decision_id"], e["row_key"], e["field"], e["old_value"], e["new_value"], e["rule"], e["rationale"],
            e["decided_by"], e["decided_at"], source, e["mrdb_acc"], e["table_name"], e["approval"], measurement,
            int(key["publication_id"]) if "publication_id" in key else None)


def keep_v170_tables(con, before, log):
    """As in v2.1.0, and a row the edits removed from a v1.7.0 table is kept: marked present in audit.v170_row_change,
    with its other cells in audit.value_history."""
    rebuild = Reconstruction(con)
    restored = 0
    for name, (names, old_rows) in before.items():
        new_names, new_rows = v210.reconstructed(con, rebuild, name)
        keys = PROJECTIONS[name].keys.split() if name in PROJECTIONS else None
        if keys is None or sorted(new_rows, key=repr) == sorted(old_rows, key=repr):
            continue
        old, new = v210.keyed(names, old_rows, keys), v210.keyed(new_names, new_rows, keys)
        for key in sorted(old.keys() - new.keys()):
            (json_key,) = con.execute(f"SELECT json_array({', '.join('?' * len(key))})", key).fetchone()
            con.execute("INSERT INTO audit.v170_row_change VALUES (?, ?, 1)", (name, json_key))
            for column, value in zip(names, old[key]):
                if column not in keys and value is not None:
                    con.execute("INSERT INTO audit.value_history VALUES (?, ?, ?, ?, ?)",
                                (name, json_key, column, v210.V170_RELEASE, value))
            restored += 1
    if restored:
        log(f"v1.7.0: {restored} rows that the edits removed are kept in audit.v170_row_change")
    v210.keep_v170_tables(con, before, log)


def add_evidence(con, log):
    """Insert the evidence rows; an empty cell is NULL."""
    for table in EVIDENCE_TABLES:
        path = EVIDENCE / f"{table}.tsv"
        rows, types = v210.read_tsv(path), v210.declared_types(con, table)
        if not rows:
            raise ValueError(f"{path.name}: no rows")
        if unknown := set(rows[0]) - set(types):
            raise ValueError(f"{path.name}: no column {sorted(unknown)}")
        columns = list(rows[0])
        con.executemany(f"INSERT INTO {ident(table)} ({', '.join(map(ident, columns))}) "
                        f"VALUES ({', '.join('?' * len(columns))})",
                        [[v210.typed(r[c], types[c]) for c in columns] for r in rows])
        log(f"Evidence: {len(rows)} rows added to {table}")


def add_definitions(con):
    rows = v210.read_tsv(DEFINITIONS)
    if kinds := {r["kind"] for r in rows} - {"vocabulary"}:
        raise ValueError(f"{DEFINITIONS.name}: unknown kind {sorted(kinds)}")
    con.executemany("INSERT INTO vocabulary (table_name, column_name, value, definition) VALUES (?, ?, ?, ?)",
                    [(r["table_name"], r["column_name"], r["value"], r["definition"]) for r in rows])


def check_e1(con):
    """Every E1 record rests on an eligible characterized entry of its class with an active supporting link."""
    bad = con.execute("""
        SELECT f.mrdb_acc FROM function_call f WHERE f.evidence_level = 'E1' AND NOT EXISTS (
            SELECT 1 FROM source_entry s JOIN characterized_entry c USING (source_acc)
            JOIN measurement m USING (source_acc) JOIN measurement_publication p USING (measurement_id)
            WHERE s.mrdb_acc = f.mrdb_acc AND c.e1_eligible = 1 AND c.exp_class = f.exp_class
              AND p.is_active = 1 AND p.counts_as_support = 1)""").fetchall()
    return {a for (a,) in bad}


def add_follow_up(con, before, decisions, log):
    clades = reference_tree.record_clades(con, reference_tree.TREE_ID, reference_tree.PRIMARY)
    entries = dict(con.execute("SELECT source_acc, mrdb_acc FROM source_entry"))
    changed, consensus = function_calls.follow_up(
        before, function_calls_v210.records(con), entries, function_calls_v210.read_hits(),
        function_calls_v210.read_hits(function_calls.HITS), clades, function_calls.signed_records(decisions))
    for acc, field, old, new in changed:
        con.execute(f"UPDATE function_call SET {ident(field)} = ? WHERE mrdb_acc = ?", (new, acc))
        log(f"Follow-up: function_call.{field} of {acc}: {old!r} -> {new!r}")
    log(f"Follow-up: {len(changed)} function_call cells follow from the new E1 records")
    groups = [(r.level, r.group_id) for r in consensus.itertuples()]
    con.executemany("DELETE FROM clade_function_consensus WHERE level = ? AND group_id = ?", groups)
    reference_tree.add_consensus(con, consensus)


def refresh_dictionary(con):
    v210.refresh_dictionary(con)
    con.execute("UPDATE data_dictionary SET release = ?", (RELEASE,))


def build(core210, audit210, decisions_path, out_core, out_audit, log, *, release_date, edits_path=EDITS):
    for path, expected in ((core210, BASE_CORE_SHA256), (audit210, BASE_AUDIT_SHA256)):
        digest = sha256(path)
        if digest != expected:
            raise ValueError(f"Expected v{BASE} SHA-256 {expected} for {path}, got {digest}")
        log(f"Verified v{BASE} {Path(path).name} SHA-256 {digest}")
    decisions = read_decisions(decisions_path)
    edits = read_edits(edits_path)
    log(f"{len(decisions)} signed decisions from {Path(decisions_path).name}, {len(edits)} signed evidence edits from "
        f"{Path(edits_path).name}")

    for out in (out_core, out_audit):
        Path(out).parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".v220-", dir=Path(out_core).parent) as directory:
        tmp_core, tmp_audit = Path(directory) / "core.sqlite", Path(directory) / "audit.sqlite"
        v210.copy(core210, tmp_core)
        v210.copy(audit210, tmp_audit)
        with closing(sqlite3.connect(tmp_core)) as con:
            con.execute("PRAGMA foreign_keys = ON")
            con.execute("ATTACH DATABASE ? AS audit", (str(tmp_audit),))
            rebuild = Reconstruction(con)
            views = {view: v210.view_rows(con, view) for view in v210.COMPAT_VIEWS}
            tables = {name: v210.reconstructed(con, rebuild, name) for name in PROJECTIONS}
            before, weak_e1 = function_calls_v210.records(con), check_e1(con)
            con.execute("BEGIN")
            v210.apply_decisions(con, decisions, log)
            add_evidence(con, log)
            apply_edits(con, edits, log)
            add_definitions(con)
            if new := check_e1(con) - weak_e1:
                raise ValueError(f"E1 without an eligible entry and a supporting paper: {sorted(new)}")
            add_follow_up(con, before, decisions, log)
            v210.keep_compat_views(con, views, log)
            keep_v170_tables(con, tables, log)
            v210.check_vocabulary(con)
            v210.set_metadata(con, {"version": RELEASE, "schema_revision": SCHEMA, "base_release": BASE,
                                    "base_release_sha256": BASE_CORE_SHA256, "release_date": release_date})
            notes = {"function_call": "apply curation/v220 decisions; E2, E3 and clade consensus with the new E1 records "
                                      "(function_calls_v220.py)",
                     "record": "apply curation/v220 decisions", "vocabulary": "add curation/v220/definitions_v220.tsv",
                     "clade_function_consensus": "consensus with the new E1 records (function_calls_v220.py)",
                     "compat_entry_v1": "keep the v1.7.0 values of the changed cells", "release_metadata": "set for v2.2.0"}
            notes |= {t: f"add curation/v220/evidence/{t}.tsv" for t in EVIDENCE_TABLES}
            for table in sorted({e["table_name"] for e in edits}):
                notes[table] = "; ".join(filter(None, (notes.get(table), f"apply {EDITS.name}")))
            if any((d["table_name"], d["field"]) == v210.FLAG for d in decisions):
                notes["record_architecture_flag"] = "apply curation/v220 decisions (gene-model flags)"
            for table, note in notes.items():
                if not con.execute("UPDATE build_provenance SET script = ?, algorithm = algorithm || ?, params = ?, "
                                   "release = ? WHERE table_name = ?",
                                   (SCRIPT, f"; v{RELEASE}: {note}", f"base_release_sha256={BASE_CORE_SHA256}", RELEASE,
                                    table)).rowcount:
                    raise ValueError(f"no build_provenance row for {table}")
            refresh_dictionary(con)
            edit_rows = [audit_edit(con, e) for e in edits]
            con.commit()
            con.execute("DETACH DATABASE audit")
            v210.finish(con, "core")
        core_digest = sha256(tmp_core)

        with closing(sqlite3.connect(tmp_audit)) as con:
            con.execute("PRAGMA foreign_keys = ON")
            con.execute("BEGIN")
            con.executemany("""
                INSERT INTO curation_decision (release, decision_id, object, field, old_value, new_value, rule,
                    rationale, decided_by, decided_at, source_acc, mrdb_acc, table_name, approval)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?)
            """, [(RELEASE, d["decision_id"], d["mrdb_acc"], d["field"], d["old_value"], d["new_value"], d["rule"],
                   d["rationale"], d["decided_by"], d["decided_at"], d["mrdb_acc"], d["table_name"], d["approval"])
                  for d in decisions])
            con.executemany("""
                INSERT INTO curation_decision (release, decision_id, object, field, old_value, new_value, rule,
                    rationale, decided_by, decided_at, source_acc, mrdb_acc, table_name, approval, assertion_id,
                    publication_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", edit_rows)
            v210.set_metadata(con, {"version": RELEASE, "schema_revision": SCHEMA, "base_release": BASE,
                                    "base_release_sha256": BASE_AUDIT_SHA256, "core_sha256": core_digest,
                                    "release_date": release_date})
            refresh_dictionary(con)
            v210.finish(con, "audit")
        tmp_core.replace(out_core)
        tmp_audit.replace(out_audit)
    log(f"Wrote {out_core} ({Path(out_core).stat().st_size:,} bytes), SHA-256 {sha256(out_core)}")
    log(f"Wrote {out_audit} ({Path(out_audit).stat().st_size:,} bytes), SHA-256 {sha256(out_audit)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--core", type=Path, required=True, help="Immutable v2.1.0 core SQLite")
    parser.add_argument("--audit", type=Path, required=True, help="Immutable v2.1.0 audit SQLite")
    parser.add_argument("--decisions", type=Path, default=DECISIONS)
    parser.add_argument("--edits", type=Path, default=EDITS)
    parser.add_argument("--out-core", type=Path, required=True)
    parser.add_argument("--out-audit", type=Path, required=True)
    parser.add_argument("--release-date", required=True, help="YYYY-MM-DD, set at the release step (MAINTENANCE.md)")
    parser.add_argument("--dict-tsv", type=Path, help="Optional flat export of the core data dictionary")
    parser.add_argument("--audit-dict-tsv", type=Path, help="Optional flat export of the audit data dictionary")
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    paths = [p for p in (args.core, args.audit, args.decisions, args.edits, args.out_core, args.out_audit, args.dict_tsv,
                         args.audit_dict_tsv, args.log) if p]
    if len({p.resolve() for p in paths}) != len(paths):
        parser.error("Each input and output must be a different file")
    args.log.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=args.log, filemode="w", level=logging.INFO, format="%(message)s", encoding="utf-8")
    build(args.core, args.audit, args.decisions, args.out_core, args.out_audit, logging.info, release_date=args.release_date,
          edits_path=args.edits)
    for db, out in ((args.out_core, args.dict_tsv), (args.out_audit, args.audit_dict_tsv)):
        if out:
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            export_dictionary(db, out)


if __name__ == "__main__":
    main()
