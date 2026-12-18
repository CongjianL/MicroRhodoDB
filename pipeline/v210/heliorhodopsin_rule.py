#!/usr/bin/env python3
"""Proposed v2.1.0 rule: a heliorhodopsin needs its retinal Schiff-base lysine.

Up to v2.0.1 every record whose PF18761 score beats its PF01036 score is a heliorhodopsin (pipeline/v150/wp2_status.py
passes the v1.4 status through), with no score, fragment or lysine gate. 38 heliorhodopsins in v2.0.1 have no lysine
at the retinal site, among them MRDB005189 (3,449 aa), which v1.4 had rejected as a possible family false positive.
Type-I records without the lysine are never members; this rule treats heliorhodopsins the same way:

    a heliorhodopsin with no lysine at the retinal site of any of its domains (record_qc.has_retinal_lysine, or a
    record_domain row with retinal_site_residue 'K') becomes decoy_or_rejected, keeping its status_reason
    (possible_family_false_positive or possible_fragment), as Type-I fragments without the lysine already are.

Checking every domain matters: in MRDB005067, MRDB005070 and MRDB005071 HMMER's best hit ends before match state 230,
and an overlapping second hit carries the lysine.

The rule changes calls, so it is not applied here. This script writes the changes as unsigned curation decisions in
the curation_v201_signed.tsv format, for a curator to review and sign before the v2.1.0 build applies them:

    heliorhodopsin_rule.py --db RELEASE.sqlite --record-domain record_domain.tsv --out proposed.tsv
"""
import argparse
import csv
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

FIELDS = ("decision_id", "mrdb_acc", "table_name", "field", "old_value", "new_value", "rule", "rationale",
          "decided_by", "decided_at", "approval")   # pipeline/v201/build_v201.py
RULE = "heliorhodopsin_requires_retinal_lysine"
NEW_STATUS = "decoy_or_rejected"


def lysine_domains(record_domain_rows):
    """MRDB accessions with a lysine at the retinal site of any domain."""
    return {r["mrdb_acc"] for r in record_domain_rows if r["retinal_site_residue"] == "K"}


def proposals(con, with_domain_lysine):
    rows = con.execute("""
        SELECT m.mrdb_acc, r.length, m.status_reason, q.hmm_cov,
               EXISTS (SELECT 1 FROM tree_node n JOIN source_entry e ON e.source_acc = n.tip_accession
                       WHERE e.mrdb_acc = m.mrdb_acc) AS is_tip
        FROM membership m JOIN record_qc q USING (mrdb_acc) JOIN record r USING (mrdb_acc)
        WHERE m.membership_status = 'heliorhodopsin' AND coalesce(q.has_retinal_lysine, 0) = 0
        ORDER BY m.mrdb_acc""").fetchall()
    out = []
    for acc, length, reason, cov, is_tip in rows:
        if acc in with_domain_lysine:
            continue
        note = f"; a tip of a release tree, rebuild without it or keep it as outgroup by decision" if is_tip else ""
        out.append(dict(decision_id=f"V210-HEL-{len(out) + 1:03d}", mrdb_acc=acc, table_name="membership",
                        field="membership_status", old_value="heliorhodopsin", new_value=NEW_STATUS, rule=RULE,
                        rationale=(f"PF18761-dominant, {length} aa, hmm_cov {cov}, status_reason {reason or 'none'}, "
                                   f"no lysine at the retinal site of any domain{note}"),
                        decided_by="UNSIGNED", decided_at="", approval=""))
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", required=True, type=Path)
    p.add_argument("--record-domain", required=True, type=Path, help="record_domain.tsv from record_domain.py")
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args(argv)
    with a.record_domain.open(newline="") as f:
        lysine = lysine_domains(csv.DictReader(f, delimiter="\t"))
    with closing(sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)) as con:
        rows = proposals(con, lysine)
    with a.out.open("w", newline="") as f:
        w = csv.DictWriter(f, FIELDS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} heliorhodopsins without a retinal lysine -> {NEW_STATUS} (unsigned): {a.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
