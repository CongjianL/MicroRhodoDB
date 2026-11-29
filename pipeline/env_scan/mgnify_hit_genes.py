#!/usr/bin/env python3
"""Gene coordinates of MGnify hit proteins, from the species representatives' GFF files (run on the server).

For every genome with a hit, reads <catalogue>/<version>/reps/<genome>.gff(.gz) and writes one row per hit protein:
genome, protein, contig, gene_num (CDS order on the contig), start, end, strand (1 | -1), partial, contig_n_genes,
edge_dist (genes to the nearer contig end). partial: the Prodigal 'partial=' attribute when the GFF carries one,
otherwise '1' for an end within 3 nt of the contig end (from ##sequence-region), else '0', for start then end, as in
Prodigal's two-character flag ('00' complete).
Usage: mgnify_hit_genes.py <mgnify dir> <catalogue/version list> <hit protein ids> <out.tsv>
"""
import gzip
import os
import sys
from collections import defaultdict


def opener(p):
    return gzip.open(p, "rt") if p.endswith(".gz") else open(p)


def main():
    mdir, cats, ids, out = sys.argv[1:5]
    want = {l.strip() for l in open(ids) if l.strip()}
    by_genome = defaultdict(set)
    for p in want:
        by_genome[p.rsplit("_", 1)[0]].add(p)
    cats = [l.strip() for l in open(cats) if l.strip()]
    rows, missing = [], []
    for g, prots in sorted(by_genome.items()):
        gff = None
        for c in cats:
            for ext in (".gff.gz", ".gff"):
                f = os.path.join(mdir, c, "reps", g + ext)
                if os.path.exists(f):
                    gff = f
                    break
            if gff:
                break
        if not gff:
            missing.append(g)
            continue
        seqlen, cds = {}, defaultdict(list)
        for line in opener(gff):
            if line.startswith("##sequence-region"):
                _, sid, _, e = line.split()[:4]
                seqlen[sid] = int(e)
                continue
            if line.startswith("##FASTA"):
                break
            if line.startswith("#") or not line.strip():
                continue
            f = line.rstrip("\n").split("\t")
            if len(f) < 9 or f[2] != "CDS":
                continue
            attr = dict(kv.split("=", 1) for kv in f[8].split(";") if "=" in kv)
            cds[f[0]].append((int(f[3]), int(f[4]), f[6], attr.get("ID", ""), attr.get("partial")))
        for contig, genes in cds.items():
            genes.sort()
            n = len(genes)
            for i, (s, e, strand, pid, partial) in enumerate(genes):
                if pid not in prots:
                    continue
                if partial is None:
                    L = seqlen.get(contig)
                    partial = ("1" if s <= 3 else "0") + ("1" if L and e >= L - 2 else "0")
                rows.append((g, pid, contig, i + 1, s, e, 1 if strand == "+" else -1, partial, n, min(i, n - 1 - i)))
    with open(out, "w") as o:
        o.write("genome\tprotein\tcontig\tgene_num\tstart\tend\tstrand\tpartial\tcontig_n_genes\tedge_dist\n")
        for r in rows:
            o.write("\t".join(map(str, r)) + "\n")
    found = {r[1] for r in rows}
    print(f"{len(rows)} of {len(want)} proteins located; genomes without GFF: {len(missing)}; "
          f"proteins not found in their GFF: {len(want - found) - sum(len(by_genome[g]) for g in missing)}")


if __name__ == "__main__":
    main()
