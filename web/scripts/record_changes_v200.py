#!/usr/bin/env python
"""Per-source-entry website values that differ between v1.7.0 and v2.0.0, from independent SQL.

The v1.7.0 side reads the published v1.7.0 tables and v_master. The v2.0.0 side reads the v2 core tables (and the
audit file for the retired func_class_v14) through web/scripts/audit_queries.py; neither side imports the exporter.
Every difference must follow from ADR 0005: a non-representative source entry takes its record's value, the record's
E1 call is made once (MRDB001659 and MRDB001838 become E1 at record level), and the two pointers that v2 no longer
stores per entry (exact_duplicate_of, e1_representative) are derived from the record. From v2.0.1, a value set by a
signed v2 correction (audit.curation_decision, release 2.0.1 or later) is also explained. `explain()` checks that and
returns the reason for each changed cell.

    python web/scripts/record_changes_v200.py --v170 OLD.sqlite --db CORE.sqlite --audit AUDIT.sqlite \
        --out tests/data/web_record_changes_v200.json
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_queries import SOURCE_FIELDS  # noqa: E402

V170_SQL = """
SELECT v.*, f.e2_ref, f.e2_identity, f.override_rule, m.status_reason, p.reviewed, r.pocket_string_br,
       n.novel_family_hit AS novel_family_flag, (a.representative_source_acc = v.source_acc) AS is_mrdb_representative
FROM v_master v JOIN function_evidence f USING (source_acc) JOIN membership m USING (source_acc)
JOIN protein p USING (source_acc) JOIN retinal_pocket_summary r USING (source_acc)
JOIN novel_family_flag n USING (source_acc) JOIN mrdb_accession a ON a.mrdb_acc = v.mrdb_acc
"""
V200_EXTRA_SQL = """
SELECT e.source_acc, f.e2_ref, f.e2_identity, f.override_rule, m.status_reason, e.reviewed,
       (SELECT group_concat(residue, '') FROM (SELECT residue FROM residue_feature x
         WHERE x.mrdb_acc = e.mrdb_acc AND ref_system = 'BR' ORDER BY ref_position)) AS pocket_string_br,
       n.novel_family_hit AS novel_family_flag, (r.representative_source_acc = e.source_acc) AS is_mrdb_representative,
       r.representative_source_acc
FROM source_entry e JOIN record r USING (mrdb_acc) JOIN function_call f USING (mrdb_acc)
JOIN membership m USING (mrdb_acc) JOIN novel_family_flag n USING (mrdb_acc)
"""
# Pointers that v1.7.0 stored per entry and v2.0.0 derives from the record.
DERIVED = {"exact_duplicate_of", "e1_representative"}
E1_FIELDS = {"evidence_level", "function_basis", "e2_ref", "e2_identity"}
E1_RECORDS = {"MRDB001659", "MRDB001838"}
# Signed corrections to record values after v2.0.0: {mrdb_acc: {field: (decision_id, new_value)}}.
SIGNED_SQL = """
SELECT mrdb_acc, field, release || ':' || decision_id, new_value FROM audit.curation_decision
WHERE table_name = 'function_call' AND release NOT LIKE '1.%' AND release <> '2.0.0'
"""


def _norm(v):
    return None if v == "" else v


def _same(x, y):
    x, y = _norm(x), _norm(y)
    if isinstance(x, (int, float)) and isinstance(y, (int, float)) and not isinstance(x, bool):
        return abs(float(x) - float(y)) < 1e-9
    return x == y


def load(v170, core, audit):
    old = sqlite3.connect(f"file:{v170}?mode=ro", uri=True)
    new = sqlite3.connect(f"file:{core}?mode=ro", uri=True)
    new.execute("ATTACH DATABASE ? AS audit", (f"file:{audit}?mode=ro",))
    for c in (old, new):
        c.row_factory = sqlite3.Row
    a = {r["source_acc"]: dict(r) for r in old.execute(V170_SQL)}
    b = {r["source_acc"]: dict(r) for r in new.execute(SOURCE_FIELDS)}
    for r in new.execute(V200_EXTRA_SQL):
        b[r["source_acc"]].update(dict(r))
    signed = {}
    for mrdb, field, decision, value in new.execute(SIGNED_SQL):
        signed.setdefault(mrdb, {})[field] = (decision, value)
    for row in b.values():
        row["signed_corrections"] = signed.get(row["mrdb_acc"], {})
    return a, b


def changes(a, b):
    """{source_acc: {field: v2 value}} for every compared field whose value differs."""
    assert a.keys() == b.keys(), "source entry sets differ"
    fields = [c for c in next(iter(a.values())) if c in next(iter(b.values()))]
    out = {}
    for s in sorted(a):
        d = {c: _norm(b[s][c]) for c in fields if not _same(a[s][c], b[s][c])}
        if d:
            out[s] = d
    return out


def explain(a, b, ch):
    """One reason per changed cell, or AssertionError if a change is not explained by ADR 0005."""
    reasons = {}
    for s, fields in ch.items():
        rep = b[s]["representative_source_acc"]
        for f, v in fields.items():
            correction = b[s]["signed_corrections"].get(f)
            if f in DERIVED:
                why = "pointer derived from the record (v1.7.0 stored it per entry)"
            elif correction and _same(correction[1], v):
                why = f"signed correction {correction[0]}"
            elif f in E1_FIELDS and b[s]["mrdb_acc"] in E1_RECORDS and b[s]["evidence_level"] == "E1":
                why = "record-level E1 call (ADR 0005)"
            elif f in E1_FIELDS and b[s]["evidence_level"] == "E1" and a[s]["evidence_level"] == "E2":
                why = "record-level E1 call: the record is E1 (ADR 0005)"
            elif s != rep and _same(a[rep][f], v):
                why = "record value: the representative source entry's v1.7.0 value"
            elif f in E1_FIELDS and s != rep and b[s]["evidence_level"] == "E1":
                why = "record-level E1 call: value of the assayed source entry (ADR 0005)"
            else:
                raise AssertionError(f"unexplained change {s}.{f}: {a[s][f]!r} -> {v!r}")
            reasons[s, f] = why
    return reasons


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--v170", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--audit", required=True)
    ap.add_argument("--out")
    args = ap.parse_args()
    a, b = load(args.v170, args.db, args.audit)
    ch = changes(a, b)
    explain(a, b, ch)
    text = json.dumps(ch, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
