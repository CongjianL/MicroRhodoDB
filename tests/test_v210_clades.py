"""MR_CLD5 clades: support stays on its branch, and a branch needs both cutoffs in two searches (define_clades_v210.py)."""
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

ete3 = pytest.importorskip("ete3")
pytest.importorskip("sklearn")
pd = pytest.importorskip("pandas")
ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "refpkg/MR_RT_003"
RUNS = [str(PKG / f"tree/run{i}.treefile") for i in (1, 2, 3)]


@pytest.fixture(scope="module")
def mod():
    sys.path[:0] = [str(ROOT / "pipeline/v210"), str(ROOT / "pipeline/v150")]
    for m in ("define_clades", "define_clades_v210"):
        sys.modules.pop(m, None)
    yield importlib.import_module("define_clades_v210")
    del sys.path[:2]
    for m in ("define_clades", "define_clades_v210"):
        sys.modules.pop(m, None)


@pytest.fixture(scope="module")
def outgroup():
    a = pd.read_csv(PKG / "tips_annot.tsv", sep="\t")
    return frozenset(a.loc[a.tip_role == "outgroup_heliorhodopsin", "source_acc"])


@pytest.fixture(scope="module")
def output(tmp_path_factory):
    """The script run on the three MR_RT_003 searches."""
    out = tmp_path_factory.mktemp("clades")
    subprocess.run([sys.executable, str(ROOT / "pipeline/v210/define_clades_v210.py"), ",".join(RUNS),
                    str(PKG / "tips_annot.tsv"), str(out)], check=True, capture_output=True, text=True)
    return out


def tree(**support):
    """Ingroup a-f, outgroup x,y: ((a,b)AB,c)ABC against ((d,e)DE,f)DEF."""
    s = dict(AB="100/100", ABC="100/100", DE="100/100", DEF="100/100") | support
    return ete3.Tree("(x:1,y:1,(((a:1,b:1){AB}:1,c:1){ABC}:1,((d:1,e:1){DE}:1,f:1){DEF}:1)100/100:1);".format(**s), format=1)


def test_released_fungal_clade_fails_with_its_own_support(mod, outgroup):
    m = pd.read_csv(PKG / "clades/MR_CLD3_tips.tsv", sep="\t")
    big = frozenset(m.loc[m.clade_id == "MR_CLD3_017", "source_acc"])
    old = mod.dc.clades(mod.dc.root(mod.dc.load(RUNS[0], None), "outgroup", outgroup), outgroup, 5, 100, 95, 80)
    assert len(big) == 100 and {frozenset(c[0]): c[1:] for c in old}[big] == (100.0, 100.0)  # as released
    s = mod.Searches(RUNS, outgroup)
    assert s.values(big)[0] == (50.3, 72.0)
    new = mod.largest(s.passing(1, only=0), mod.SIZE)
    assert big not in new and len(new) == 19


def test_rooted_tree_is_written_with_support_on_its_branches(mod, output):
    raw = mod.tree_support(ete3.Tree(RUNS[0], format=1))
    t = ete3.Tree(str(output / "MR_RT_005.rooted.treefile"), format=1)
    every, seen = frozenset(t.get_leaf_names()), set()
    for n in t.traverse():
        if not n.is_leaf() and not n.is_root():
            b = mod.side(n.get_leaf_names(), every)
            if b in raw:
                assert tuple(map(float, n.name.split("/"))) == raw[b]
                seen.add(b)
            else:
                assert n.name == ""
    assert seen == set(raw)


def test_both_cutoffs_have_to_hold_in_the_same_search_twice(mod):
    abc, de = frozenset("abc"), frozenset("de")
    trees = [tree(ABC="90/96"), tree(ABC="70/99", DE="80/95"), tree(ABC="99/94", DE="79/95")]
    got = mod.Searches(trees, "xy").passing()
    assert abc not in got      # SH-aLRT and UFBoot each hold twice, but together only once
    assert de in got           # exactly on both cutoffs counts; one failing search does not decide
    assert de not in mod.Searches(trees, "xy").passing(3)
    assert not any(g & frozenset("xy") for g in got)


def test_branch_absent_from_one_search(mod):
    other = ete3.Tree("(x:1,y:1,(((a:1,c:1)100/100:1,b:1)100/100:1,((d:1,e:1)100/100:1,f:1)100/100:1)100/100:1);", format=1)
    two = mod.Searches([other, tree(), tree()], "xy")
    assert two.values("ab") == [None, (100.0, 100.0), (100.0, 100.0)]
    assert frozenset("ab") in two.passing() and frozenset("ac") not in two.passing()


def test_conflicting_rules_and_unusable_searches_are_refused(mod):
    s = mod.Searches([tree(), tree(), tree()], "xy")
    with pytest.raises(ValueError):
        s.passing(1)
    split = ete3.Tree("((x:1,a:1)100/100:1,(y:1,b:1)100/100:1,(c:1,(d:1,(e:1,f:1)1/1:1)1/1:1)1/1:1);", format=1)
    with pytest.raises(SystemExit, match="not monophyletic"):
        mod.Searches([tree(), split], "xy")
    with pytest.raises(SystemExit, match="other tips"):
        mod.Searches([tree(), ete3.Tree("(x:1,y:1,(a:1,b:1)100/100:1);", format=1)], "xy")


def test_membership_does_not_depend_on_the_order_of_the_searches(mod, outgroup):
    sets = [mod.Searches([RUNS[i] for i in o], outgroup).passing() for o in ((0, 1, 2), (2, 0, 1))]
    assert sets[0] == sets[1]
    assert all(not a & b or a <= b or b <= a for a in sets[0] for b in sets[0])


def test_tables_agree_with_each_other_and_with_the_trees(mod, output, outgroup):
    c, s, t, j = (pd.read_csv(output / f"{n}.tsv", sep="\t", keep_default_na=False)
                  for n in ("MR_CLD5_clades", "MR_CLD5_subclades", "MR_CLD5_tips", "clade_stability_primary"))
    of = {k: frozenset(g.source_acc) for k, g in t.groupby("clade_id")}
    sub = {k: frozenset(g.source_acc) for k, g in t[t.subclade_id != ""].groupby("subclade_id")}
    runs = mod.Searches(RUNS, outgroup)
    assert len(t) == t.source_acc.nunique() == 472 - 15 and not set(t.source_acc) & outgroup
    # stability rows carry the clade they describe (MR_CLD4 was released with 12 of 27 on the wrong clade)
    assert list(j.clade_id) == list(c.clade_id) and list(j["size"]) == list(c.n_tips)
    single = [mod.largest(runs.passing(1, only=i), mod.SIZE) for i in range(3)]
    for r in c.itertuples():
        tips = of[r.clade_id]
        assert len(tips) == r.n_tips and r.searches_passed >= 2 and 5 <= r.n_tips <= 100
        assert r.ufboot_searches == "/".join(f"{v[1]:g}" if v else "-" for v in runs.values(tips))
        row = j[j.clade_id == r.clade_id].iloc[0]
        for i in range(3):
            assert (row[f"jaccard_run{i + 1}"] == 1) == (tips in single[i])
    for r in s.itertuples():
        assert len(sub[r.subclade_id]) == r.n_tips and r.searches_passed >= 2
        home = of["backbone_unassigned" if r.parent_clade == "backbone" else r.parent_clade]
        assert sub[r.subclade_id] < home
