#!/usr/bin/env python3
"""Build MicroRhodoDB v2.0.1 from the immutable v2.0.0 core and audit files.

v2.0.1 is a correction release. It applies the signed decisions in curation/v201/ and changes nothing else: the
records, source entries, calls, evidence levels, function classes, clades and schema (v200.1) are those of v2.0.0.

  1. Verify the v2.0.0 SHA-256 checksums and copy both files (the inputs are opened read-only).
  2. Apply each decision to the core, only if the current value equals the recorded old value.
  3. Keep the v1.7.0 compatibility views exact: for every source entry of a changed record, store the v1.7.0 value
     in compat_entry_v1.overrides when it differs from the new record value, and drop the override otherwise.
  4. Record the decisions in audit.curation_decision (release 2.0.1).
  5. Update release_metadata, build_provenance and the data dictionaries; check integrity and foreign keys.

The v1.7.0 tables stay reconstructable from the v2.0.1 pair (pipeline/v200/reconstruct_v170.py).
"""

import argparse
import csv
import json
import logging
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v200"))
from v200_lib import export_dictionary, ident, readonly_uri, sha256  # noqa: E402

RELEASE = "2.0.1"
RELEASE_DATE = "2026-12-17"
SCHEMA = "v200.1"
BASE = "2.0.0"
BASE_CORE_SHA256 = "ba05fcac5acaea4fd0a660351da18f5acf0bd7861cdbe7fc8b416aa423c86cca"
BASE_AUDIT_SHA256 = "dbcb1e8e86018307c607a3258473381e0a980a1a75e0145e297e5a8ec287c14d"
SCRIPT = "pipeline/v201/build_v201.py"
DECISIONS = Path(__file__).resolve().parents[2] / "curation" / "v201" / "curation_v201_signed.tsv"
FIELDS = ("decision_id", "mrdb_acc", "table_name", "field", "old_value", "new_value", "rule", "rationale",
          "decided_by", "decided_at", "approval")
# Record-level core columns that may be corrected, with the v1.7.0 compatibility view column that shows them.
CORRECTABLE = {("function_call", "call_conflict_detail"): ("v_master", "call_conflict_detail")}


def read_decisions(path):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError(f"{path}: columns {reader.fieldnames} != {list(FIELDS)}")
        rows = list(reader)
    for row in rows:
        if (row["table_name"], row["field"]) not in CORRECTABLE:
            raise ValueError(f"{row['decision_id']}: {row['table_name']}.{row['field']} is not correctable")
        if not row["decided_by"] or row["decided_by"] == "UNSIGNED" or not row["decided_at"]:
            raise ValueError(f"{row['decision_id']} is not signed")
    if len({row["decision_id"] for row in rows}) != len(rows):
        raise ValueError(f"{path}: duplicate decision_id")
    return rows


def copy(src, dst):
    with closing(sqlite3.connect(readonly_uri(src), uri=True)) as source, closing(sqlite3.connect(dst)) as target:
        source.backup(target)


def set_override(con, source_acc, view, column, value, keep):
    row = con.execute("SELECT overrides FROM compat_entry_v1 WHERE source_acc = ?", (source_acc,)).fetchone()
    overrides = json.loads(row[0]) if row else {}
    fields = overrides.setdefault(view, {})
    if keep:
        fields[column] = value
    else:
        fields.pop(column, None)
    if not fields:
        del overrides[view]
    text = json.dumps(overrides, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if row:
        con.execute("UPDATE compat_entry_v1 SET overrides = ? WHERE source_acc = ?", (text, source_acc))
    else:
        con.execute("INSERT INTO compat_entry_v1 (source_acc, overrides) VALUES (?, ?)", (source_acc, text))


def apply_core(con, decisions, log):
    for d in decisions:
        table, field = d["table_name"], d["field"]
        view, column = CORRECTABLE[(table, field)]
        current = con.execute(f"SELECT {ident(field)} FROM {ident(table)} WHERE mrdb_acc = ?",
                              (d["mrdb_acc"],)).fetchone()
        if current is None or (current[0] or "") != d["old_value"]:
            raise ValueError(f"{d['decision_id']}: {table}.{field} of {d['mrdb_acc']} is {current}, "
                             f"expected {d['old_value']!r}")
        path = f"$.{view}.{column}"
        entries = con.execute(f"""
            SELECT s.source_acc, json_type(c.overrides, '{path}') IS NOT NULL, json_extract(c.overrides, '{path}')
            FROM source_entry s LEFT JOIN compat_entry_v1 c USING (source_acc)
            WHERE s.mrdb_acc = ? ORDER BY s.source_acc
        """, (d["mrdb_acc"],)).fetchall()
        legacy = {acc: (value if present else d["old_value"]) for acc, present, value in entries}
        con.execute(f"UPDATE {ident(table)} SET {ident(field)} = ? WHERE mrdb_acc = ?",
                    (d["new_value"] or None, d["mrdb_acc"]))
        for acc, value in legacy.items():
            set_override(con, acc, view, column, value, value != d["new_value"])
        log(f"{d['decision_id']}: {table}.{field} of {d['mrdb_acc']} set; v1.7.0 values kept for "
            + ", ".join(f"{acc}={'override' if value != d['new_value'] else 'record'}" for acc, value in legacy.items()))


def refresh_dictionary(con):
    """Recount n_rows and stamp the release; the schema is unchanged."""
    size = con.execute("SELECT count(*) FROM data_dictionary").fetchone()[0]
    for (name,) in con.execute("SELECT DISTINCT object_name FROM data_dictionary").fetchall():
        n = size if name == "data_dictionary" else con.execute(f"SELECT count(*) FROM {ident(name)}").fetchone()[0]
        con.execute("UPDATE data_dictionary SET n_rows = ?, release = ? WHERE object_name = ?", (n, RELEASE, name))


def set_metadata(con, values):
    for key, value in values.items():
        con.execute("INSERT INTO release_metadata (key, value) VALUES (?, ?) "
                    "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))


def finish(con, label):
    violations = con.execute("PRAGMA foreign_key_check").fetchmany(10)
    if violations:
        raise ValueError(f"{label}: foreign-key violations (first ten) {violations}")
    con.commit()
    con.execute("VACUUM")
    if con.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError(f"{label}: integrity check failed")


def build(core200, audit200, decisions_path, out_core, out_audit, log):
    for path, expected in ((core200, BASE_CORE_SHA256), (audit200, BASE_AUDIT_SHA256)):
        digest = sha256(path)
        if digest != expected:
            raise ValueError(f"Expected v{BASE} SHA-256 {expected} for {path}, got {digest}")
        log(f"Verified v{BASE} {path.name} SHA-256 {digest}")
    decisions = read_decisions(decisions_path)
    log(f"{len(decisions)} signed decisions from {decisions_path.name}")

    for out in (out_core, out_audit):
        out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".v201-", dir=out_core.parent) as directory:
        tmp_core, tmp_audit = Path(directory) / "core.sqlite", Path(directory) / "audit.sqlite"
        copy(core200, tmp_core)
        copy(audit200, tmp_audit)

        with closing(sqlite3.connect(tmp_core)) as con:
            con.execute("PRAGMA foreign_keys = ON")
            con.execute("BEGIN")
            apply_core(con, decisions, log)
            set_metadata(con, {"version": RELEASE, "schema_revision": SCHEMA, "base_release": BASE,
                               "base_release_sha256": BASE_CORE_SHA256, "release_date": RELEASE_DATE})
            changed = sorted({d["table_name"] for d in decisions} | {"compat_entry_v1", "release_metadata"})
            for table in changed:
                con.execute("""
                    UPDATE build_provenance
                    SET script = ?, algorithm = algorithm || '; v2.0.1: apply curation/v201 decisions',
                        params = ?, release = ?
                    WHERE table_name = ?
                """, (SCRIPT, f"base_release_sha256={BASE_CORE_SHA256}", RELEASE, table))
            refresh_dictionary(con)
            finish(con, "core")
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
            set_metadata(con, {"version": RELEASE, "schema_revision": SCHEMA, "base_release": BASE,
                               "base_release_sha256": BASE_AUDIT_SHA256, "core_sha256": core_digest,
                               "release_date": RELEASE_DATE})
            refresh_dictionary(con)
            finish(con, "audit")

        tmp_core.replace(out_core)
        tmp_audit.replace(out_audit)
    log(f"Wrote {out_core} ({out_core.stat().st_size:,} bytes), SHA-256 {sha256(out_core)}")
    log(f"Wrote {out_audit} ({out_audit.stat().st_size:,} bytes), SHA-256 {sha256(out_audit)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--core", type=Path, required=True, help="Immutable v2.0.0 core SQLite")
    parser.add_argument("--audit", type=Path, required=True, help="Immutable v2.0.0 audit SQLite")
    parser.add_argument("--decisions", type=Path, default=DECISIONS)
    parser.add_argument("--out-core", type=Path, required=True)
    parser.add_argument("--out-audit", type=Path, required=True)
    parser.add_argument("--dict-tsv", type=Path, help="Optional flat export of the core data dictionary")
    parser.add_argument("--audit-dict-tsv", type=Path, help="Optional flat export of the audit data dictionary")
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    paths = [p for p in (args.core, args.audit, args.decisions, args.out_core, args.out_audit, args.dict_tsv,
                         args.audit_dict_tsv, args.log) if p]
    if len({p.resolve() for p in paths}) != len(paths):
        parser.error("Each input and output must be a different file")
    args.log.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=args.log, filemode="w", level=logging.INFO, format="%(message)s", encoding="utf-8")
    build(args.core, args.audit, args.decisions, args.out_core, args.out_audit, logging.info)
    for db, out in ((args.out_core, args.dict_tsv), (args.out_audit, args.audit_dict_tsv)):
        if out:
            out.parent.mkdir(parents=True, exist_ok=True)
            export_dictionary(db, out)


if __name__ == "__main__":
    main()
