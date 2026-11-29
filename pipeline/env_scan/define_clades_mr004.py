#!/usr/bin/env python3
"""MR_CLD4 clades on the MR_RT_004 release tree with the unchanged v1.5 algorithm (pipeline/v150/define_clades.py).

define_clades.py writes MR_RT_003/MR_CLD3 file names and clade ids; this wrapper runs its grid() and final()
unchanged in a scratch directory and renames the outputs (MR_CLD3_ -> MR_CLD4_, MR_RT_003 -> MR_RT_004).
grid: robustness of the primary setting across the three ML searches and midpoint rooting (first tree = release
tree). final: clades, subclades and tip membership on the release tree.
Usage: define_clades_mr004.py <release tree> <tree2,tree3> <tips_annot.tsv> <outdir>
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "v150"))
import define_clades as dc  # noqa: E402


def main():
    rel, others, annot, out = sys.argv[1], sys.argv[2].split(","), sys.argv[3], sys.argv[4]
    os.makedirs(out, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        dc.grid([rel] + others, annot, td)
        dc.final(rel, annot, td)
        for f in sorted(os.listdir(td)):
            new = f.replace("MR_CLD3", "MR_CLD4").replace("MR_RT_003", "MR_RT_004")
            src, dst = os.path.join(td, f), os.path.join(out, new)
            if f.endswith((".tsv", ".treefile")):
                txt = open(src).read().replace("MR_CLD3_", "MR_CLD4_")
                open(dst, "w").write(txt)
            else:
                shutil.copy(src, dst)
            print("wrote", dst)


if __name__ == "__main__":
    main()
