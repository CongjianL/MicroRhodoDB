#!/usr/bin/env python3
"""Function calls that follow from the MR_CLD5 clades (E2, E3, clade consensus), by the unchanged v1.6.0 rules.

The rules are those of pipeline/v160 (mrdb_v160_lib.py, r2_clade_function.py), run per record instead of per UniProtKB
entry. They run on the old clades and on the new ones, and a record changes where the two results differ. On the old
clades they must give the published call.

One published error is corrected on the way. The rule is that a record takes its subclade's function if the subclade has
one, else its clade's. r2_clade_function.py tests a missing function with `is None`, but pandas 3 stores it as NaN, so from
v1.6.0 to v2.0.1 a record in a subclade without a function got none (97 records). `clade_function` below is free of pandas:
it repeats the published behaviour on the old clades (`fall_back=False`) and follows the rule on the new ones. Approved by the
curator on 2026-12-20.

Calls set by a signed decision stay as signed:

  - per-record rulings (SIGNED, SIGNED_RECORD): the ASR/XeR and OpsA-like audit rules, carO, the E2 motif mismatch, the
    two schizorhodopsins and MRDB001805;
  - a curated rule (DTK_EsR_group, DTK_Bacteroidota_SRI_like) whose class the new clade confirms but whose motif reads
    otherwise. The conflict rule exempts curated rules (v1.6.0), so the call stays E4 and is not withdrawn. Where E2 evidence
    replaces a curated call, its override_rule goes too;
  - MRDB001935, a member by the v2.1.0 decisions, which left its function unresolved.

E2 needs the MMseqs2 hits of every record against the E1 records. They do not depend on the clades and are frozen in
curation/v210/e2_hits_v210.tsv:

  function_calls_v210.py hits <v2 core db> e2_hits_v210.tsv [threads]
"""
import csv
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline" / "v160"))
from mrdb_v160_lib import conflict, conflict_exact, e2_assign, e2_search, ladder_row, motif_testable  # noqa: E402
from r2_clade_function import recompute  # noqa: E402

HITS = ROOT / "curation" / "v210" / "e2_hits_v210.tsv"
HIT_FIELDS = ("q", "t", "fident", "qcov", "tcov", "bits")
SIGNED = ("audit_rule_", "carO_v160_signed", "e2_motif_mismatch_v162", "schizorhodopsin_family_conflict")
SIGNED_RECORD = "MRDB001805"      # decision V161-080 set its class to sensory_like
UNRESOLVED_MEMBER = "MRDB001935"
FIELDS = ("func_class", "evidence_level", "basis", "e2_ref", "e2_identity", "clade_function", "call_conflict",
          "call_conflict_exact", "call_conflict_detail", "override_rule")
CALL = ("evidence_level", "func_class", "basis", "e2_ref", "clade_function")


def records(con):
    """{mrdb_acc: row} with what the rules read; func_class_v14 is the v1.4 call kept for the compatibility views."""
    cursor = con.execute("""
        SELECT f.*, r.sequence, r.is_engineered, r.representative_source_acc, s.is_member, c.func_class_v14
        FROM function_call f JOIN record r USING (mrdb_acc) JOIN membership m USING (mrdb_acc)
        JOIN status_definition s ON s.status = m.membership_status
        LEFT JOIN compat_entry_v1 c ON c.source_acc = r.representative_source_acc
        ORDER BY f.mrdb_acc""")
    names = [c[0] for c in cursor.description]
    return {row[names.index("mrdb_acc")]: dict(zip(names, row)) for row in cursor}


def references(rows):
    """{mrdb_acc: experimental class} of the E1 records that vote and transfer (not engineered)."""
    return {a: r["exp_class"] for a, r in rows.items() if r["evidence_level"] == "E1" and not r["is_engineered"]}


def read_hits(path=HITS):
    hits = pd.read_csv(path, sep="\t")
    if tuple(hits.columns) != HIT_FIELDS:
        raise ValueError(f"{path}: columns {list(hits.columns)} != {list(HIT_FIELDS)}")
    return hits


def is_signed(row):
    return (row["override_rule"] or "").startswith(SIGNED)


def clade_function(consensus, clade, subclade, fall_back=True):
    """Function of the subclade if it has one, else of the clade; without fall_back, a subclade's lack of one is final."""
    if subclade and (consensus[subclade] or not fall_back):
        return consensus[subclade]
    return consensus[clade] if clade else None


def calls(rows, entries, hits, clade, subclade, fall_back=True):
    """The rules on one set of clades ({mrdb_acc: clade or None}): ({mrdb_acc: call fields}, consensus table)."""
    refs = references(rows)
    groups = pd.DataFrame({"source_acc": list(rows), "clade_id": [clade.get(a) or "" for a in rows],
                           "subclade_id": [subclade.get(a) or "" for a in rows]})
    consensus, _ = recompute(groups, refs)
    group_function = {g: f if isinstance(f, str) else None for g, f in zip(consensus.group_id, consensus.clade_function)}
    function = {a: clade_function(group_function, clade.get(a), subclade.get(a), fall_back) for a in rows}
    # The published reference stays the reported one where it is among the tied best hits (e2_assign).
    published = {a: entries[r["e2_ref"]] for a, r in rows.items() if r["e2_ref"]}
    e2 = {r.source_acc: r for r in e2_assign(hits, refs, clade, published).itertuples()}
    out = {}
    for acc, r in rows.items():
        hit, motif = e2.get(acc), r["motif_class"]
        curated = r["override_rule"] if r["override_rule"] and not is_signed(r) else None
        legacy = r["func_class"] if curated else r["func_class_v14"]
        ref = None
        if hit is not None:
            ref = r["e2_ref"] if published.get(acc) == hit.e2_ref else rows[hit.e2_ref]["representative_source_acc"]
        level, cls, basis = ladder_row(
            r["exp_class"] if r["evidence_level"] == "E1" else None, hit.e2_classes if hit is not None else None, ref,
            hit.e2_identity if hit is not None else None, r["is_member"] == 1, legacy, clade.get(acc), function[acc],
            curated, r["helixc_motif"])
        if level in ("E3", "E4") and conflict(cls, motif):
            if curated:
                level, basis = "E4", f"curated_rule:{curated}:{r['helixc_motif']}"
            else:
                level, cls, basis = "E5", "unassigned", f"conflict: v14={cls}; motif={motif}"
        if basis.startswith("motif_only:"):
            kind = "legacy_v14_concordant_motif:" if motif_testable(motif) else "legacy_v14_motif_untestable:"
            basis = kind + basis[len("motif_only:"):]
        out[acc] = {"evidence_level": level, "func_class": cls, "basis": basis, "e2_ref": ref if level == "E2" else None,
                    "e2_identity": hit.e2_identity if level == "E2" else None, "clade_function": function[acc],
                    "override_rule": None if curated and not basis.startswith("curated_rule:") else r["override_rule"]}
    return out, consensus


def changes(rows, entries, hits, old_clades, new_clades):
    """([(mrdb_acc, field, old, new)], consensus on the new clades). old/new_clades: (clade, subclade) dicts."""
    old, _ = calls(rows, entries, hits, *old_clades, fall_back=False)   # as published
    new, consensus = calls(rows, entries, hits, *new_clades)
    off = [a for a, r in rows.items() if any(old[a][f] != r[f] for f in CALL) and not is_signed(r)
           and a not in (UNRESOLVED_MEMBER, SIGNED_RECORD)]
    if off:
        raise ValueError(f"the rules do not give the published calls on the old clades: {off[:10]}")
    out = []
    for acc, r in rows.items():
        kept = any(old[acc][f] != r[f] for f in CALL)
        if kept and acc != UNRESOLVED_MEMBER and any(old[acc][f] != new[acc][f] for f in CALL if f != "clade_function"):
            raise ValueError(f"{acc}: the new clades would change a call set by a signed decision")
        call = {"clade_function": new[acc]["clade_function"]} if kept else dict(new[acc])
        if any(call.get(f, r[f]) != r[f] for f in ("func_class", "evidence_level")):
            cls, motif = call["func_class"], r["motif_class"]
            call["call_conflict"], call["call_conflict_exact"] = conflict(cls, motif), conflict_exact(cls, motif)
            call["call_conflict_detail"] = (f"v14={cls}; motif={motif}; action=flag_only_{call['evidence_level']}"
                                            if call["call_conflict"] else None)
        out += [(acc, f, r[f], call[f]) for f in FIELDS if f in call and call[f] != r[f]]
    return out, consensus


def main():
    if len(sys.argv) not in (4, 5) or sys.argv[1] != "hits":
        sys.exit(__doc__)
    con = sqlite3.connect(f"file:{sys.argv[2]}?mode=ro", uri=True)
    rows = records(con)
    with TemporaryDirectory() as work:
        hits = e2_search({a: r["sequence"] for a, r in rows.items()}, list(rows), references(rows), work,
                         threads=int(sys.argv[4]) if len(sys.argv) == 5 else 8)
    hits.sort_values(["q", "t"]).to_csv(sys.argv[3], sep="\t", index=False)
    print(f"{len(hits)} hits of {hits.q.nunique()} records on {hits.t.nunique()} E1 records")


if __name__ == "__main__":
    main()
