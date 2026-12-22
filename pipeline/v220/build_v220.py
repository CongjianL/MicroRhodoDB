#!/usr/bin/env python3
"""Build MicroRhodoDB v2.2.0 from the immutable v2.1.0 core and audit files.

v2.2.0 corrects function calls. Trees, clades, membership and schema (v210.1) are those of v2.1.0.

  1. Verify the v2.1.0 SHA-256 checksums and copy both files (the inputs are opened read-only).
  2. Snapshot the v1.7.0 compatibility views and the reconstructed v1.7.0 tables.
  3. Apply each signed decision of curation/v220/, only if the current value equals the recorded old value.
  4. Add the evidence of the new E1 records (curation/v220/evidence/, one file per table) and the new vocabulary.
  5. Run the E2, E3 and clade-consensus rules again with the new E1 records (function_calls_v220.py). A call that a
     signed decision sets stays as signed.
  6. Keep v1.7.0 exact, record the decisions in audit.curation_decision (release 2.2.0), and update release_metadata,
     build_provenance and the data dictionaries. Check integrity, foreign keys and vocabulary.
"""
import argparse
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
DEFINITIONS = CURATION / "definitions_v220.tsv"
EVIDENCE = CURATION / "evidence"
EVIDENCE_TABLES = ("publication", "characterized_entry", "measurement", "measurement_publication")   # in insert order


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


def build(core210, audit210, decisions_path, out_core, out_audit, log, *, release_date):
    for path, expected in ((core210, BASE_CORE_SHA256), (audit210, BASE_AUDIT_SHA256)):
        digest = sha256(path)
        if digest != expected:
            raise ValueError(f"Expected v{BASE} SHA-256 {expected} for {path}, got {digest}")
        log(f"Verified v{BASE} {Path(path).name} SHA-256 {digest}")
    decisions = v210.read_decisions(decisions_path)
    log(f"{len(decisions)} signed decisions from {Path(decisions_path).name}")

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
            add_definitions(con)
            if new := check_e1(con) - weak_e1:
                raise ValueError(f"E1 without an eligible entry and a supporting paper: {sorted(new)}")
            add_follow_up(con, before, decisions, log)
            v210.keep_compat_views(con, views, log)
            v210.keep_v170_tables(con, tables, log)
            v210.check_vocabulary(con)
            v210.set_metadata(con, {"version": RELEASE, "schema_revision": SCHEMA, "base_release": BASE,
                                    "base_release_sha256": BASE_CORE_SHA256, "release_date": release_date})
            notes = {"function_call": "apply curation/v220 decisions; E2, E3 and clade consensus with the new E1 records "
                                      "(function_calls_v220.py)",
                     "record": "apply curation/v220 decisions", "vocabulary": "add curation/v220/definitions_v220.tsv",
                     "clade_function_consensus": "consensus with the new E1 records (function_calls_v220.py)",
                     "compat_entry_v1": "keep the v1.7.0 values of the changed cells", "release_metadata": "set for v2.2.0"}
            notes |= {t: f"add curation/v220/evidence/{t}.tsv" for t in EVIDENCE_TABLES}
            for table, note in notes.items():
                if not con.execute("UPDATE build_provenance SET script = ?, algorithm = algorithm || ?, params = ?, "
                                   "release = ? WHERE table_name = ?",
                                   (SCRIPT, f"; v{RELEASE}: {note}", f"base_release_sha256={BASE_CORE_SHA256}", RELEASE,
                                    table)).rowcount:
                    raise ValueError(f"no build_provenance row for {table}")
            refresh_dictionary(con)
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
    parser.add_argument("--out-core", type=Path, required=True)
    parser.add_argument("--out-audit", type=Path, required=True)
    parser.add_argument("--release-date", required=True, help="YYYY-MM-DD, set at the release step (MAINTENANCE.md)")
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
    build(args.core, args.audit, args.decisions, args.out_core, args.out_audit, logging.info, release_date=args.release_date)
    for db, out in ((args.out_core, args.dict_tsv), (args.out_audit, args.audit_dict_tsv)):
        if out:
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            export_dictionary(db, out)


if __name__ == "__main__":
    main()
