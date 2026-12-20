#!/usr/bin/env python3
"""Tips of MR_RT_005, the reference tree of v2.1.0: the MR_RT_003 tip set without the excluded sequences.

The tip set is kept so that the new clades can be compared with MR_CLD3: what changes is the trim (each tip now has its
whole rhodopsin domain, domain_trim_v210.py) and the sequences in curation/v210/tree_exclusions_v210.tsv. Sequences come
from the v2.1.0 core file; the two schizorhodopsin tips are not records, so theirs are the ungapped MR_RT_003 rows, which
are already trimmed to the domain. Stops if a tip is not fit for its role at the current calls: an ingroup tip must be a
Type-I member or candidate and an outgroup tip a heliorhodopsin, both with a retinal lysine, and none may carry a
gene-model flag.

    assemble_tips_v210.py --core microrhododb_v2.1.0.sqlite --out TREE_DIR        writes tips.faa, tips.tsv, tips_annot.tsv
"""
import argparse
import csv
import sqlite3
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OLD = ROOT / "refpkg" / "MR_RT_003"
EXCLUSIONS = ROOT / "curation" / "v210" / "tree_exclusions_v210.tsv"
OUTGROUP, EXTERNAL = "outgroup_heliorhodopsin", "boundary_schizorhodopsin"


def read_tsv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def read_fasta(path):
    seqs, key = {}, None
    for line in open(path):
        if line.startswith(">"):
            key = line[1:].split()[0]
            seqs[key] = ""
        elif key:
            seqs[key] += line.strip()
    return seqs


def unfit(role, status, lysine, flags):
    """Why a record cannot be a tip in this role, or None."""
    wanted = status == "heliorhodopsin" if role == OUTGROUP else status.startswith(("typeI_member", "typeI_candidate"))
    if not wanted:
        return f"status {status}"
    if not lysine:
        return "no retinal lysine"
    bad = sorted(f for f in flags if f.startswith("gene_model"))
    return f"flag {bad[0]}" if bad else None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--core", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args(argv)
    excluded = {r["source_acc"]: r["reason"] for r in read_tsv(EXCLUSIONS)}
    annotation = [r for r in read_tsv(OLD / "tips_annot.tsv") if r["source_acc"] not in excluded]
    dropped = [r["source_acc"] for r in read_tsv(OLD / "tips.tsv") if r["source_acc"] in excluded]
    old_rows = read_fasta(OLD / "alignment" / "MR_RT_003.msa.faa")
    with closing(sqlite3.connect(a.core.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        records = {r[0]: r[1:] for r in con.execute("""
            SELECT s.source_acc, r.sequence, m.membership_status, q.has_retinal_lysine, s.mrdb_acc
            FROM source_entry s JOIN record r USING (mrdb_acc) JOIN membership m USING (mrdb_acc)
            JOIN record_qc q USING (mrdb_acc)""")}
        flags = {}
        for acc, flag in con.execute("SELECT mrdb_acc, flag FROM record_architecture_flag"):
            flags.setdefault(acc, set()).add(flag)
    seqs, problems = {}, []
    for tip in annotation:
        acc, role = tip["source_acc"], tip["tip_role"]
        if role == EXTERNAL:
            seqs[acc] = old_rows[acc].replace("-", "").upper()
            continue
        sequence, status, lysine, record = records[acc]
        why = unfit(role, status, lysine, flags.get(record, ()))
        if why:
            problems.append(f"{acc} ({record}, {role}): {why}")
        seqs[acc] = sequence
    if problems:
        raise SystemExit("tips unfit for their role; exclude them by decision:\n  " + "\n  ".join(problems))
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "tips.faa").write_text("".join(f">{k}\n{s}\n" for k, s in seqs.items()))
    for name, columns in (("tips.tsv", ["source_acc", "tip_role"]), ("tips_annot.tsv", list(annotation[0]))):
        with open(a.out / name, "w", newline="") as f:
            w = csv.DictWriter(f, columns, delimiter="\t", lineterminator="\n", extrasaction="ignore")
            w.writeheader()
            w.writerows(annotation)
    print(f"{len(seqs)} tips; left out of the MR_RT_003 set: {', '.join(dropped) or 'none'}")


if __name__ == "__main__":
    main()
