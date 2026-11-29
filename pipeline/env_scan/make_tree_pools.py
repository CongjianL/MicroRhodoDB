#!/usr/bin/env python3
"""Assemble the tip sets of the expanded Type-I tree and the heliorhodopsin tree.

Type-I (MR_RT_004x): all 472 MR_RT_003 tips (domain sequences recovered by ungapping MR_RT_003.msa.faa) are kept.
  They are clustered together with the new GTDB sequences called Type-I (typeI_detected_070 = yes) whose PF01036
  domain covers >= 80% of the HMM (MMseqs2 easy-cluster, 60% identity, 80% coverage, -s 7.5: the cl0.6 setting of
  MR_RT_003). Every cluster without an MR_RT_003 tip adds its representative ('env_cl0.6_representative'). The 15
  heliorhodopsin outgroup tips of MR_RT_003 stay the outgroup.
Heliorhodopsin (MR_HT_001): release heliorhodopsins plus GTDB sequences called heliorhodopsin_like with PF18761
  coverage >= 80%, clustered at 60% identity / 80% coverage; every representative is a tip. Outgroup: one Type-I
  sequence per MR_RT_003 level-1 clade (its experimentally characterised anchor where there is one), mirroring the
  heliorhodopsin outgroup of MR_RT_003.
Sequences are domain-trimmed (best PF01036/PF18761 envelope +/- 15 aa, pipeline/v150/domain_trim.py) before
clustering, so tips are comparable with MR_RT_003.

Usage: make_tree_pools.py <repo> <env_scan dir> <out_dir> [threads]
"""
import os
import subprocess
import sys

import pandas as pd


def read_fasta(p):
    d, k = {}, None
    for line in open(p):
        if line.startswith(">"):
            k = line[1:].split()[0]
            d[k] = []
        elif k:
            d[k].append(line.strip())
    return {a: "".join(b) for a, b in d.items()}


def write_fasta(d, ids, p):
    with open(p, "w") as f:
        for i in ids:
            f.write(f">{i}\n{d[i]}\n")


def cluster(seqs, ids, wd, threads):
    os.makedirs(wd, exist_ok=True)
    write_fasta(seqs, ids, f"{wd}/in.faa")
    subprocess.run(["mmseqs", "easy-cluster", f"{wd}/in.faa", f"{wd}/cl", f"{wd}/tmp", "--min-seq-id", "0.6",
                    "-c", "0.8", "-s", "7.5", "--threads", str(threads)], check=True, stdout=subprocess.DEVNULL)
    return pd.read_csv(f"{wd}/cl_cluster.tsv", sep="\t", header=None, names=["rep", "mem"])


def domain_trim(repo, faa, out_prefix):
    h = f"{repo}/refpkg/MR_RT_003/hmm"
    subprocess.run([sys.executable, f"{repo}/pipeline/v150/domain_trim.py", faa, f"{h}/PF01036.25.hmm",
                    f"{h}/PF18761.8.hmm", f"{out_prefix}.dom.faa", f"{out_prefix}.dom_coords.tsv", "15"], check=True)
    return read_fasta(f"{out_prefix}.dom.faa")


def main():
    repo, env, out = sys.argv[1:4]
    threads = int(sys.argv[4]) if len(sys.argv) > 4 else 10
    os.makedirs(out, exist_ok=True)
    R = f"{repo}/refpkg/MR_RT_003"
    ref = {k: v.replace("-", "").replace(".", "").upper() for k, v in read_fasta(f"{R}/alignment/MR_RT_003.msa.faa").items()}
    tips = pd.read_csv(f"{R}/tips_annot.tsv", sep="\t", dtype=str)
    assert set(tips.source_acc) == set(ref), "tips_annot and MSA disagree"

    sc = pd.read_csv(f"{env}/gtdb_only/scored.tsv", sep="\t", dtype=str)
    sc["hmm_cov"] = pd.to_numeric(sc.hmm_cov)
    raw = read_fasta(f"{env}/gtdb_only/scorer_input.faa")

    # ---- Type-I expanded tree
    t1 = sc[(sc.typeI_detected_070 == "yes") & (sc.hmm_cov >= 0.8)]["query"].tolist()
    write_fasta(raw, t1, f"{out}/typeI_new.faa")
    t1dom = domain_trim(repo, f"{out}/typeI_new.faa", f"{out}/typeI_new")
    pool = {**{k: v for k, v in ref.items()}, **t1dom}
    ids = list(ref) + t1
    cl = cluster(pool, ids, f"{out}/_cl_typeI", threads)
    refset = set(ref)
    has_ref = cl.groupby("rep").mem.apply(lambda m: bool(set(m) & refset))
    new_reps = sorted(r for r, h in has_ref.items() if not h)
    assert not set(new_reps) & refset
    rows = [(t, r) for t, r in zip(tips.source_acc, tips.tip_role)] + [(r, "env_cl0.6_representative") for r in new_reps]
    tt = pd.DataFrame(rows, columns=["tip", "tip_role"])
    csize = cl.groupby("rep").size()
    tt["cluster_size"] = tt.tip.map(csize).fillna(0).astype(int)
    tt.to_csv(f"{out}/typeI_tips.tsv", sep="\t", index=False)
    write_fasta(pool, tt.tip, f"{out}/typeI_tips.faa")
    cl.to_csv(f"{out}/typeI_clusters.tsv", sep="\t", index=False)
    print(f"Type-I: {len(t1)} new sequences (cov >= 0.8) -> {cl.rep.nunique()} clusters; "
          f"{len(new_reps)} without an MR_RT_003 tip; tree tips {len(tt)}")

    # ---- heliorhodopsin tree
    con_fa = read_fasta(f"{repo}/releases/v1.6.2/tables/sequences_v162.fasta")
    rel_helio = [l[1:].split()[0] for l in open(f"{repo}/releases/v1.6.2/tables/sequences_v162.fasta")
                 if l.startswith(">") and "status=heliorhodopsin" in l]
    h_new = sc[(sc.provisional_status == "heliorhodopsin_like") & (sc.hmm_cov >= 0.8)]["query"].tolist()
    hraw = {**{k: con_fa[k] for k in rel_helio}, **{k: raw[k] for k in h_new}}
    write_fasta(hraw, list(hraw), f"{out}/helio_all.faa")
    hdom = domain_trim(repo, f"{out}/helio_all.faa", f"{out}/helio_all")
    hc = pd.read_csv(f"{out}/helio_all.dom_coords.tsv", sep="\t")
    keep = hc[hc.hmm == "Heliorhodopsin"].acc.tolist()      # best domain must be PF18761
    hcl = cluster(hdom, keep, f"{out}/_cl_helio", threads)
    hreps = sorted(hcl.rep.unique())
    # Type-I outgroup: one tip per MR_RT_003 level-1 clade, preferring a characterised anchor
    ct = pd.read_csv(f"{R}/clades/MR_CLD3_tips.tsv", sep="\t", dtype=str).merge(tips, on="source_acc")
    ct = ct[ct.clade_id.str.startswith("MR_CLD3_") & ct.clade_id.ne("backbone_unassigned")]
    ct["rank"] = (ct.tip_role != "anchor_characterized").astype(int)
    og = ct.sort_values(["clade_id", "rank", "source_acc"]).groupby("clade_id").head(1)
    ht = pd.DataFrame([(r, "helio_cl0.6_representative") for r in hreps] +
                      [(a, f"outgroup_typeI:{c}") for a, c in zip(og.source_acc, og.clade_id)],
                      columns=["tip", "tip_role"])
    ht["cluster_size"] = ht.tip.map(hcl.groupby("rep").size()).fillna(0).astype(int)
    ht["origin"] = ht.tip.map(lambda t: "release" if t in con_fa or t in ref else "gtdb")
    ht.to_csv(f"{out}/helio_tips.tsv", sep="\t", index=False)
    write_fasta({**hdom, **ref}, ht.tip, f"{out}/helio_tips.faa")
    hcl.to_csv(f"{out}/helio_clusters.tsv", sep="\t", index=False)
    print(f"Helio: {len(rel_helio)} release + {len(h_new)} GTDB (cov >= 0.8); {len(keep)} PF18761-best -> "
          f"{len(hreps)} cl0.6 representatives + {len(og)} Type-I outgroup tips")


if __name__ == "__main__":
    main()
