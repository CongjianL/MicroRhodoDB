"""PR-4 gate G4: phylogeny explorer data (schema 1.2.0, current export 1.3.0) reconciles with the frozen refpkg and SQLite.

Run from the repository root:
    pytest -q tests/test_web_phylogeny.py

The exporter is run once into a temporary directory. Every expected value is recomputed here from
refpkg/MR_RT_005 and the read-only v2.1.0 database with a Newick parser and bipartition code written
independently of tools/export_web_data.py. The rooted MR_RT_003 file of earlier releases, in which 17 support labels
stand one branch off, shows that the label check here finds such errors.
"""
import collections
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(os.environ.get("MRDB_REPO", ".")).resolve()
DB = Path(os.environ.get("MRDB_DB200") or os.environ.get("MRDB_DB", REPO / "releases/v2.1.0/db/microrhododb_v2.1.0.sqlite"))
REFPKG = REPO / "refpkg/MR_RT_005"
TREE = REFPKG / "tree/MR_RT_005.rooted.treefile"
OLD_REFPKG = REPO / "refpkg/MR_RT_003"
RUN1 = REFPKG / "tree/run1.treefile"
REL = "v2.1.0"
LABEL_RE = re.compile(r"^(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)$")

# MR_RT_003: (internal preorder index, n_tips, frozen rooted-file label, IQ-TREE run1 label of the same bipartition).
# All 17 have last tip A0A3E2H811 (path from the outgroup root to the former run1 top node).
DISCREPANCIES = [
    (15, 457, "92.1/96", "98.8/100"), (20, 452, "82.2/82", "92.1/96"), (56, 416, "76.7/84", "82.2/82"),
    (81, 391, "64.9/67", "76.7/84"), (204, 268, "61.4/84", "64.9/67"), (206, 266, "73.3/76", "61.4/84"),
    (212, 260, "98.7/81", "73.3/76"), (331, 141, "18.9/64", "98.7/81"), (346, 126, "87.6/88", "18.9/64"),
    (356, 116, "75.3/86", "87.6/88"), (358, 114, "11.1/62", "75.3/86"), (362, 110, "93.9/89", "11.1/62"),
    (363, 109, "50.3/72", "93.9/89"), (372, 100, "100/100", "50.3/72"), (424, 48, "87.1/98", "100/100"),
    (425, 47, "40/51", "87.1/98"), (447, 25, None, "40/51"),
]


# ----------------------------------------------------------------------------------------------- parser
class N:
    def __init__(self, parent=None):
        self.parent, self.kids, self.label, self.blen = parent, [], "", None


TOKEN = re.compile(r"\(|\)|,|;|:[^,();]+|[^,():;]+")


def parse(text):
    """Independent tokenising Newick parser -> list of nodes in preorder (root first)."""
    root = N(); cur = root; stack = []
    for tok in TOKEN.findall(text.strip()):
        if tok == "(":
            stack.append(cur); n = N(cur); cur.kids.append(n); cur = n
        elif tok == ",":
            n = N(stack[-1]); stack[-1].kids.append(n); cur = n
        elif tok == ")":
            cur = stack.pop()
        elif tok == ";":
            break
        elif tok.startswith(":"):
            cur.blen = tok[1:]
        else:
            cur.label = tok.strip()
    assert not stack
    order, st = [], [root]
    while st:
        x = st.pop(); order.append(x); st.extend(reversed(x.kids))
    return order


def tipsets(order):
    ts = {}
    for x in reversed(order):
        ts[id(x)] = frozenset([x.label]) if not x.kids else frozenset().union(*(ts[id(k)] for k in x.kids))
    return ts


def bip(s, universe):
    """Canonical unrooted split: the side without the lexicographically smallest tip."""
    ref = min(universe)
    return frozenset(universe - s) if ref in s else frozenset(s)


def sha(p_or_b):
    return hashlib.sha256(p_or_b if isinstance(p_or_b, bytes) else Path(p_or_b).read_bytes()).hexdigest()


def tsv(p):
    lines = Path(p).read_text().splitlines()
    h = lines[0].split("\t")
    return [dict(zip(h, l.split("\t"))) for l in lines[1:] if l.strip()]


# ----------------------------------------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def out(tmp_path_factory):
    o = tmp_path_factory.mktemp("export_pr4")
    db_before = sha(DB)
    r = subprocess.run([sys.executable, str(REPO / "tools/export_web_data.py"), "--repo", str(REPO), "--db", str(DB),
                        "--out", str(o)], capture_output=True, text=True, cwd=str(REPO))
    assert r.returncode == 0, r.stderr
    assert sha(DB) == db_before
    return o / REL


@pytest.fixture(scope="module")
def ex(out):
    return json.loads((out / "phylogeny/explorer.json").read_text())


@pytest.fixture(scope="module")
def clades(out):
    return json.loads((out / "clades.json").read_text())


@pytest.fixture(scope="module")
def rooted():
    order = parse(TREE.read_text())
    return order, tipsets(order)


@pytest.fixture(scope="module")
def run1_support():
    return support_by_split(RUN1)


def support_by_split(path):
    """({bipartition: label}, all tips) of an unrooted tree as IQ-TREE wrote it."""
    order = parse(path.read_text())
    ts = tipsets(order)
    universe = ts[id(order[0])]
    lab = {}
    for x in order[1:]:
        if x.kids:
            k = bip(ts[id(x)], universe)
            assert k not in lab
            lab[k] = x.label or None
    return lab, universe


@pytest.fixture(scope="module")
def con():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    yield c
    c.close()


# ----------------------------------------------------------------------------------------------- tips
def test_471_unique_tips_reconcile(ex, rooted, run1_support):
    order, ts = rooted
    tips = [x.label for x in order if not x.kids]
    assert len(tips) == len(set(tips)) == 471
    assert set(tips) == {r["source_acc"] for r in tsv(REFPKG / "tips.tsv")} == set(ex["tips"]) == run1_support[1]
    assert ex["n_tips"] == 471 and ex["n_nodes"] == len(order) == 941 and ex["n_internal_incl_root"] == 470
    roles = collections.Counter(t["tip_role"] for t in ex["tips"].values())
    assert roles == {"cl0.6_representative": 394, "anchor_characterized": 57, "outgroup_heliorhodopsin": 14,
                     "seed": 4, "boundary_schizorhodopsin": 2}
    assert ex["meta"]["tip_roles"] == dict(sorted(roles.items()))


def test_absent_and_outgroup_tips(ex, con):
    corpus = {r[0]: r[1] for r in con.execute("SELECT source_acc, mrdb_acc FROM source_entry")}
    absent = sorted(t for t, v in ex["tips"].items() if not v["in_corpus"])
    assert absent == ["QBQ84355", "QBQ84358"]
    for t in absent:
        v = ex["tips"][t]
        assert t not in corpus and v["mrdb_acc"] is None and v["tip_role"] == "boundary_schizorhodopsin"
        assert v["func_class"] is None and v["evidence_level"] is None and v["clade_state"] is None
        assert "not in the v2.1.0 corpus" in v["annotation_source"]
    for t, v in ex["tips"].items():
        if v["in_corpus"]:
            assert v["mrdb_acc"] == corpus[t]
    og = sorted(t for t, v in ex["tips"].items() if v["tip_role"] == "outgroup_heliorhodopsin")
    assert len(og) == 14
    for t in og:
        v = ex["tips"][t]
        assert v["in_corpus"] and v["clade_state"] == "outgroup_reference_tip"
        assert v["level1"] is None and v["backbone_group"] is None and v["subclade"] is None


def test_tip_annotations_match_db(ex, con):
    con.row_factory = sqlite3.Row
    vm = {r["source_acc"]: r for r in con.execute("SELECT * FROM source_entry JOIN function_call USING (mrdb_acc) LEFT JOIN taxon USING (taxid)")}
    con.row_factory = None
    annot = {r["source_acc"]: r for r in tsv(REFPKG / "tips_annot.tsv")}
    for t, v in ex["tips"].items():
        a = annot[t]
        assert v["phylum"] == (a["phylum"] or None) and v["func_class_v14"] == (a["func_class_v14"] or None)
        if t in vm:
            for k in ("organism", "protein_name", "tax_domain", "helixC_motif", "func_class", "evidence_level"):
                assert v[k] == vm[t][k], (t, k)


# ----------------------------------------------------------------------------------------------- topology
def test_nodes_align_with_frozen_rooted_preorder(ex, rooted):
    order, ts = rooted
    pre = {id(x): i for i, x in enumerate(order)}
    internal = [x for x in order if x.kids]
    tip_order = {x.label: i for i, x in enumerate(x for x in order if not x.kids)}
    assert len(ex["nodes"]) == len(internal) == 470
    for k, (x, n) in enumerate(zip(internal, ex["nodes"])):
        s = ts[id(x)]
        assert n["internal_index"] == k and n["pre"] == pre[id(x)]
        assert n["parent"] == (None if x.parent is None else pre[id(x.parent)])
        assert n["n_tips"] == len(s) and n["is_root"] == (x.parent is None)
        assert n["first_tip"] == min(s, key=tip_order.get) and n["last_tip"] == max(s, key=tip_order.get)
        assert n["rooted_label"] == (x.label or None)
        assert (n["length"] is None and x.blen is None) or n["length"] == float(x.blen)
    for x in order:
        if not x.kids:
            assert ex["tips"][x.label]["pre"] == pre[id(x)] and ex["tips"][x.label]["length"] == float(x.blen)


def test_every_rooted_bipartition_exists_in_run1(rooted, run1_support):
    order, ts = rooted
    lab, universe = run1_support
    splits = collections.Counter(bip(ts[id(x)], universe) for x in order[1:] if x.kids)
    assert all(k in lab for k in splits)
    # the root's two children are the same unrooted split (outgroup | ingroup); nothing else repeats
    assert sorted(splits.values(), reverse=True)[:2] == [2, 1]
    assert len(lab) == 468 and sum(1 for v in lab.values() if v) == 468


# ----------------------------------------------------------------------------------------------- support
def test_all_support_values_equal_run1_by_bipartition(ex, rooted, run1_support):
    order, ts = rooted
    lab, universe = run1_support
    internal = [x for x in order if x.kids]
    for x, n in zip(internal, ex["nodes"]):
        if x.parent is None:
            assert n["run1_label"] is None and n["sh_alrt"] is None and n["ufboot"] is None
            assert not n["support_displayed"]
            continue
        want = lab[bip(ts[id(x)], universe)]
        sh, uf = (float(v) for v in LABEL_RE.match(want).groups())
        assert n["run1_label"] == want and n["sh_alrt"] == sh and n["ufboot"] == uf
        assert n["label_agrees"] == ((x.label or None) == want)


def label_errors(rooted, run1):
    """[(internal preorder index, n_tips, label, run1 label of the same branch)] where a rooted file is wrong."""
    order = parse(rooted.read_text())
    ts = tipsets(order)
    lab, universe = support_by_split(run1)
    internal = [x for x in order if x.kids]
    return [(i, len(ts[id(x)]), x.label or None, lab[bip(ts[id(x)], universe)]) for i, x in enumerate(internal)
            if x.parent is not None and (x.label or None) != lab[bip(ts[id(x)], universe)]]


def test_every_rooted_label_is_on_its_branch(ex):
    """The check finds the 17 displaced labels of the rooted MR_RT_003 file and none in MR_RT_005."""
    assert label_errors(OLD_REFPKG / "tree/MR_RT_003.rooted.treefile", OLD_REFPKG / "tree/run1.treefile") == DISCREPANCIES
    assert label_errors(TREE, RUN1) == []
    assert ex["meta"]["n_label_disagreements"] == 0
    assert all(n["label_agrees"] for n in ex["nodes"] if not n["is_root"])


def test_support_audit_file_consistent(out, ex):
    sa = json.loads((out / "phylogeny/support_audit.json").read_text())
    assert sa["n_disagree"] == 0
    for a, n in zip(sa["nodes"], ex["nodes"]):
        assert (a["preorder_index"], a["n_tips"], a["first_tip"], a["last_tip"], a["rooted_label"],
                a["iqtree_run1_label"]) == (n["internal_index"], n["n_tips"], n["first_tip"], n["last_tip"],
                                            n["rooted_label"], n["run1_label"])


def test_root_split_shown_once(ex, rooted):
    order, ts = rooted
    root = order[0]
    assert len(root.kids) == 2
    by_pre = {n["pre"]: n for n in ex["nodes"]}
    kids = [by_pre[n["pre"]] for n in ex["nodes"] if n["parent"] == 0]
    og = [k for k in kids if k["n_tips"] == 14]
    ing = [k for k in kids if k["n_tips"] == 457]
    assert len(og) == 1 and len(ing) == 1
    og, ing = og[0], ing[0]
    assert og["root_split_shared"] and ing["root_split_shared"]
    assert og["is_outgroup_root_child"] and not ing["is_outgroup_root_child"]
    assert og["support_displayed"] and not ing["support_displayed"]
    assert og["run1_label"] == ing["run1_label"] == "95.8/100"
    assert ex["root_split"] == {"edge_id": ex["root_split"]["edge_id"], "nodes": sorted([og["pre"], ing["pre"]]),
                                "displayed_on": og["pre"], "run1_label": "95.8/100"}
    assert sum(1 for n in ex["nodes"] if n["root_split_shared"]) == 2
    assert sum(1 for n in ex["nodes"] if n["support_displayed"]) == 468
    between = {v["tip_role"] for v in ex["tips"].values() if og["pre"] < v["pre"] < ing["pre"]}
    assert between == {"outgroup_heliorhodopsin"}


def test_the_sample_placement_lies_on_its_branch_of_this_tree(ex):
    """The edge names of mrdb-identify are those of the explorer: the sample query is placed on the branch of A0A411LJN5."""
    sample = json.loads((REPO / "web/tests/fixtures/identify/verdicts_v2.1.0.json").read_text())
    branch, = next(v for v in sample["verdicts"] if v["query"] == "q_A0ABR6K4I3")["placement_branches"]
    tip = ex["tips"]["A0A411LJN5"]
    assert ex["edge_map"][branch["edge"]] == [tip["pre"]] and tip["mrdb_acc"] == "MRDB001838"


# ----------------------------------------------------------------------------------------------- published clades
def test_published_clades_name_their_successors(clades, con):
    """Every MR_CLD3 clade resolves to the MR_CLD5 clades that hold its records, recomputed from the assignments. A subclade also
    names the level-1 groups that hold its records outside a subclade."""
    p = clades["published"]
    assert (p["tree_id"], p["scheme"]) == ("MR_RT_003", "MR_CLD3") and len(p["clades"]) == 49
    now = {a: (c, s) for a, c, s in con.execute("SELECT mrdb_acc, clade_id, subclade_id FROM clade_assignment WHERE is_current")}
    size = collections.Counter(g for groups in now.values() for g in groups if g)
    for level, column in ((1, "clade_id"), (2, "subclade_id")):
        old = dict(con.execute(f"SELECT mrdb_acc, {column} FROM clade_assignment WHERE tree_id = ? AND model = ?",
                               ("MR_RT_003", "Q_pfam_F_R9")))
        new = {a: c if level == 1 else s or c for a, (c, s) in now.items()}
        for c in (c for c in p["clades"] if c["level"] == level):
            members = [a for a, g in old.items() if g == c["clade_id"]]
            assert c["n_records"] == len(members), c["clade_id"]
            want = collections.Counter(new[a] for a in members if new[a])
            assert {s["clade_id"]: s["n_shared"] for s in c["successors"]} == want, c["clade_id"]
            assert [s["n_shared"] for s in c["successors"]] == sorted(want.values(), reverse=True)
            for s in c["successors"]:
                assert (s["frac_of_published"], s["frac_of_current"]) == (
                    round(s["n_shared"] / len(members), 3), round(s["n_shared"] / size[s["clade_id"]], 3))
    by = {c["clade_id"]: [s["clade_id"] for s in c["successors"]] for c in p["clades"]}
    assert by["MR_CLD3_017"] == ["MR_CLD5_009", "MR_CLD5_007"] and by["MR_CLD3_B02"] == []
    assert by["MR_CLD3_009.01"] == ["MR_CLD5_B01"]
    assert by["MR_CLD3_002.01"] == ["MR_CLD5_002.01", "MR_CLD5_002"] and by["MR_CLD3_003.01"] == ["MR_CLD5_003.01", "MR_CLD5_003"]


# ----------------------------------------------------------------------------------------------- clades
def test_clades_18_plus_2_and_28_subclades_reconcile(clades, ex, rooted, con):
    order, ts = rooted
    lv = clades["level1"]
    assert sorted(x["clade_id"] for x in lv if x["kind"] == "clade") == [f"MR_CLD5_{i:03d}" for i in range(1, 19)]
    assert sorted(x["clade_id"] for x in lv if x["kind"] == "backbone_group") == ["MR_CLD5_B01", "MR_CLD5_B02"]
    assert len(clades["subclades"]) == 28
    ct = collections.defaultdict(set)
    for r in tsv(REFPKG / "clades/MR_CLD5_tips.tsv"):
        ct[r["clade_id"]].add(r["source_acc"])
        if r.get("subclade_id"):
            ct[r["subclade_id"]].add(r["source_acc"])
    sub_tsv = {r["subclade_id"]: r for r in tsv(REFPKG / "clades/MR_CLD5_subclades.tsv")}
    assert set(sub_tsv) | {"MR_CLD5_B01", "MR_CLD5_B02"} >= {s["clade_id"] for s in clades["subclades"]}
    mrca_nodes = collections.defaultdict(list)
    for x in lv + clades["subclades"]:
        node = order[x["mrca_node"]]
        assert ts[id(node)] == ct[x["clade_id"]], x["clade_id"]
        assert len(ct[x["clade_id"]]) == x["n_tips"]
        mrca_nodes[x["mrca_node"]].append(x["clade_id"])
    for n in ex["nodes"]:
        assert sorted(n["clade_mrca"] + n["subclade_mrca"]) == sorted(mrca_nodes.get(n["pre"], []))
    for s in clades["subclades"]:
        assert s["parent_clade_id"] in {x["clade_id"] for x in lv} | {"backbone"} or s["parent_clade_id"]
        if s["clade_id"] in sub_tsv:
            assert s["parent_clade_id"] == sub_tsv[s["clade_id"]]["parent_clade"]
            assert s["n_tips"] == int(sub_tsv[s["clade_id"]]["n_tips"])


def test_subclade_and_clade_support_are_run1(clades, rooted, run1_support):
    order, ts = rooted
    lab, universe = run1_support
    for x in clades["level1"] + clades["subclades"]:
        want = lab[bip(ts[id(order[x["mrca_node"]])], universe)]
        sh, uf = (float(v) for v in want.split("/"))
        sa = x["support_audit"]
        assert sa["iqtree_run1_label"] == want and (sa["iqtree_run1_sh_alrt"], sa["iqtree_run1_ufboot"]) == (sh, uf)
        assert sa["iqtree_run1_meets_support_thresholds"] == (sh >= 80 and uf >= 95)


def test_support_in_every_search(clades, rooted):
    """The support of each clade in run1, run2 and run3, read from the three trees by bipartition; two must pass."""
    order, ts = rooted
    searches = [support_by_split(REFPKG / f"tree/run{i}.treefile") for i in (1, 2, 3)]
    two = []
    for x in clades["level1"] + clades["subclades"]:
        labels = [lab.get(bip(ts[id(order[x["mrca_node"]])], universe)) for lab, universe in searches]
        pairs = [tuple(float(v) for v in l.split("/")) if l else (None, None) for l in labels]
        sa = x["support_audit"]
        assert (sa["sh_alrt_searches"], sa["ufboot_searches"]) == tuple(map(list, zip(*pairs))), x["clade_id"]
        passed = sum(sh is not None and sh >= 80 and uf >= 95 for sh, uf in pairs)
        assert sa["searches_passed"] == passed >= 2 and sa["meets_clade_rule"] is True
        if passed == 2:
            two.append(x["clade_id"])
        if x["level"] == 1:
            assert x["robustness_caveat"] == (passed == 2 or x["consensus_status"] == "mixed")
    assert two == ["MR_CLD5_005", "MR_CLD5_012", "MR_CLD5_014", "MR_CLD5_017", "MR_CLD5_018", "MR_CLD5_B02",
                   "MR_CLD5_007.04"]


def test_function_consensus_is_official_v160(clades, con):
    con.row_factory = sqlite3.Row
    cfc = {r["group_id"]: r for r in con.execute("SELECT * FROM clade_function_consensus")}
    con.row_factory = None
    for x in clades["level1"] + clades["subclades"]:
        f, r = x["function_consensus"], cfc[x["clade_id"]]
        assert (f["clade_function"], f["consensus_status"], f["n_E1"], f["n_records"], f["top_frac"]) == \
            (r["clade_function"], r["consensus_status"], r["n_E1"], r["n_records"], r["top_frac"])


def test_n_e1_counts_counted_e1_records_by_independent_sql(clades, con):
    """clades.json n_E1 = E1 records formally assigned to the group, engineered constructs excluded
    (WEB_DATA_CONTRACT), recomputed from the v2 tables."""
    def counted_e1(cid, level):
        col = "coalesce(a.subclade_id, a.subclade_label)" if level == 2 else "coalesce(a.clade_id, a.clade_label)"
        return con.execute(
            f"SELECT COUNT(*) FROM record r JOIN function_call f USING (mrdb_acc) JOIN clade_assignment a USING (mrdb_acc) "
            f"WHERE a.is_current = 1 AND a.basis <> 'outgroup_tip' AND {col} = ? AND f.evidence_level = 'E1' "
            f"AND r.is_engineered = 0", (cid,)).fetchone()[0]
    got = {x["clade_id"]: x["n_E1"] for x in clades["level1"] + clades["subclades"]}
    for x in clades["level1"] + clades["subclades"]:
        assert x["n_E1"] == counted_e1(x["clade_id"], x["level"]), x["clade_id"]
    assert got["MR_CLD5_010"] == 7 and got["MR_CLD5_010.01"] == 5


def test_e1_anchors_and_representatives(clades, con):
    for x in clades["level1"]:
        want = {r[0] for r in con.execute("SELECT source_acc FROM (SELECT representative_source_acc AS source_acc, clade_id, evidence_level FROM record JOIN clade_assignment USING (mrdb_acc) JOIN function_call USING (mrdb_acc) WHERE is_current) WHERE clade_id = ? AND evidence_level = 'E1'",
                                          (x["clade_id"],))}
        assert {a["source_acc"] for a in x["e1_anchors"]} == want
        # n_E1 counts counted E1 records (engineered constructs excluded); the frozen consensus keeps its original
        # source-entry inputs.
        assert x["n_E1"] == sum(1 for a in x["e1_anchors"] if a["counts_eligible"])
        assert x["function_consensus"]["n_E1"] == con.execute(
            "SELECT n_e1 FROM clade_function_consensus WHERE group_id=?", (x["clade_id"],)).fetchone()[0]
        reps = x["representatives"]
        ref_in_corpus = dict(con.execute(
            "SELECT ct.source_acc, v.mrdb_acc FROM clade_tip ct JOIN source_entry v USING (source_acc) "
            "WHERE ct.clade_id = ? OR ct.subclade_id = ?", (x["clade_id"], x["clade_id"])).fetchall())
        assert len(ref_in_corpus) == x["n_reference_tips_in_corpus"]
        want_records = {a["mrdb_acc"] for a in x["e1_anchors"]} | set(ref_in_corpus.values())
        # One card per record: a record whose E1 representative and reference tip are different source entries
        # appears once.
        assert len({r["mrdb_acc"] for r in reps}) == len(reps), x["clade_id"]
        assert len(reps) == min(12, len(want_records))
        assert len({r["source_acc"] for r in reps}) == len(reps)
        assert reps[:min(12, len(want))] == [dict(a, reason="E1 record assigned to this group")
                                             for a in x["e1_anchors"]][:12]


def test_placement_counts_match_db(clades, ex, con):
    q = lambda sql, *a: dict(con.execute(sql, a).fetchall())
    assert ex["meta"]["placement_status_counts"] == {"assigned": 3592, "distant_assigned": 715,
                                                     "distant_tentative": 8, "outgroup_heliorhodopsin": 365,
                                                     "unassigned": 153}
    for x in clades["level1"] + clades["subclades"]:
        if x["level"] == 1:
            want = q("SELECT clade_call_qc, COUNT(*) FROM clade_assignment WHERE basis = 'placement' AND is_current = 1 "
                     "AND placement_clade_id = ? GROUP BY 1", x["clade_id"])
        else:
            want = q("SELECT subclade_call, COUNT(*) FROM clade_assignment WHERE basis = 'placement' AND is_current = 1 "
                     "AND placement_subclade_id = ? GROUP BY 1", x["clade_id"])
        assert x["placement_counts"]["counts"] == want, x["clade_id"]


# ----------------------------------------------------------------------------------------------- placements
def test_edge_map_matches_db_tree_edge_bipartitions(ex, rooted, con):
    order, ts = rooted
    universe = ts[id(order[0])]
    tip_acc = dict(con.execute("SELECT node_id, tip_accession FROM tree_node WHERE tree_id = 'MR_RT_005' AND kind = 'tip'"))
    edges = con.execute("SELECT edge_id, parent_node, child_node FROM tree_edge WHERE tree_id = 'MR_RT_005'").fetchall()
    kids = collections.defaultdict(list)
    for _, p, c in edges:
        kids[p].append(c)
    memo = {}

    def below(n):
        st = [(n, False)]
        while st:
            x, done = st.pop()
            if x in memo:
                continue
            if x in tip_acc:
                memo[x] = frozenset([tip_acc[x]])
            elif done:
                memo[x] = frozenset().union(*(memo[k] for k in kids[x]))
            else:
                st.append((x, True)); st.extend((k, False) for k in kids[x])
        return memo[n]
    by_split = collections.defaultdict(list)
    for i, x in enumerate(order[1:], 1):
        by_split[bip(ts[id(x)], universe)].append(i)
    assert len(edges) == len(ex["edge_map"]) == 939
    for e, _, c in edges:
        assert ex["edge_map"][e] == sorted(by_split[bip(below(c), universe)])
    shared = [e for e, v in ex["edge_map"].items() if len(v) == 2]
    assert shared == [ex["root_split"]["edge_id"]]
    best = {r[0] for r in con.execute("SELECT best_edge FROM clade_assignment WHERE basis = 'placement' AND is_current = 1")}
    assert best <= set(ex["edge_map"])


def test_placements_are_not_tips(ex, con):
    placed = {r[0] for r in con.execute("SELECT representative_source_acc FROM record JOIN clade_assignment USING (mrdb_acc) WHERE basis = 'placement' AND is_current = 1")}
    assert len(placed) == 4833 and not (placed & set(ex["tips"]))


# ----------------------------------------------------------------------------------------------- files
def test_frozen_copies_byte_identical(out):
    assert (out / "phylogeny/MR_RT_005.rooted.treefile").read_bytes() == TREE.read_bytes()
    assert (out / "phylogeny/run1.treefile").read_bytes() == RUN1.read_bytes()
    assert sha(TREE) == "7b7e52a9d58f89bc93df7619fcbf3bc8773c23ec1bf3db52401817f5b39687c0"


def test_export_manifest_lists_phylogeny_files(out):
    em = json.loads((out / "export_manifest.json").read_text())
    files = {f["path"]: f for f in em["files"]}
    for rel in ("phylogeny/explorer.json", "phylogeny/run1.treefile", "phylogeny/MR_RT_005.rooted.treefile"):
        f = files[f"{REL}/{rel}"]
        assert f["sha256"] == sha(out / rel)
    assert not [f for f in files if "DERIVED" in f]   # the rooted file itself has each branch's own support
    assert em["schema_version"] == "1.6.0"
