#!/usr/bin/env python3
"""Write the v2.1.0 sequences FASTA: one entry per record (unique sequence), ordered by MRDB accession.

    python tools/export_sequences_fasta.py --core releases/v2.1.0/db/microrhododb_v2.1.0.sqlite \
        --out releases/v2.1.0/microrhododb_v2.1.0_sequences.fasta

Header (the v1.7.0 sequences_v170.fasta fields, keyed by the record instead of the source entry):

    >MRDB000001 rep=P02945 sources=P02945,B0R5N9 status=typeI_member_core evidence=E1 func=proton_pump clade=MR_CLD3_B01 engineered=0

rep is record.representative_source_acc; sources lists every source entry of the record, the representative first and
the others sorted. status, evidence and func come from membership and function_call. clade follows the v1.7.0 rule
(tools/export_tables_v160.py): the clade on the release's canonical tree (MR_RT_003; from v2.1.0 MR_RT_005) for a confident call, TENTATIVE:<placement clade> for a
distant assignment, none otherwise. engineered is record.is_engineered. Sequences are wrapped at 60 residues with LF
line endings; the output is byte-identical between runs. Reads only core tables (no compatibility views), standard
library only.
"""
import argparse
import os
import sqlite3
import sys
from pathlib import Path

WIDTH = 60

RECORDS = """
SELECT r.mrdb_acc, r.representative_source_acc, r.sequence, r.is_engineered,
       m.membership_status, f.evidence_level, f.func_class,
       CASE WHEN a.basis <> 'outgroup_tip' THEN coalesce(a.clade_id, a.clade_label) END AS clade_id,
       CASE WHEN coalesce(a.clade_id, a.clade_label, '') = '' AND a.clade_call = 'assigned'
                 AND a.clade_call_qc = 'distant_assigned' THEN a.placement_clade_id END AS tentative_clade_id
FROM record r
JOIN membership m USING (mrdb_acc)
JOIN function_call f USING (mrdb_acc)
LEFT JOIN clade_assignment a ON a.mrdb_acc = r.mrdb_acc AND a.is_current = 1
ORDER BY r.mrdb_acc
"""


def clade_token(clade_id, tentative_clade_id):
    if clade_id:
        return clade_id
    if tentative_clade_id:
        return f"TENTATIVE:{tentative_clade_id}"
    return "none"


def build(core):
    con = sqlite3.connect(f"file:{Path(core).resolve()}?mode=ro", uri=True)
    try:
        sources = {}
        for mrdb_acc, source_acc in con.execute("SELECT mrdb_acc, source_acc FROM source_entry ORDER BY mrdb_acc, source_acc"):
            sources.setdefault(mrdb_acc, []).append(source_acc)
        out, seen = [], set()
        for (acc, rep, seq, engineered, status, evidence, func, clade, tentative) in con.execute(RECORDS):
            if acc in seen:
                raise SystemExit(f"{acc}: more than one current clade assignment")
            seen.add(acc)
            accs = sources.get(acc, [])
            if rep not in accs:
                raise SystemExit(f"{acc}: representative {rep} is not one of its source entries")
            ordered = [rep] + [a for a in accs if a != rep]
            out.append(f">{acc} rep={rep} sources={','.join(ordered)} status={status} evidence={evidence} "
                       f"func={func} clade={clade_token(clade, tentative)} engineered={engineered}\n")
            out.extend(seq[i:i + WIDTH] + "\n" for i in range(0, len(seq), WIDTH))
        n_records = con.execute("SELECT COUNT(*) FROM record").fetchone()[0]
    finally:
        con.close()
    if len(seen) != n_records:
        raise SystemExit(f"wrote {len(seen)} entries for {n_records} records (missing membership or function call)")
    return "".join(out), len(seen)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--core", required=True, help="v2.1.0 core SQLite file")
    ap.add_argument("--out", required=True, help="FASTA file to write")
    a = ap.parse_args(argv)
    text, n = build(a.core)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    with open(tmp, "w", encoding="ascii", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, out)
    print(f"wrote {n} records to {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
