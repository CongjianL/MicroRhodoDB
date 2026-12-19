#!/usr/bin/env python
"""MR_CLD5 clades on MR_RT_005: the v1.5 clade rule (pipeline/v150/define_clades.py) with branch support read correctly.

define_clades.py keeps support as node attributes and then reroots the tree. Support belongs to the branch above a node,
so on the path between the old and the new root every value ends up one node away from its branch (17-25 nodes per
tree). That is how MR_CLD3_017 (100 tips) was released with UFBoot 100 although its branch has 72. The v1.5 script stays
as it is, because it reproduces the released MR_CLD3 and MR_CLD4; here support is looked up by bipartition after rooting.

--pooled replaces each tree's UFBoot by the mean over the three searches (runN.splits.nex beside each tree), so that one
search landing just above or below the cutoff does not decide a clade. SH-aLRT stays that of the tree itself.

Usage: define_clades_v210.py TREE1,TREE2,TREE3 tips_annot.tsv OUTDIR [--pooled]      (TREE1 = release tree)
"""
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "v150"))
import define_clades as dc  # noqa: E402

NAN = float("nan")
_load, _root = dc.load, dc.root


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


def read_splits(path, every):
    """{bipartition: bootstrap percentage} from an IQ-TREE .splits.nex file."""
    text = open(path).read()
    name = {int(i): n for i, n in re.findall(r"\[(\d+)\]\s+'([^']+)'", text)}
    if frozenset(name.values()) != every:
        raise SystemExit(f"{path}: its taxa are not the tips of the tree")
    out = {}
    for line in re.search(r"matrix(.*?);", text, re.S | re.I).group(1).splitlines():
        f = line.strip().rstrip(",").split()
        if f:
            out[side((name[int(i)] for i in f[1:]), every)] = float(f[0])
    return out


def install(split_files=()):
    """Make define_clades use support by bipartition; with split_files, UFBoot is the mean over those searches."""
    pools = []

    def load(treefile, annot):
        t = _load(treefile, annot)
        every, sup = frozenset(t.get_leaf_names()), tree_support(t)
        if split_files and not pools:
            pools.extend(read_splits(p, every) for p in split_files)
        if pools:
            sup = {s: (a, sum(p.get(s, 0.0) for p in pools) / len(pools)) for s, (a, _) in sup.items()}
        t.add_features(support_of=sup)
        return t

    def root(t, mode, outgroup):
        sup, every = t.support_of, frozenset(t.get_leaf_names())
        t = _root(t, mode, outgroup)
        for n in t.traverse():
            if not n.is_leaf():
                alrt, ufb = (NAN, NAN) if n.is_root() else sup.get(side(n.get_leaf_names(), every), (NAN, NAN))
                n.add_features(alrt=alrt, ufb=ufb)
                # the rooted tree is written with node names, so they have to follow the branches too
                n.name = "" if ufb != ufb else f"{alrt:g}/{round(ufb, 1):g}"
        return t

    dc.load, dc.root = load, root


def main():
    args = [a for a in sys.argv[1:] if a != "--pooled"]
    trees, annot, out = args[0].split(","), args[1], args[2]
    install([t.replace(".treefile", ".splits.nex") for t in trees] if "--pooled" in sys.argv else ())
    os.makedirs(out, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        dc.grid(trees, annot, td)
        dc.final(trees[0], annot, td)
        for f in sorted(os.listdir(td)):
            text = open(os.path.join(td, f)).read().replace("MR_CLD3_", "MR_CLD5_")
            with open(os.path.join(out, f.replace("MR_CLD3", "MR_CLD5").replace("MR_RT_003", "MR_RT_005")), "w") as fh:
                fh.write(text)


if __name__ == "__main__":
    main()
