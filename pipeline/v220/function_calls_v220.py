#!/usr/bin/env python3
"""Function calls that follow from the signed v2.2.0 decisions (E2, E3, clade consensus), by the unchanged rules.

The rules are those of v2.1.0 (pipeline/v210/function_calls_v210.py) on the same clades, MR_CLD5. The decisions add E1
records, so the E2 transfers and the clade consensus are run again. `follow_up` compares the rules before and after the
decisions and returns only what follows from them. Before the decisions, the rules must give the published calls.

A record whose call a signed decision sets keeps it. The rules alone would undo most of these calls:

  - the curated rules MR_CLD5_B01_TSD_TSA_anion_pump and DTG_DTS_proton_pump_branch take their class from the clade or
    branch, so the clade cannot confirm them. The calls are signed at E4; the ladder would raise those of the first to E3;
  - the withdrawn calls would come back from their v1.4 labels.

The build stops if a record with such a call would now get another E2 transfer (a first one, or one from another E1 record
or of another class); the curator then decides.

E2 needs the MMseqs2 hits of every record against the E1 records, frozen in curation/v220/e2_hits_v220.tsv:

  function_calls_v220.py hits <core db with the decisions> e2_hits_v220.tsv [threads]
"""
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline" / "v160"))
sys.path.insert(0, str(ROOT / "pipeline" / "v210"))
import function_calls_v210 as v210  # noqa: E402
from mrdb_v160_lib import conflict, conflict_exact, e2_search  # noqa: E402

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


def follow_up(before, after, entries, old_hits, new_hits, clades, signed):
    """([(mrdb_acc, field, old, new)], consensus). before/after: v210.records() without and with the decisions."""
    old, _ = v210.calls(before, entries, old_hits, *clades)
    new, consensus = v210.calls(after, entries, new_hits, *clades)
    fixed = {a for a, r in before.items() if v210.is_signed(r)} | V210_SIGNED_RECORDS
    off = [a for a, r in before.items() if a not in fixed and any(old[a][f] != r[f] for f in v210.CALL)]
    if off:
        raise ValueError(f"the rules do not give the published calls: {off[:10]}")
    out = []
    for acc, r in after.items():
        call = dict(new[acc])
        if acc in signed or acc in fixed:
            if transfer(call) not in (None, transfer(old[acc])):
                raise ValueError(f"{acc}: an E1 record now transfers to a call set by a signed decision")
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
