#!/usr/bin/env python
"""MR_CLD5 clades on MR_RT_005: branches that pass both support cutoffs in at least two of the three searches.

The v1.5 rule (pipeline/v150/define_clades.py) reads one tree, top-down from its root: a branch with UFBoot >= 95 and
SH-aLRT >= 80 over 5-100 ingroup tips is a clade; level 2 is the same with 3-40 tips. Two things change here.

1. Support is looked up by bipartition. define_clades.py keeps it as node attributes and then reroots the tree, which
   leaves every value on the path between the old and the new root one node away from its branch. That is how
   MR_CLD3_017 (100 tips) was released with UFBoot 100 although its branch has 72. The v1.5 script stays as it is,
   because it reproduces the released MR_CLD3 and MR_CLD4.
2. A branch counts if it passes both cutoffs in the same search, in at least SEARCHES of the replicate searches. Two
   such branches share a search, so they never conflict, and no search is the reference for membership. The first tree
   only gives the order of the clades and the branch lengths of the rooted tree.

The rule was chosen on 2026-12-20 after its results and those of the alternatives (one search, mean UFBoot, all three
searches) were seen; clade_robustness_grid.tsv has them side by side. Tables keep the v1.5 columns, with `ufboot` and
`sh_alrt` of the first tree, plus the values of every search and the number of searches that pass.

Usage: define_clades_v210.py TREE1,TREE2,TREE3 tips_annot.tsv OUTDIR      (TREE1 = release tree)
"""
import os
import sys

import numpy as np
import pandas as pd
from ete3 import Tree
from sklearn.metrics import adjusted_rand_score

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "v150"))
import define_clades as dc  # noqa: E402  (its rooting, cutoffs and singleton partition; not its clade walk)

SCHEME, TREE_ID, SEARCHES = "MR_CLD5", "MR_RT_005", 2
CUT = {k: dc.PRIMARY[k] for k in ("ufb", "alrt")}
SIZE, SUBSIZE = ((d["min_size"], d["max_size"]) for d in (dc.PRIMARY, dc.SUB))


def side(tips, every):
    """One canonical side of a bipartition: the one without the alphabetically first tip."""
    tips = frozenset(tips)
    return every - tips if min(every) in tips else tips


def tree_support(t):
    """{bipartition: (SH-aLRT, UFBoot)} of a tree as IQ-TREE wrote it, before any rerooting."""
    every, out = frozenset(t.get_leaf_names()), {}
    for n in t.traverse():
        if not n.is_leaf() and not n.is_root() and "/" in (n.name or ""):
            out[side(n.get_leaf_names(), every)] = tuple(float(x) for x in n.name.split("/")[:2])
    return out


class Searches:
    """The replicate searches of one alignment: the support of every branch in each of them."""

    def __init__(self, trees, outgroup):
        self.trees, self.og = [Tree(t, format=1) if isinstance(t, str) else t for t in trees], frozenset(outgroup)
        self.every = frozenset(self.trees[0].get_leaf_names())
        self.support = [tree_support(t) for t in self.trees]
        for i, (t, s) in enumerate(zip(self.trees, self.support), 1):
            if frozenset(t.get_leaf_names()) != self.every:
                raise SystemExit(f"search {i} has other tips than search 1")
            if side(self.og, self.every) not in s:
                raise SystemExit(f"search {i}: the outgroup is not monophyletic, so it cannot root the tree")

    def values(self, tips):
        """[(SH-aLRT, UFBoot) or None] of the branch above these tips, per search."""
        return [s.get(side(tips, self.every)) for s in self.support]

    def passing(self, need=SEARCHES, ufb=CUT["ufb"], alrt=CUT["alrt"], only=None):
        """Ingroup sides of the branches passing both cutoffs in at least `need` searches (or in search `only`)."""
        use = self.support if only is None else [self.support[only]]
        if 2 * need <= len(use):
            raise ValueError("branches found in half of the searches or fewer can conflict")
        votes = {}
        for s in use:
            for b, (a, u) in s.items():
                if a >= alrt and u >= ufb:
                    votes[b] = votes.get(b, 0) + 1
        sides = (b if not b & self.og else self.every - b for b, n in votes.items() if n >= need)
        return {g for g in sides if not g & self.og}


def largest(groups, size):
    """The groups within the size window that are not inside another one: what the top-down walk stops at."""
    fit = [g for g in groups if size[0] <= len(g) <= size[1]]
    return [g for g in fit if not any(g < h for h in fit)]


def subclades(groups, clades):
    """[(clade or None, group)]: the largest level-2 groups strictly inside one clade or wholly on the backbone."""
    home = {x: c for c in clades for x in c}
    nested = [g for g in groups if g not in set(clades) and len({home.get(x) for x in g}) == 1]
    return [(home.get(next(iter(g))), g) for g in largest(nested, SUBSIZE)]


def rooted(s):
    """The release tree rooted on the outgroup, with the support of each branch on the node below it."""
    t = dc.root(s.trees[0], "outgroup", s.og)
    for n in t.traverse():
        if not n.is_leaf():
            v = None if n.is_root() else s.support[0].get(side(n.get_leaf_names(), s.every))
            n.name = f"{v[0]:g}/{v[1]:g}" if v else ""
    return t


def best_jaccard(g, groups):
    return max((len(g & h) / len(g | h) for h in groups), default=0.0)


def tables(s, annot):
    """(clades, subclades, tips, stability) of the rule; clades are numbered by position in the rooted release tree."""
    A = annot.set_index("source_acc")
    t = rooted(s)
    t.ladderize()
    order = {x: i for i, x in enumerate(t.get_leaf_names())}

    def first(g):
        return min(order[x] for x in g)

    def dom(a, col):
        v = a[col].dropna()
        vc = v[v != ""].value_counts()
        return (vc.index[0], round(vc.iloc[0] / vc.sum(), 3)) if len(vc) else ("", 0.0)

    def support(g):
        v = s.values(g)
        return dict(ufboot=v[0][1] if v[0] else np.nan, sh_alrt=v[0][0] if v[0] else np.nan,
                    searches_passed=sum(bool(x) and x[1] >= CUT["ufb"] and x[0] >= CUT["alrt"] for x in v),
                    ufboot_searches="/".join(f"{x[1]:g}" if x else "-" for x in v),
                    sh_alrt_searches="/".join(f"{x[0]:g}" if x else "-" for x in v))

    groups = s.passing()
    clades = sorted(largest(groups, SIZE), key=first)
    name = {c: f"{SCHEME}_{i:03d}" for i, c in enumerate(clades, 1)}
    crow, srow, stab, sub_of = [], [], [], {}
    single = [largest(s.passing(1, only=i), SIZE) for i in range(len(s.trees))]
    mid = {frozenset(n.get_leaf_names()) for n in dc.root(s.trees[0], "midpoint", s.og).traverse()}
    midpoint = largest([g for g in groups if g in mid or s.values(g)[0] is None], SIZE)
    for c in clades:
        a = A.loc[sorted(c, key=order.get)]
        e1 = a.exp_class.dropna()
        anchors = a.index[a.exp_class.notna() | a.tip_role.isin(["seed", "anchor_characterized"])]
        row = dict(clade_id=name[c], n_tips=len(c), **support(c))
        for col, label, frac in (("subfamily_v14", "dominant_subfamily_v14", "subfamily_fraction"),
                                 ("helixC_motif", "dominant_helixC_motif", "motif_fraction"),
                                 ("tax_domain", "dominant_domain", "domain_fraction"),
                                 ("phylum", "dominant_phylum", "phylum_fraction")):
            row[label], row[frac] = dom(a, col)
        crow.append(row | dict(e1_classes=";".join(f"{k}x{v}" for k, v in e1.value_counts().items()),
                               clade_function_e1_consensus=e1.iloc[0] if e1.nunique() == 1 else "",
                               n_anchors=len(anchors), anchors=";".join(anchors)))
        stab.append(dict(clade_id=name[c], size=len(c))
                    | {f"jaccard_run{i}": best_jaccard(c, g) for i, g in enumerate(single, 1)}
                    | dict(jaccard_midpoint=best_jaccard(c, midpoint)))
    count = {}
    for parent, g in sorted(subclades(groups, clades), key=lambda p: first(p[1])):
        count[parent] = count.get(parent, 0) + 1
        sid = f"{name[parent]}.{count[parent]:02d}" if parent else f"{SCHEME}_B{count[parent]:02d}"
        a = A.loc[sorted(g, key=order.get)]
        e1 = a[a.exp_class.notna()]
        srow.append(dict(subclade_id=sid, parent_clade=name.get(parent, "backbone"), n_tips=len(g), **support(g),
                         dominant_subfamily_v14=dom(a, "subfamily_v14")[0],
                         dominant_helixC_motif=dom(a, "helixC_motif")[0],
                         dominant_domain=dom(a, "tax_domain")[0], dominant_phylum=dom(a, "phylum")[0],
                         e1_classes=";".join(f"{k}x{v}" for k, v in e1.exp_class.value_counts().items()),
                         clade_function_e1_consensus=e1.exp_class.iloc[0] if e1.exp_class.nunique() == 1 else "",
                         e1_members=";".join(f"{i}:{r.protein_label}" for i, r in e1.iterrows())))
        sub_of.update(dict.fromkeys(g, sid))
    clade_of = {x: name[c] for c in clades for x in c}
    tips = sorted(s.every - s.og, key=lambda x: (clade_of.get(x, "~"), order[x]))
    trow = [(clade_of.get(x, "backbone_unassigned"), x, sub_of.get(x, "")) for x in tips]
    return (pd.DataFrame(crow), pd.DataFrame(srow), pd.DataFrame(trow, columns=["clade_id", "source_acc", "subclade_id"]),
            pd.DataFrame(stab))


def grid(s):
    """Level-1 clades under other rules, size windows and cutoffs, against the rule above."""
    ingroup = sorted(s.every - s.og)

    def labels(groups):
        return dc.partition([(g, 0, 0) for g in groups], ingroup)

    ref = largest(s.passing(), SIZE)
    n = len(s.trees)
    rules = [(f"{SEARCHES} of {n}", dict(need=SEARCHES)), (f"{n} of {n}", dict(need=n))]
    rules += [(f"search {i + 1} only", dict(need=1, only=i)) for i in range(n)]
    rows = []
    for rule, how in rules:
        for size in ((3, 60), SIZE, (10, 200)):
            for ufb, alrt in ((95, 80), (90, 70), (99, 90)):
                g = largest(s.passing(ufb=ufb, alrt=alrt, **how), size)
                js = [best_jaccard(c, g) for c in ref]
                rows.append(dict(rule=rule, min_size=size[0], max_size=size[1], ufb=ufb, alrt=alrt, n_clades=len(g),
                                 n_tips_in_clades=sum(map(len, g)),
                                 ari_vs_primary=round(adjusted_rand_score(labels(ref), labels(g)), 4),
                                 median_best_jaccard=float(np.median(js)),
                                 frac_primary_clades_recovered_j1=round(float(np.mean([j == 1 for j in js])), 4)))
    return pd.DataFrame(rows)


def main():
    trees, annot, out = sys.argv[1].split(","), pd.read_csv(sys.argv[2], sep="\t"), sys.argv[3]
    s = Searches(trees, annot.loc[annot.tip_role == "outgroup_heliorhodopsin", "source_acc"])
    os.makedirs(out, exist_ok=True)
    clades, subs, tips, stability = tables(s, annot)
    for frame, name in ((clades, f"{SCHEME}_clades"), (subs, f"{SCHEME}_subclades"), (tips, f"{SCHEME}_tips"),
                        (stability, "clade_stability_primary"), (grid(s), "clade_robustness_grid")):
        frame.to_csv(f"{out}/{name}.tsv", sep="\t", index=False)
    rooted(s).write(format=1, outfile=f"{out}/{TREE_ID}.rooted.treefile")
    print(f"{len(clades)} clades with {clades.n_tips.sum()} tips ({(clades.searches_passed < len(trees)).sum()} of them "
          f"pass in {SEARCHES} searches only); {len(subs)} subclades and backbone groups; "
          f"{(tips.clade_id == 'backbone_unassigned').sum()} backbone tips")


if __name__ == "__main__":
    main()
