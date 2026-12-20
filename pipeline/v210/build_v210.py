#!/usr/bin/env python3
"""Build MicroRhodoDB v2.1.0 from the immutable v2.0.1 core and audit files (docs/adr/0006).

v2.1.0 is the first v2 release that changes science. It applies the signed decisions in curation/v210/ (the
record_domain review, 2026-12-19) and adds the record_domain table:

  1. Verify the v2.0.1 SHA-256 checksums and copy both files (the inputs are opened read-only).
  2. Snapshot the v1.7.0 compatibility views and the reconstructed v1.7.0 tables (pipeline/v200/reconstruct_v170.py).
  3. Apply each decision, only if the current value equals the recorded old value. Values are typed by the column's
     declared type; an empty value is NULL; a record_architecture_flag decision inserts the flag.
  4. Add the new vocabulary and status definitions (definitions_v210.tsv) and the record_domain table
     (pipeline/v210/record_domain.py, with the curated retinal sites), with its data dictionary entries.
  5. Keep v1.7.0 exact: a compatibility-view cell the decisions change keeps its v1.7.0 value as a source-entry
     override (compat_entry_v1), and a reconstructed v1.7.0 cell keeps it in audit.value_history. Both are verified.
  6. Record the decisions in audit.curation_decision (release 2.1.0); update release_metadata, build_provenance and the
     data dictionaries; check integrity and foreign keys.

  7. MR_RT_005 becomes the canonical tree (reference_tree_v210.py): its nodes, the MR_CLD5 clades under their approved
     names, every record's clade, the E1 consensus and the crosswalk from MR_CLD3. The function calls that follow from
     the new clades change by the unchanged rules (function_calls_v210.py). Done after step 3, before steps 5 and 6.

MR_RT_003 and MR_RT_004 stay for the v1.7.0 compatibility views. The identification bundle is built separately.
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline" / "v200"))
sys.path.insert(0, str(ROOT / "pipeline" / "v210"))
from v200_lib import export_dictionary, ident, readonly_uri, sha256  # noqa: E402
from v170_projections import PROJECTIONS  # noqa: E402
from reconstruct_v170 import Reconstruction  # noqa: E402
import function_calls_v210 as function_calls  # noqa: E402
import record_domain  # noqa: E402
import reference_tree_v210 as reference_tree  # noqa: E402

RELEASE = "2.1.0"
SCHEMA = "v210.1"
BASE = "2.0.1"
BASE_CORE_SHA256 = "b035905c6d9f80be7adc323a24734352cbd8bd6ae6361ac608a397fcb34c34a3"
BASE_AUDIT_SHA256 = "ad4cbfc895394dcb088127a6514b0671f64ed67ea8d67a464fbed87e129d411f"
SCRIPT = "pipeline/v210/build_v210.py"
CURATION = ROOT / "curation" / "v210"
DECISIONS = CURATION / "curation_v210_signed.tsv"
DEFINITIONS = CURATION / "definitions_v210.tsv"
TABLE_DEFS = CURATION / "table_definitions_v210_additions.tsv"
COLUMN_DEFS = CURATION / "column_definitions_v210_additions.tsv"
TREE_COLUMN_DEFS = CURATION / "column_definitions_v210_tree.tsv"
HMM_DIR = ROOT / "refpkg" / "MR_RT_003" / "hmm"
FIELDS = ("decision_id", "mrdb_acc", "table_name", "field", "old_value", "new_value", "rule", "rationale",
          "decided_by", "decided_at", "approval")
FLAG = ("record_architecture_flag", "flag")
COMPAT_VIEWS = ("v_master", "v_record_clade_mr_cld4")
V170_RELEASE = "1.7.0"


# ---------------------------------------------------------------------------------------------------- decisions

def read_tsv(path):
    with Path(path).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def read_decisions(path):
    rows = read_tsv(path)
    with Path(path).open(encoding="utf-8", newline="") as stream:
        header = tuple(next(csv.reader(stream, delimiter="\t")))
    if header != FIELDS:
        raise ValueError(f"{path}: columns {header} != {list(FIELDS)}")
    for row in rows:
        if not row["decided_by"] or row["decided_by"] == "UNSIGNED" or not row["decided_at"] or not row["approval"]:
            raise ValueError(f"{row['decision_id']} is not signed")
    if len({row["decision_id"] for row in rows}) != len(rows):
        raise ValueError(f"{path}: duplicate decision_id")
    cells = [(r["mrdb_acc"], r["table_name"], r["field"], r["new_value"] if (r["table_name"], r["field"]) == FLAG
              else "") for r in rows]
    if len(set(cells)) != len(cells):
        raise ValueError(f"{path}: two decisions change the same cell")
    return rows


def declared_types(con, table):
    return {row[1]: row[2].upper() for row in con.execute(f"PRAGMA main.table_info({ident(table)})")}


def typed(value, declared):
    """A decision value as stored: '' is NULL, INTEGER and REAL columns hold numbers."""
    if value == "":
        return None
    if declared == "INTEGER":
        return int(value)
    if declared == "REAL":
        return float(value)
    return value


def same(stored, expected):
    if isinstance(stored, float) and isinstance(expected, float):
        return abs(stored - expected) < 1e-9
    return stored == expected


def apply_decisions(con, decisions, log):
    for d in decisions:
        table, field, acc = d["table_name"], d["field"], d["mrdb_acc"]
        if (table, field) == FLAG:
            present = con.execute("SELECT 1 FROM record_architecture_flag WHERE mrdb_acc = ? AND flag = ?",
                                  (acc, d["new_value"])).fetchone()
            if d["old_value"] != "" or present:
                raise ValueError(f"{d['decision_id']}: flag {d['new_value']} of {acc} is already set")
            con.execute("INSERT INTO record_architecture_flag (mrdb_acc, flag) VALUES (?, ?)", (acc, d["new_value"]))
            log(f"{d['decision_id']}: {acc} flag {d['new_value']} added")
            continue
        types = declared_types(con, table)
        if field not in types or "mrdb_acc" not in types:
            raise ValueError(f"{d['decision_id']}: {table}.{field} is not a record-level core column")
        row = con.execute(f"SELECT {ident(field)} FROM {ident(table)} WHERE mrdb_acc = ?", (acc,)).fetchone()
        if row is None or not same(row[0], typed(d["old_value"], types[field])):
            raise ValueError(f"{d['decision_id']}: {table}.{field} of {acc} is {row}, expected {d['old_value']!r}")
        con.execute(f"UPDATE {ident(table)} SET {ident(field)} = ? WHERE mrdb_acc = ?",
                    (typed(d["new_value"], types[field]), acc))
        log(f"{d['decision_id']}: {table}.{field} of {acc}: {d['old_value']!r} -> {d['new_value']!r}")


# ------------------------------------------------------------------------------------- v1.7.0 kept exact

def view_rows(con, view):
    cursor = con.execute(f"SELECT * FROM {ident(view)}")
    names = [c[0] for c in cursor.description]
    key = names.index("source_acc")
    return names, {row[key]: row for row in cursor}


def keep_compat_views(con, before, log):
    """Store the v1.7.0 value of every compatibility-view cell the build changed as a source-entry override."""
    changed = 0
    for view, (names, old_rows) in before.items():
        _, new_rows = view_rows(con, view)
        if old_rows.keys() != new_rows.keys():
            raise ValueError(f"{view}: the build changed its source entries")
        for acc, old in old_rows.items():
            differences = {c: o for c, o, n in zip(names, old, new_rows[acc]) if o != n}
            if not differences:
                continue
            row = con.execute("SELECT overrides FROM compat_entry_v1 WHERE source_acc = ?", (acc,)).fetchone()
            overrides = json.loads(row[0]) if row else {}
            overrides.setdefault(view, {}).update(differences)
            text = json.dumps(overrides, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if row:
                con.execute("UPDATE compat_entry_v1 SET overrides = ? WHERE source_acc = ?", (text, acc))
            else:
                con.execute("INSERT INTO compat_entry_v1 (source_acc, overrides) VALUES (?, ?)", (acc, text))
            changed += len(differences)
        _, kept = view_rows(con, view)
        if kept != old_rows:
            raise ValueError(f"{view}: overrides do not restore the v1.7.0 rows")
    log(f"Compatibility views: {changed} cells kept at their v1.7.0 values")


def reconstructed(con, rebuild, name):
    cursor = con.execute(rebuild.query(name))
    return [c[0] for c in cursor.description], list(cursor)


def keyed(names, rows, keys):
    index = [names.index(k) for k in keys]
    out = {}
    for row in rows:
        out[tuple(row[i] for i in index)] = row
    if len(out) != len(rows):
        raise ValueError("reconstructed rows are not unique by their key")
    return out


def keep_v170_tables(con, before, log):
    """Store the v1.7.0 value of every reconstructed v1.7.0 cell the build changed in audit.value_history, and mark a
    row the build added (a new architecture flag) as absent from v1.7.0 in audit.v170_row_change."""
    rebuild = Reconstruction(con)
    added = 0
    for name, (names, old_rows) in before.items():
        new_names, new_rows = reconstructed(con, rebuild, name)
        if sorted(new_rows, key=repr) == sorted(old_rows, key=repr):
            continue
        if name not in PROJECTIONS:
            raise ValueError(f"v1.7.0 {name} changed and is not a keyed projection")
        keys = PROJECTIONS[name].keys.split()
        old, new = keyed(names, old_rows, keys), keyed(new_names, new_rows, keys)
        if old.keys() - new.keys():
            raise ValueError(f"v1.7.0 {name}: the build removed rows {sorted(old.keys() - new.keys())[:5]}")
        for key in sorted(new.keys() - old.keys()):   # rows the decisions add (a flag) are absent from v1.7.0
            (json_key,) = con.execute(f"SELECT json_array({', '.join('?' * len(key))})", key).fetchone()
            con.execute("INSERT INTO audit.v170_row_change VALUES (?, ?, 0)", (name, json_key))
            added += 1
        for key, row in old.items():
            for column, o, n in zip(names, row, new[key]):
                if o == n:
                    continue
                (json_key,) = con.execute(f"SELECT json_array({', '.join('?' * len(key))})", key).fetchone()
                if con.execute("SELECT 1 FROM audit.value_history WHERE table_name = ? AND key = ? AND field = ?",
                               (name, json_key, column)).fetchone():
                    raise ValueError(f"v1.7.0 {name} {key} {column}: already in value_history yet changed")
                con.execute("INSERT INTO audit.value_history VALUES (?, ?, ?, ?, ?)",
                            (name, json_key, column, V170_RELEASE, o))
                added += 1
        _, kept = reconstructed(con, Reconstruction(con), name)
        if sorted(kept, key=repr) != sorted(old_rows, key=repr):
            raise ValueError(f"v1.7.0 {name}: value_history does not restore the published rows")
    log(f"v1.7.0 tables: {added} cells and added rows kept in audit.value_history and audit.v170_row_change")


# --------------------------------------------------------------------------- vocabulary, record_domain, metadata

def add_definitions(con, log):
    rows = read_tsv(DEFINITIONS)
    for r in rows:
        if r["kind"] == "vocabulary":
            con.execute("INSERT INTO vocabulary (table_name, column_name, value, definition) VALUES (?, ?, ?, ?)",
                        (r["table_name"], r["column_name"], r["value"], r["definition"]))
        elif r["kind"] == "status_definition":
            if not con.execute("UPDATE status_definition SET definition = ? WHERE status = ?",
                               (r["definition"], r["value"])).rowcount:
                raise ValueError(f"no status {r['value']}")
        else:
            raise ValueError(f"{DEFINITIONS}: unknown kind {r['kind']}")
    log(f"Definitions: {len(rows)} vocabulary values and status definitions")


def add_record_domain(con, threads, log):
    seqs = dict(con.execute("SELECT mrdb_acc, sequence FROM record"))
    rows = record_domain.domain_rows(seqs, HMM_DIR, threads, exceptions=record_domain.read_exceptions())
    record_domain.add_table(con, rows)
    for column, values in (("model", ("PF01036", "PF18761")), ("site_source", ("alignment", "curated")),
                           ("is_primary", (0, 1)), ("is_call_domain", (0, 1))):
        (definition,) = [r["definition"] for r in read_tsv(COLUMN_DEFS) if r["column_name"] == column]
        con.executemany("INSERT INTO vocabulary (table_name, column_name, value, definition) VALUES (?, ?, ?, ?)",
                        [("record_domain", column, str(v), f"{v}. {definition}") for v in values])
    (table,) = [r for r in read_tsv(TABLE_DEFS) if r["table_name"] == "record_domain"]
    columns = {r["column_name"]: r for r in read_tsv(COLUMN_DEFS) if r["table_name"] == "record_domain"}
    info = con.execute("PRAGMA main.table_info(record_domain)").fetchall()
    if [c[1] for c in info] != list(columns):
        raise ValueError("record_domain columns differ from column_definitions_v210_additions.tsv")
    con.executemany("INSERT INTO data_dictionary VALUES (?, 'table', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'table', ?)", [
        ("record_domain", table["group"], table["description"], len(rows), cid + 1, name, declared, int(pk > 0),
         columns[name]["definition"], columns[name]["units_or_values"], RELEASE)
        for cid, name, declared, _, _, pk in info])
    log(f"record_domain: {len(rows):,} domains for {len(seqs):,} records")


def add_reference_tree(con, log):
    """MR_RT_005 with its clades and record clades, and the function calls that follow (step 7)."""
    reference_tree.verify_package()
    reference_tree.add_tree(con)
    reference_tree.add_clades(con)
    bases = reference_tree.add_assignments(con)
    reference_tree.update_views(con)
    log(f"MR_RT_005: {', '.join(f'{n:,} {b}' for b, n in sorted(bases.items()))}")
    clades = {tree: reference_tree.record_clades(con, tree, model) for tree, model in (
        (reference_tree.OLD_TREE, reference_tree.OLD_PRIMARY), (reference_tree.TREE_ID, reference_tree.PRIMARY))}
    entries = dict(con.execute("SELECT source_acc, mrdb_acc FROM source_entry"))
    changed, consensus = function_calls.changes(function_calls.records(con), entries, function_calls.read_hits(),
                                                clades[reference_tree.OLD_TREE], clades[reference_tree.TREE_ID])
    for acc, field, old, new in changed:
        con.execute(f"UPDATE function_call SET {ident(field)} = ? WHERE mrdb_acc = ?", (new, acc))
        log(f"MR_CLD5: function_call.{field} of {acc}: {old!r} -> {new!r}")
    reference_tree.add_consensus(con, consensus)
    reference_tree.add_crosswalk(con)
    con.execute("DELETE FROM vocabulary WHERE table_name = 'function_call' AND column_name = 'basis' "
                "AND value LIKE 'motif+phylogeny:MR_CLD3%'")
    for table, text in (("clade_crosswalk", "Overlap of the MR_CLD3 clades with the clades of other schemes, the current "
                         "MR_CLD5 included: shared records or source entries, and fractions."),
                        ("build_provenance", "Source data, transformation and frozen input parameters of each core table, "
                         "with the release that last changed it.")):
        con.execute("UPDATE data_dictionary SET object_description = ? WHERE object_name = ?", (text, table))
    types = {t: declared_types(con, t) for t in ("clade",)}
    for r in read_tsv(TREE_COLUMN_DEFS):
        key = (r["table_name"], r["column_name"])
        if con.execute("UPDATE data_dictionary SET definition = ?, units_or_values = ? WHERE object_name = ? "
                       "AND column_name = ?", (r["definition"], r["units_or_values"], *key)).rowcount:
            continue
        if r["column_name"] not in types.get(r["table_name"], {}):
            raise ValueError(f"{TREE_COLUMN_DEFS.name}: no column {'.'.join(key)}")
        con.execute("""
            INSERT INTO data_dictionary
            SELECT object_name, object_type, object_group, object_description, n_rows,
                   (SELECT cid + 1 FROM pragma_table_info(?) WHERE name = ?), ?, ?, 0, ?, ?, definition_scope, release
            FROM data_dictionary WHERE object_name = ? AND ordinal = 1
        """, (*key, r["column_name"], types[r["table_name"]][r["column_name"]], r["definition"], r["units_or_values"],
              r["table_name"]))


def refresh_dictionary(con):
    size = con.execute("SELECT count(*) FROM data_dictionary").fetchone()[0]
    for (name,) in con.execute("SELECT DISTINCT object_name FROM data_dictionary").fetchall():
        n = size if name == "data_dictionary" else con.execute(f"SELECT count(*) FROM {ident(name)}").fetchone()[0]
        con.execute("UPDATE data_dictionary SET n_rows = ?, release = ? WHERE object_name = ?", (n, RELEASE, name))


def set_metadata(con, values):
    for key, value in values.items():
        con.execute("INSERT INTO release_metadata (key, value) VALUES (?, ?) "
                    "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))


def check_vocabulary(con):
    """Every value of a controlled core column has a vocabulary definition."""
    missing = []
    for table, column in con.execute("SELECT DISTINCT table_name, column_name FROM vocabulary").fetchall():
        if column not in declared_types(con, table):
            continue
        missing += [(table, column, v) for (v,) in con.execute(f"""
            SELECT DISTINCT CAST({ident(column)} AS TEXT) FROM {ident(table)} WHERE {ident(column)} IS NOT NULL
            EXCEPT SELECT value FROM vocabulary WHERE table_name = ? AND column_name = ?""", (table, column))]
    if missing:
        raise ValueError(f"values without a vocabulary definition (first ten): {missing[:10]}")


def finish(con, label):
    violations = con.execute("PRAGMA main.foreign_key_check").fetchmany(10)
    if violations:
        raise ValueError(f"{label}: foreign-key violations (first ten) {violations}")
    con.commit()
    con.execute("VACUUM")
    if con.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError(f"{label}: integrity check failed")


def copy(src, dst):
    with closing(sqlite3.connect(readonly_uri(src), uri=True)) as source, closing(sqlite3.connect(dst)) as target:
        source.backup(target)


# ------------------------------------------------------------------------------------------------------- build

def build(core201, audit201, decisions_path, out_core, out_audit, log, *, release_date, threads=4):
    for path, expected in ((core201, BASE_CORE_SHA256), (audit201, BASE_AUDIT_SHA256)):
        digest = sha256(path)
        if digest != expected:
            raise ValueError(f"Expected v{BASE} SHA-256 {expected} for {path}, got {digest}")
        log(f"Verified v{BASE} {Path(path).name} SHA-256 {digest}")
    decisions = read_decisions(decisions_path)
    log(f"{len(decisions)} signed decisions from {Path(decisions_path).name}")

    for out in (out_core, out_audit):
        Path(out).parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".v210-", dir=Path(out_core).parent) as directory:
        tmp_core, tmp_audit = Path(directory) / "core.sqlite", Path(directory) / "audit.sqlite"
        copy(core201, tmp_core)
        copy(audit201, tmp_audit)

        with closing(sqlite3.connect(tmp_core)) as con:
            con.execute("PRAGMA foreign_keys = ON")
            con.execute("ATTACH DATABASE ? AS audit", (str(tmp_audit),))
            rebuild = Reconstruction(con)
            views = {view: view_rows(con, view) for view in COMPAT_VIEWS}
            tables = {name: reconstructed(con, rebuild, name) for name in PROJECTIONS}
            log(f"Snapshot: {len(views)} compatibility views, {len(tables)} reconstructed v1.7.0 tables")
            con.execute("BEGIN")
            apply_decisions(con, decisions, log)
            add_reference_tree(con, log)
            add_definitions(con, log)
            add_record_domain(con, threads, log)
            keep_compat_views(con, views, log)
            keep_v170_tables(con, tables, log)
            check_vocabulary(con)
            set_metadata(con, {"version": RELEASE, "schema_revision": SCHEMA, "base_release": BASE,
                               "base_release_sha256": BASE_CORE_SHA256, "release_date": release_date})
            changed = sorted({d["table_name"] for d in decisions}
                             | {"compat_entry_v1", "release_metadata", "status_definition", "vocabulary"})
            for table in changed:
                con.execute("""
                    UPDATE build_provenance
                    SET script = ?, algorithm = algorithm || '; v2.1.0: apply curation/v210 decisions',
                        params = ?, release = ?
                    WHERE table_name = ?
                """, (SCRIPT, f"base_release_sha256={BASE_CORE_SHA256}", RELEASE, table))
            for table in ("tree", "tree_node", "tree_edge", "clade", "clade_tip", "clade_assignment",
                          "clade_function_consensus", "clade_crosswalk", "function_call"):
                con.execute("""
                    UPDATE build_provenance
                    SET source_data = source_data || ', refpkg/MR_RT_005', script = ?, release = ?,
                        algorithm = algorithm || ?, params = ?
                    WHERE table_name = ?
                """, (SCRIPT, RELEASE, "; v2.1.0: E2, E3 and clade consensus on MR_CLD5 (function_calls_v210.py)"
                      if table == "function_call" else "; v2.1.0: add MR_RT_005 / MR_CLD5 (reference_tree_v210.py)",
                      f"base_release_sha256={BASE_CORE_SHA256}", table))
            con.execute("INSERT INTO build_provenance VALUES (?, ?, ?, ?, ?, ?)", (
                "record_domain", "record, refpkg/MR_RT_003/hmm, curation/v210/retinal_site_exceptions_v210.tsv",
                "pipeline/v210/record_domain.py",
                "Merge the pieces of each PF01036/PF18761 domain and read each domain's retinal site "
                "(tools/rhodopsin_domains.py, docs/adr/0006)",
                "hmmsearch 3.4, Z=5466, domain E<=1e-3, pieces>=2 bits, gap<=150, overlap<=20 (PF18761 <=64)",
                RELEASE))
            refresh_dictionary(con)
            con.commit()
            con.execute("DETACH DATABASE audit")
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
                               "release_date": release_date})
            refresh_dictionary(con)
            finish(con, "audit")

        tmp_core.replace(out_core)
        tmp_audit.replace(out_audit)
    log(f"Wrote {out_core} ({Path(out_core).stat().st_size:,} bytes), SHA-256 {sha256(out_core)}")
    log(f"Wrote {out_audit} ({Path(out_audit).stat().st_size:,} bytes), SHA-256 {sha256(out_audit)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--core", type=Path, required=True, help="Immutable v2.0.1 core SQLite")
    parser.add_argument("--audit", type=Path, required=True, help="Immutable v2.0.1 audit SQLite")
    parser.add_argument("--decisions", type=Path, default=DECISIONS)
    parser.add_argument("--out-core", type=Path, required=True)
    parser.add_argument("--out-audit", type=Path, required=True)
    parser.add_argument("--release-date", required=True, help="YYYY-MM-DD, set at the release step (MAINTENANCE.md)")
    parser.add_argument("--threads", type=int, default=4)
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
    build(args.core, args.audit, args.decisions, args.out_core, args.out_audit, logging.info,
          release_date=args.release_date, threads=args.threads)
    for db, out in ((args.out_core, args.dict_tsv), (args.out_audit, args.audit_dict_tsv)):
        if out:
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            export_dictionary(db, out)


if __name__ == "__main__":
    main()
