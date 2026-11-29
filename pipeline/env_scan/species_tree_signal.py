#!/usr/bin/env python3
"""Phylogenetic signal of rhodopsin presence/absence on the GTDB R232 species trees (bac120, ar53).

Tip states per trait (typeI, helio): 1 if the species representative carries >= 1 such protein; 0 if it carries
none and its genome is high quality (CheckM2 completeness >= 90, contamination <= 5); otherwise unknown (an
incomplete genome may have lost the gene in assembly). Unknown tips are ambiguous ({0,1}) in Fitch parsimony.

Per tree and trait:
  obs_changes  Fitch minimum number of state changes (multifurcations: k - max state count)
  null         the same after permuting the known states among known tips (n_perm permutations)
  ratio        obs / null_mean; << 1 means presence is clumped on the species tree (vertical inheritance or
               clade-restricted gain), ~1 means scattered (frequent transfer and/or loss)
  gains/losses state changes on one most-parsimonious reconstruction (root: 0 when ambiguous; a child keeps the
               parent state when it can) - tie-breaking makes these indicative, not unique
Per phylum (internal node labelled p__): the same, with the null permuting states only among that phylum's known
tips, so it tests clumping inside the phylum at its own prevalence.

Usage: species_tree_signal.py <genomes.tsv from annotate_gtdb.py> <bac120.tree> <ar53.tree> <out_dir> [n_perm]
"""
import re
import sys

import numpy as np
import pandas as pd

TOK = re.compile(r"'[^']*'|[(),;:]|[^(),;:']+")


def parse_newick(s):
    """Return parent array, children lists, node labels (tips: names, internal: support/taxon label)."""
    parent, children, label = [-1], [[]], [""]
    cur, expect_len = 0, False
    for t in TOK.findall(s):
        if t == "(":
            parent.append(cur); children.append([]); label.append("")
            children[cur].append(len(parent) - 1); cur = len(parent) - 1
        elif t == ",":
            cur = parent[cur]
            parent.append(cur); children.append([]); label.append("")
            children[cur].append(len(parent) - 1); cur = len(parent) - 1
        elif t == ")":
            cur = parent[cur]
        elif t == ":":
            expect_len = True
        elif t == ";":
            break
        else:
            if expect_len:
                expect_len = False
            else:
                label[cur] = t.strip("'")
    # the first '(' opened a child of the dummy node 0; node 0 is the root holder
    return np.array(parent), children, label


def postorder(children, root=0):
    order, stack = [], [(root, False)]
    while stack:
        n, done = stack.pop()
        if done:
            order.append(n)
        else:
            stack.append((n, True))
            stack.extend((c, False) for c in children[n])
    return order


def fitch(children, internal_post, tip_idx, tip_sets):
    """tip_sets: (n_tips, P) uint8 bitsets (1={0}, 2={1}, 3={0,1}). Returns sets and per-node cost, both (N, P)."""
    N, P = len(children), tip_sets.shape[1]
    S = np.zeros((N, P), dtype=np.uint8)
    C = np.zeros((N, P), dtype=np.int32)      # cumulative cost of the subtree
    S[tip_idx] = tip_sets
    for n in internal_post:
        ch = children[n]
        cs = S[ch]
        c0 = (cs & 1).astype(bool).sum(0)
        c1 = (cs & 2).astype(bool).sum(0)
        m = np.maximum(c0, c1)
        S[n] = (c0 == m) * 1 + (c1 == m) * 2
        C[n] = C[ch].sum(0) + (len(ch) - m)
    return S, C


def mpr(children, preorder_internal, S, root):
    """One most-parsimonious reconstruction for column 0 of S; returns state per node and gain/loss flags."""
    st = np.full(len(children), -1, dtype=np.int8)
    s = S[root, 0]
    st[root] = 0 if s & 1 else 1
    gains = np.zeros(len(children), dtype=bool); losses = np.zeros(len(children), dtype=bool)
    for n in preorder_internal:
        for c in children[n]:
            cs = S[c, 0]
            if cs & (1 << st[n]):
                st[c] = st[n]
            else:
                st[c] = 0 if cs & 1 else 1
                gains[c] = st[c] == 1; losses[c] = st[c] == 0
    return st, gains, losses


def main():
    gfile, bac, ar, out = sys.argv[1:5]
    n_perm = int(sys.argv[5]) if len(sys.argv) > 5 else 100
    rng = np.random.default_rng(20261127)
    g = pd.read_csv(gfile, sep="\t", dtype={"genome": str})
    g["hq"] = g.hq.astype(str).str.lower().eq("true")
    rows, prow = [], []
    for tree_name, path in (("bac120", bac), ("ar53", ar)):
        parent, children, label = parse_newick(open(path).read())
        root = children[0][0] if len(children[0]) == 1 else 0
        post = postorder(children, root)
        internal_post = [n for n in post if children[n]]
        tips = [n for n in post if not children[n]]
        names = [label[n] for n in tips]
        gi = g.set_index("genome").reindex(names)
        if gi.typeI.isna().any():
            sys.exit(f"{tree_name}: {int(gi.typeI.isna().sum())} tree tips not in genomes table")
        tip_idx = np.array(tips)
        # phylum nodes: internal labels carrying p__
        phy_nodes = {}
        for n in internal_post:
            m = re.search(r"p__([^;]+)", label[n])
            if m:
                phy_nodes[n] = m.group(1).strip()
        # tip -> phylum node (nearest p__ ancestor)
        tip_phy = np.full(len(children), -1)
        pre = post[::-1]
        for n in pre:
            if n in phy_nodes:
                tip_phy[n] = n
            elif parent[n] >= 0 and n != root:
                tip_phy[n] = tip_phy[parent[n]] if tip_phy[n] < 0 else tip_phy[n]
        tphy = tip_phy[tip_idx]
        preorder_internal = [n for n in pre if children[n]]

        for trait in ("typeI", "helio"):
            present = gi[trait].to_numpy() > 0
            known = present | gi.hq.to_numpy()
            obs = np.where(present, 2, np.where(known, 1, 3)).astype(np.uint8)
            kidx = np.flatnonzero(known)
            # column 0 = observed; then global permutations; then within-phylum permutations
            cols = [obs]
            for _ in range(n_perm):
                x = obs.copy(); x[kidx] = rng.permutation(obs[kidx]); cols.append(x)
            for _ in range(n_perm):
                x = obs.copy()
                for ph in np.unique(tphy):
                    ii = kidx[tphy[kidx] == ph]
                    x[ii] = rng.permutation(obs[ii])
                cols.append(x)
            T = np.stack(cols, axis=1)
            S, C = fitch(children, internal_post, tip_idx, T)
            st, gains, losses = mpr(children, preorder_internal, S, root)
            tot = C[root]
            null = tot[1:1 + n_perm]
            rows.append(dict(tree=tree_name, trait=trait, n_species=len(tips), n_present=int(present.sum()),
                             n_unknown=int((~known).sum()), obs_changes=int(tot[0]),
                             null_mean=round(float(null.mean()), 1), null_sd=round(float(null.std()), 1),
                             ratio=round(float(tot[0] / null.mean()), 4),
                             z=round(float((tot[0] - null.mean()) / null.std()), 1) if null.std() else None,
                             gains_mpr=int(gains.sum()), losses_mpr=int(losses.sum()), root_state=int(st[root])))
            # per-phylum
            sub_gains, sub_losses = {}, {}
            for n in post:  # accumulate gains/losses within each phylum subtree (including its stem)
                ph = tip_phy[n]
                if ph >= 0:
                    sub_gains[ph] = sub_gains.get(ph, 0) + int(gains[n])
                    sub_losses[ph] = sub_losses.get(ph, 0) + int(losses[n])
            for n, ph in phy_nodes.items():
                mask = tphy == n
                npres = int(present[mask].sum())
                if mask.sum() < 20 or npres == 0:
                    continue
                wnull = C[n, 1 + n_perm:]
                prow.append(dict(tree=tree_name, trait=trait, phylum=ph, n_species=int(mask.sum()),
                                 n_known=int(known[mask].sum()), n_present=npres,
                                 frac_present_known=round(npres / max(1, int(known[mask].sum())), 4),
                                 obs_changes=int(C[n, 0]), null_mean_within=round(float(wnull.mean()), 1),
                                 ratio_within=round(float(C[n, 0] / wnull.mean()), 4) if wnull.mean() else None,
                                 gains_mpr=sub_gains.get(n, 0), losses_mpr=sub_losses.get(n, 0),
                                 stem_state=int(st[n]), ancestor_state=int(st[parent[n]]) if parent[n] >= 0 else None))
            print(rows[-1], flush=True)
    pd.DataFrame(rows).to_csv(f"{out}/species_tree_signal.tsv", sep="\t", index=False)
    pd.DataFrame(prow).sort_values(["trait", "n_present"], ascending=[True, False]).to_csv(
        f"{out}/phylum_signal.tsv", sep="\t", index=False)


if __name__ == "__main__":
    main()
