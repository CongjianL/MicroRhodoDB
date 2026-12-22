#!/usr/bin/env python3
"""Function calls that follow from the signed v2.2.0 decisions (E2, E3, clade consensus), by the unchanged rules.

The rules are those of v2.1.0 (pipeline/v210/function_calls_v210.py) on the same clades, MR_CLD5. The decisions add E1
records, so the E2 transfers and the clade consensus are run again. `follow_up` compares the rules before and after the
decisions and returns only what follows from them. Before the decisions, the rules must give the published calls.

A record whose call a signed decision sets keeps it. The rules alone would undo most of these calls:

  - the curated rules MR_CLD5_B01_TSD_TSA_anion_pump and DTG_DTS_proton_pump_branch take their class from the clade or
    branch, so the clade cannot confirm them. The calls are signed at E4; the ladder would raise those of the first to E3;
  - the withdrawn calls would come back from their v1.4 labels.

The build stops if the E1 records that can transfer to such a call change (a new one, one of another class, or one that is
gone); the curator then decides. A signed E1 call, a signed E2 call that the rules confirm, and a signed E2 call that all
those E1 records agree with pass.

E2 needs the MMseqs2 hits of every record against the E1 records, frozen in curation/v220/e2_hits_v220.tsv:

  function_calls_v220.py hits <core db with the decisions> e2_hits_v220.tsv [threads]
"""
import re
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline" / "v160"))
sys.path.insert(0, str(ROOT / "pipeline" / "v210"))
import function_calls_v210 as v210  # noqa: E402
from mrdb_v160_lib import conflict, conflict_exact, e2_search  # noqa: E402
import mrdb_v160_lib  # noqa: E402

# v2.2.0 adds one experimental class: a light-gated channel whose ion the paper could not resolve (V220-C3). It calls
# light_gated_channel like the other channel classes; the v1.6.0 library keeps its own table for older releases.
mrdb_v160_lib.EXP2V14.setdefault("ion_channel", "light_gated_channel")
mrdb_v160_lib.EXP2ASSERTION.setdefault("ion_channel", "light-gated ion channel (ion not resolved)")

HITS = ROOT / "curation" / "v220" / "e2_hits_v220.tsv"
GROUP_RULE = "MR_CLD5_B01_TSD_TSA_anion_pump"
V210_SIGNED_RECORDS = {v210.SIGNED_RECORD, v210.UNRESOLVED_MEMBER}


def signed_records(decisions):
    """Records whose call the decisions set."""
    return {d["mrdb_acc"] for d in decisions
            if d["table_name"] == "function_call" and d["field"] in ("func_class", "evidence_level")}


def transfer(call):
    """What an E2 call takes from which E1 record; None without a transfer."""
    return (call["func_class"], call["e2_ref"]) if call["evidence_level"] == "E2" else None


def donors(rows, hits, clade):
    """{mrdb_acc: {(E1 record, class)}}: what E2 can take from. The hits are those that pass the E2 thresholds; e2_assign
    drops a record whose E1 records contradict each other, so a contradiction shows only here."""
    refs, out = v210.references(rows), {}
    for hit in hits.itertuples():
        if hit.q != hit.t and hit.t in refs and clade.get(hit.q) and clade.get(hit.q) == clade.get(hit.t):
            out.setdefault(hit.q, set()).add((hit.t, refs[hit.t]))
    return out


MISMATCH_RULE = "e2_motif_mismatch_v162"
MISMATCH_BASIS = re.compile(r"e2_motif_mismatch:([^:]+):([^:]+)vs([^:]+)")


def declines(row, before, after, entries):
    """A signed E2 motif-mismatch ruling (e2_motif_mismatch_v162, as V220-C4 gives MRDB001089) keeps an unresolved E5 call
    and names the E1 record whose transfer it declines in its basis (e2_motif_mismatch:<source_acc>:<motif>vs<motif>). It
    stands while that record is the only one that can transfer to the call, with the class it had when the ruling was
    signed: a new or another E1 record, or a class change of the named one, needs a new decision. before/after: the E1
    records that could transfer before and after the decisions (a ruling signed with them has none before)."""
    m = MISMATCH_BASIS.fullmatch(row["basis"] or "")
    return (bool(m) and row["override_rule"] == MISMATCH_RULE and (row["func_class"], row["evidence_level"]) == ("unresolved", "E5")
            and bool(after) and {t for t, _ in after} == {entries.get(m.group(1))} and (not before or before == after))


def agrees(row, donors):
    """A signed E2 call that every E1 record able to transfer to it agrees with (V220-C3 signs E2 calls the ladder cannot
    give, for records outside the core membership)."""
    return row["evidence_level"] == "E2" and bool(donors) and all(
        mrdb_v160_lib.EXP2V14[c] == row["func_class"] for _, c in donors)


def follow_up(before, after, entries, old_hits, new_hits, clades, signed):
    """([(mrdb_acc, field, old, new)], consensus). before/after: v210.records() without and with the decisions."""
    old, _ = v210.calls(before, entries, old_hits, *clades)
    new, consensus = v210.calls(after, entries, new_hits, *clades)
    fixed = {a for a, r in before.items() if v210.is_signed(r)} | V210_SIGNED_RECORDS
    off = [a for a, r in before.items() if a not in fixed and any(old[a][f] != r[f] for f in v210.CALL)]
    # a decision that gives a call a signed ruling (such as e2_motif_mismatch_v162) fixes it as well
    fixed |= {a for a, r in after.items() if v210.is_signed(r)}
    if off:
        raise ValueError(f"the rules do not give the published calls: {off[:10]}")
    donors_before, donors_after = donors(before, old_hits, clades[0]), donors(after, new_hits, clades[0])
    out = []
    for acc, r in after.items():
        call = dict(new[acc])
        if acc in signed or acc in fixed:
            confirmed = (r["evidence_level"] == "E1" or transfer(r) and transfer(r) == transfer(call)
                         or agrees(r, donors_after.get(acc))
                         or declines(r, donors_before.get(acc), donors_after.get(acc), entries))
            if donors_after.get(acc) != donors_before.get(acc) and not confirmed:
                raise ValueError(f"{acc}: the E1 records that can transfer to this signed call changed")
            call = {"clade_function": call["clade_function"]}
        elif any(call[f] != r[f] for f in ("func_class", "evidence_level")):
            cls, motif = call["func_class"], r["motif_class"]
            call["call_conflict"], call["call_conflict_exact"] = conflict(cls, motif), conflict_exact(cls, motif)
            call["call_conflict_detail"] = (f"v14={cls}; motif={motif}; action=flag_only_{call['evidence_level']}"
                                            if call["call_conflict"] else None)
        out += [(acc, f, r[f], call[f]) for f in v210.FIELDS if f in call and call[f] != r[f]]
    return out, consensus


def main():
    if len(sys.argv) not in (4, 5) or sys.argv[1] != "hits":
        sys.exit(__doc__)
    con = sqlite3.connect(f"file:{sys.argv[2]}?mode=ro", uri=True)
    rows = v210.records(con)
    with TemporaryDirectory() as work:
        hits = e2_search({a: r["sequence"] for a, r in rows.items()}, list(rows), v210.references(rows), work,
                         threads=int(sys.argv[4]) if len(sys.argv) == 5 else 8)
    hits.sort_values(["q", "t"]).to_csv(sys.argv[3], sep="\t", index=False)
    print(f"{len(hits)} hits of {hits.q.nunique()} records on {hits.t.nunique()} E1 records")


if __name__ == "__main__":
    main()
