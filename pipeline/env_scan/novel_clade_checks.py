#!/usr/bin/env python3
"""Artefact checks for proteins of the env-only clades of the expanded Type-I tree.

Per protein (all cluster members, not only tree tips):
  complete_gene      Prodigal partial flag '00' (GTDB gene table)
  contig_context     contig carries >= 5 genes and the gene is >= 1 gene from a contig edge
  retinal_lysine     frozen scorer: lysine at the BR K216 match state
  domain_complete    PF01036 HMM coverage >= 0.8
  genome_hq          CheckM2 completeness >= 90, contamination <= 5
  isolate            genome type 'Isolate' (not MAG/SAG)
passes_all = complete_gene & contig_context & retinal_lysine & domain_complete & genome_hq.
Per clade: counts, branch support (SH-aLRT/UFBoot) of the clade node in each available ML run (Jaccard-matched),
and the fraction of proteins passing.
Usage: novel_clade_checks.py <env_scan dir> <out_prefix> [tip_clades.tsv] [novel_proteins.tsv]
"""
import glob
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "v150"))
from define_clades import load  # noqa: E402


def main():
    env, out = sys.argv[1:3]
    T = f"{env}/trees"
    tipclades = sys.argv[3] if len(sys.argv) > 3 else f"{T}/typeI/MR_RT_004x_tip_clades.tsv"
    prot = pd.read_csv(sys.argv[4] if len(sys.argv) > 4 else f"{T}/novel_proteins.tsv", sep="\t", dtype=str)
    genes = pd.read_csv(f"{T}/novel_genes.tsv", sep="\t", dtype={"partial": str})
    sc = pd.read_csv(f"{env}/gtdb_only/scored.tsv", sep="\t", dtype=str).rename(columns={"query": "seq_id"})
    hab = pd.read_csv(f"{env}/gtdb_meta/habitat-table.tsv", sep="\t", dtype=str,
                      usecols=["genome", "genome_type", "checkm2_completeness", "checkm2_contamination", "gtdb_taxonomy"])
    p = prot.merge(genes[["protein", "partial", "contig_n_genes", "edge_dist", "start", "end"]], on="protein", how="left") \
            .merge(sc[["seq_id", "length", "membership_score", "provisional_status", "has_retinal_lysine", "hmm_cov",
                       "helixC_motif", "nn_func_class", "nn_identity"]], on="seq_id", how="left") \
            .merge(hab, on="genome", how="left")
    for c in ("contig_n_genes", "edge_dist", "hmm_cov", "checkm2_completeness", "checkm2_contamination", "membership_score"):
        p[c] = pd.to_numeric(p[c], errors="coerce")
    p["complete_gene"] = p.partial.eq("00")
    p["contig_context"] = (p.contig_n_genes >= 5) & (p.edge_dist >= 1)
    p["retinal_lysine"] = p.has_retinal_lysine.astype(str).str.lower().isin(["1", "true", "yes"])
    p["domain_complete"] = p.hmm_cov >= 0.8
    p["genome_hq"] = (p.checkm2_completeness >= 90) & (p.checkm2_contamination <= 5)
    p["isolate"] = p.genome_type.eq("Isolate")
    checks = ["complete_gene", "contig_context", "retinal_lysine", "domain_complete", "genome_hq"]
    p["passes_all"] = p[checks].all(axis=1)
    p.to_csv(f"{out}_proteins.tsv", sep="\t", index=False)

    # clade support in each ML run: node whose ingroup tip set best matches the clade's tips
    tc = pd.read_csv(tipclades, sep="\t", dtype=str)
    if "clade_id" in tc.columns:                       # refpkg MR_CLD4_tips.tsv layout
        tc = tc.rename(columns={"source_acc": "tip", "clade_id": "clade"})
    runs = {"run1": f"{T}/typeI/MR_RT_004x.treefile"}
    runs.update({os.path.basename(f).split(".")[0]: f for f in sorted(glob.glob(f"{T}/typeI/run[0-9].treefile"))})
    sup = []
    for name, f in runs.items():
        t = load(f, None)
        nodes = [(n, {l.name for l in n.get_leaves()}) for n in t.traverse() if not n.is_leaf()]
        allt = {l.name for l in t.get_leaves()}
        for cid in p.clade.unique():
            s = set(tc[tc.clade == cid].tip)
            best = (0, None)
            for n, leaves in nodes:
                for side in (leaves, allt - leaves):   # either side of the split (unrooted)
                    j = len(s & side) / len(s | side)
                    if j > best[0]:
                        best = (j, n.name)
            sup.append(dict(clade=cid, run=name, best_jaccard=round(best[0], 3), support=best[1]))
    S = pd.DataFrame(sup).pivot(index="clade", columns="run", values=["best_jaccard", "support"])
    S.columns = [f"{a}_{b}" for a, b in S.columns]

    g = p.groupby("clade")
    summ = pd.DataFrame({
        "proteins": g.size(), "species": g.genome.nunique(), "isolates": g.isolate.sum(),
        **{f"frac_{c}": g[c].mean().round(3) for c in checks},
        "frac_passes_all": g.passes_all.mean().round(3), "passing_proteins": g.passes_all.sum(),
        "median_score": g.membership_score.median().round(3),
        "top_motif": g.helixC_motif.agg(lambda x: x.value_counts().index[0]),
        "top_class": g.gtdb_taxonomy.agg(lambda x: x.str.split(";").str[2].value_counts().index[0]),
    }).join(S)
    summ.to_csv(f"{out}_summary.tsv", sep="\t")
    pd.set_option("display.width", 250)
    print(summ.T.to_string())


if __name__ == "__main__":
    main()
