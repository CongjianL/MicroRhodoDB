"""Branch support must stay on its branch when the tree is rerooted (pipeline/v210/define_clades_v210.py)."""
import importlib
import sys
from pathlib import Path

import pytest

pytest.importorskip("ete3")
pytest.importorskip("sklearn")
pd = pytest.importorskip("pandas")
ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "refpkg/MR_RT_003"


@pytest.fixture()
def mod():
    sys.path[:0] = [str(ROOT / "pipeline/v210"), str(ROOT / "pipeline/v150")]
    for m in ("define_clades", "define_clades_v210"):
        sys.modules.pop(m, None)
    yield importlib.import_module("define_clades_v210")
    del sys.path[:2]
    for m in ("define_clades", "define_clades_v210"):
        sys.modules.pop(m, None)


def outgroup():
    a = pd.read_csv(PKG / "tips_annot.tsv", sep="\t")
    return set(a.loc[a.tip_role == "outgroup_heliorhodopsin", "source_acc"])


def released_017():
    m = pd.read_csv(PKG / "clades/MR_CLD3_tips.tsv", sep="\t")
    return frozenset(m.loc[m.clade_id == "MR_CLD3_017", "source_acc"])


@pytest.mark.parametrize("mode", ["outgroup", "midpoint"])
def test_support_follows_its_branch(mod, mode):
    mod.install()
    t = mod.dc.load(str(PKG / "tree/run1.treefile"), None)
    want, every = mod.tree_support(t), frozenset(t.get_leaf_names())
    seen = 0
    for n in mod.dc.root(t, mode, outgroup()).traverse():
        if not n.is_leaf() and n.ufb == n.ufb:
            assert (n.alrt, n.ufb) == want[mod.side(n.get_leaf_names(), every)]
            seen += 1
    assert seen >= len(want)


def test_released_fungal_clade_fails_with_its_own_support(mod):
    og, big = outgroup(), released_017()
    def clades():
        t = mod.dc.root(mod.dc.load(str(PKG / "tree/run1.treefile"), None), "outgroup", og)
        return {frozenset(c[0]): c[1:] for c in mod.dc.clades(t, og, 5, 100, 95, 80)}
    assert len(big) == 100 and clades()[big] == (100.0, 100.0)  # the v1.5 script, as released
    mod.install()
    new = clades()
    assert big not in new and len(new) == 19


def test_pooled_support_is_the_mean_of_the_searches(mod, tmp_path):
    files = []
    for i, w in enumerate((90, 96, 99)):
        p = tmp_path / f"run{i}.splits.nex"
        p.write_text("#nexus\nTAXLABELS\n" + "".join(f"[{k}] '{x}'\n" for k, x in enumerate("abcde", 1))
                     + f";\nMATRIX\n\t{w}\t 1 2,\n\t{100 if i else 40}\t 4 5,\n;\nEND;\n")
        files.append(str(p))
    tree = tmp_path / "t.treefile"
    tree.write_text("((a:1,b:1)85/90:1,c:1,(d:1,e:1)70/40:1);")
    mod.install(files)
    got = mod.dc.load(str(tree), None).support_of
    assert got == {frozenset("cde"): (85.0, 95.0), frozenset("de"): (70.0, 80.0)}
