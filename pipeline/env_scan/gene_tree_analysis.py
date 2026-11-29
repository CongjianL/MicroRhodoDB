#!/usr/bin/env python3
"""Clades and gene-tree / species-taxonomy incongruence on a rooted rhodopsin gene tree.

1. Root on the outgroup tips and define level-1 clades with the MR_CLD3 rule (pipeline/v150/define_clades.py:
   UFBoot >= 95, SH-aLRT >= 80, 5-100 ingroup tips, top-down).
2. Label each clade by the MR_CLD3 clade of its MR_RT_003 reference tips (majority; 'env_only' when it holds
   none) and test whether every MR_CLD3 clade's reference tips are still monophyletic among reference tips.
3. Taxonomic incongruence: tips carry the GTDB phylum (NCBI phylum for eukaryotes and for UniProt records
   without a GTDB match) and domain. Fitch parsimony counts the minimum number of label changes on the ingroup;
   with strictly vertical inheritance and monophyletic phyla it would be (number of labels - 1). Excess changes are
   a lower bound on inter-phylum (or inter-domain) movements: horizontal transfer, or duplication with
   differential loss. The null permutes labels among tips (n_perm); ratio = observed / null mean.
   Representatives stand for clusters at 60% identity, so within-cluster transfers are not counted.

Usage: gene_tree_analysis.py <treefile> <tips.tsv> <tip_taxonomy.tsv> <outgroup role prefix> <out_prefix> [n_perm]
tip_taxonomy.tsv columns: tip, domain, phylum, helixC (optional extra columns are carried through)
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "v150"))
from define_clades import PRIMARY, clades, load, root  # noqa: E402

REF_TIPS = os.path.join(os.path.dirname(__file__), "..", "..", "refpkg", "MR_RT_003", "clades", "MR_CLD3_tips.tsv")


def fitch_multistate(t, labels):
    """Minimum number of changes of a categorical tip label on tree t (ete3), multifurcations allowed."""
    cost = 0
    sets = {}
    for n in t.traverse("postorder"):
        if n.is_leaf():
            sets[n] = {labels[n.name]}
            continue
        cnt = {}
        for c in n.children:
            for s in sets[c]:
                cnt[s] = cnt.get(s, 0) + 1
        m = max(cnt.values())
        sets[n] = {s for s, v in cnt.items() if v == m}
        cost += len(n.children) - m
    return cost


def incongruence(t, lab, rng, n_perm):
    obs = fitch_multistate(t, lab)
    names = list(lab)
    vals = np.array([lab[k] for k in names])
    null = []
    for _ in range(n_perm):
        p = dict(zip(names, rng.permutation(vals)))
        null.append(fitch_multistate(t, p))
    k = len(set(vals))
    return dict(n_tips=len(names), n_labels=k, obs_changes=obs, min_possible=k - 1, excess=obs - (k - 1),
                null_mean=round(float(np.mean(null)), 1), ratio=round(obs / np.mean(null), 4) if np.mean(null) else None)


def main():
    treef, tipsf, taxf, og_prefix, out = sys.argv[1:6]
    n_perm = int(sys.argv[6]) if len(sys.argv) > 6 else 200
    rng = np.random.default_rng(20261127)
    tips = pd.read_csv(tipsf, sep="\t", dtype=str)
    tax = pd.read_csv(taxf, sep="\t", dtype=str).set_index("tip")
    og = set(tips.loc[tips.tip_role.str.startswith(og_prefix), "tip"])
    t = load(treef, None)
    # Root on the largest clade made only of outgroup tips (in any rooting); outgroup tips outside it are pruned
    # and reported, since they would otherwise sit inside the ingroup (e.g. a long-branch-attraction artefact).
    best = set()
    for anchor in (next(l for l in t.get_leaves() if l.name not in og), next(l for l in t.get_leaves() if l.name in og)):
        t.set_outgroup(anchor)
        for n in t.traverse():
            s = {l.name for l in n.get_leaves()}
            if s <= og and len(s) > len(best):
                best = s
    stray = sorted(og - best)
    if stray:
        print(f"outgroup not monophyletic: {len(best)}/{len(og)} outgroup tips form a clade; pruning {stray}")
        t.prune([l for l in t.get_leaves() if l.name not in stray], preserve_branch_length=True)
        og = best
    with open(f"{out}_outgroup_check.txt", "w") as f:
        f.write(f"outgroup tips {len(og) + len(stray)}; monophyletic clade {len(best)}; pruned {','.join(stray) or 'none'}\n")
    t = root(t, "outgroup", og)
    ing = t.get_common_ancestor([l for l in t.get_leaves() if l.name not in og])
    assert not {l.name for l in ing.get_leaves()} & og, "outgroup not monophyletic: ingroup MRCA contains outgroup"

    cl = clades(t, og, **{k: PRIMARY[k] for k in ("min_size", "max_size", "ufb", "alrt")})
    ref = pd.read_csv(REF_TIPS, sep="\t", dtype=str).set_index("source_acc").clade_id
    rows, tip_clade = [], {}
    for i, c in enumerate(cl, 1):
        names = c[0]          # clades() returns (ingroup tips, ufb, alrt)
        cid = f"X{i:03d}"
        for n in names:
            tip_clade[n] = cid
        r = ref.reindex([n for n in names if n in ref.index]).dropna()
        r = r[r != "backbone_unassigned"]
        maj = r.value_counts()
        tx = tax.reindex(names)
        rows.append(dict(clade=cid, n_tips=len(names), n_ref_tips=int(len(r)),
                         n_env_tips=int(sum(1 for n in names if n.startswith("ENV_"))),
                         mr_cld3=maj.index[0] if len(maj) else "env_only",
                         mr_cld3_purity=round(maj.iloc[0] / maj.sum(), 3) if len(maj) else None,
                         mr_cld3_all=";".join(f"{k}:{v}" for k, v in maj.items()),
                         phyla=";".join(f"{k}:{v}" for k, v in tx.phylum.value_counts().items()),
                         domains=";".join(f"{k}:{v}" for k, v in tx.domain.value_counts().items()),
                         helixC=";".join(f"{k}:{v}" for k, v in tx.helixC.value_counts().head(5).items())))
    C = pd.DataFrame(rows)

    # incongruence on the whole ingroup and inside each clade
    lab_p = {l.name: tax.at[l.name, "phylum"] for l in ing.get_leaves()}
    lab_d = {l.name: tax.at[l.name, "domain"] for l in ing.get_leaves()}
    inc = [dict(scope="ingroup", label="phylum", **incongruence(ing, lab_p, rng, n_perm)),
           dict(scope="ingroup", label="domain", **incongruence(ing, lab_d, rng, n_perm))]
    for c in C.itertuples():
        names = [n for n, k in tip_clade.items() if k == c.clade]
        sub = t.get_common_ancestor(names) if len(names) > 1 else None
        if sub is None:
            continue
        d = incongruence(sub, {n: lab_p[n] for n in names}, rng, n_perm)
        inc.append(dict(scope=c.clade, label="phylum", **d))
    I = pd.DataFrame(inc)
    C = C.merge(I[I.label == "phylum"].drop(columns=["label", "n_tips"]).rename(columns={"scope": "clade"}),
                on="clade", how="left")

    # MR_CLD3 monophyly among reference tips (env tips ignored)
    reft = [l.name for l in ing.get_leaves() if l.name in ref.index]
    mono = []
    for cid, s in ref[ref.index.isin(reft) & (ref != "backbone_unassigned")].groupby(ref):
        mem = set(s.index)
        if len(mem) < 2:
            continue
        anc = t.get_common_ancestor(list(mem))
        under = [l.name for l in anc.get_leaves()]
        intr = [n for n in under if n in ref.index and n not in mem]
        mono.append(dict(mr_cld3=cid, n_ref_tips=len(mem), monophyletic_among_ref=not intr,
                         intruding_ref_tips=len(intr),
                         env_tips_nested=sum(1 for n in under if n.startswith("ENV_"))))
    M = pd.DataFrame(mono)

    pd.Series(tip_clade, name="clade").rename_axis("tip").to_csv(f"{out}_tip_clades.tsv", sep="\t")
    C.to_csv(f"{out}_clades.tsv", sep="\t", index=False)
    I.to_csv(f"{out}_incongruence.tsv", sep="\t", index=False)
    if len(M):
        M.to_csv(f"{out}_mrcld3_monophyly.tsv", sep="\t", index=False)
    print(f"{len(C)} level-1 clades; env_only {int((C.mr_cld3 == 'env_only').sum())}; "
          f"tips in clades {len(tip_clade)}/{len(ing.get_leaves())}")
    print(I[I.scope == "ingroup"].to_string(index=False))


if __name__ == "__main__":
    main()
