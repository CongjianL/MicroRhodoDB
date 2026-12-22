"""Release checks for v2.2.0 against the immutable v2.1.0 core and audit files (curation/v220/).

Environment: MRDB_DB220 / MRDB_AUDIT220 (the build under test), MRDB_BASE_DB210 / MRDB_BASE_AUDIT210 (published v2.1.0)
and MRDB_LOSSLESS220 (pipeline/v200/reconstruct_v170.py report on the build).
"""

import csv
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest
from Bio import Phylo

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "pipeline" / "v200"))
sys.path.insert(0, str(REPO / "pipeline" / "v220"))
import build_v220  # noqa: E402
import function_calls_v220 as function_calls  # noqa: E402
import function_calls_v210 as v210_calls  # noqa: E402
from compat_v200 import VIEWS  # noqa: E402
from v200_lib import ident, sha256  # noqa: E402

v210 = build_v220.v210
reference_tree = build_v220.reference_tree
ADDED = {"publication", "pdb_structure", "record_architecture_flag", "vocabulary"}   # rows are only added
EDITED = set(build_v220.EDIT_KEYS)   # evidence rows added and edited (evidence_edits_v220_signed.tsv)
CORE_CHANGED = ADDED | EDITED | {"function_call", "record", "clade_function_consensus", "compat_entry_v1",
                                 "build_provenance", "data_dictionary", "release_metadata", "structure", "v_clade_counts",
                                 "v_func_class_counts", "v_record_counts", "v_status_counts"}
AUDIT_CHANGED = {"curation_decision", "value_history", "v170_row_change", "release_metadata", "data_dictionary"}
# The first approved sheet: 17 records, one of them (MRDB003515) without a change.
CALLS_C1 = {"MRDB002277": ("anion_pump", "E1"), "MRDB000326": ("anion_pump", "E1"), "MRDB002279": ("anion_pump", "E4"),
         "MRDB001825": ("anion_pump", "E4"), "MRDB001852": ("anion_pump", "E4"), "MRDB003066": ("anion_pump", "E4"),
         "MRDB003819": ("anion_pump", "E4"), "MRDB004523": ("anion_pump", "E4"), "MRDB002388": ("unresolved", "E5"),
         "MRDB003882": ("unresolved", "E5"), "MRDB003880": ("unresolved", "E5"), "MRDB003324": ("unresolved", "E5"),
         "MRDB004408": ("unresolved", "E5"), "MRDB002737": ("unassigned", "E5"), "MRDB003515": ("unresolved", "E5"),
         "MRDB002882": ("proton_pump", "E1"), "MRDB002830": ("anion_pump", "E2")}
# The second approved sheet: 61 records, by their new call.
BRANCH_RULE = "DTG_DTS_proton_pump_branch"
PUMPS = """000088 000538 000553 001569 001573 002104 002116 002154 002391 002899 003051 003615 003784 003795 003802 003807
    003835 003867 003872 003950 003955 003979 003995 005277""".split()
OUTSIDE = "000142 000426 002075 002076 002896 002897 003070 003984".split()   # same side of the subclade, outside the branch
UNRESOLVED = OUTSIDE + """001166 001167 001539 001837 002146 002147 002395 002795 002892 003700 003718 003722 003781 003782
    003844 003869 003885 003956 000371 000372 001008 000549 002386 002595""".split()
CALLS_C2 = {f"MRDB{n}": call for numbers, call in (
    (PUMPS, ("proton_pump", "E4")), (UNRESOLVED, ("unresolved", "E5")),
    (["000547", "000548"], ("enzyme_rhodopsin", "E1")), (["000151", "000544", "001525"], ("enzyme_rhodopsin", "E3")))
            for n in numbers}
# The third approved sheet (the function review, 2026-12-22): 55 records whose call it sets, one of them (MRDB001825)
# raised from the first sheet's group-rule E4 to E1 (TcaR, row B42).
CALLS_C3 = {"MRDB000007": ("unresolved", "E5"), "MRDB000043": ("proton_pump", "E2"), "MRDB000047": ("sensory", "E1"),
    "MRDB000048": ("anion_pump", "E1"), "MRDB000052": ("anion_pump", "E2"), "MRDB000055": ("proton_pump", "E1"),
    "MRDB000060": ("proton_pump", "E1"), "MRDB000075": ("proton_pump", "E1"),
    "MRDB000076": ("proton_pump", "E1"), "MRDB000268": ("sensory", "E2"),
    "MRDB000325": ("proton_pump_inward", "E1"), "MRDB000329": ("anion_pump", "E1"),
    "MRDB000354": ("enzyme_rhodopsin", "E1"), "MRDB001595": ("proton_pump", "E1"),
    "MRDB001596": ("proton_pump", "E1"), "MRDB001624": ("proton_pump", "E1"), "MRDB001719": ("anion_pump", "E1"),
    "MRDB001724": ("proton_pump", "E1"), "MRDB001781": ("proton_pump", "E1"),
    "MRDB001794": ("proton_pump", "E1"), "MRDB001818": ("proton_pump", "E1"),
    "MRDB001821": ("proton_pump", "E1"), "MRDB001825": ("anion_pump", "E1"), "MRDB001870": ("light_gated_channel", "E1"),
    "MRDB001871": ("light_gated_channel", "E1"), "MRDB001983": ("light_gated_channel", "E1"),
    "MRDB001984": ("light_gated_channel", "E1"), "MRDB001985": ("light_gated_channel", "E1"),
    "MRDB002025": ("proton_pump", "E1"), "MRDB002042": ("proton_pump", "E1"),
    "MRDB002043": ("proton_pump", "E1"), "MRDB002150": ("proton_pump", "E1"),
    "MRDB002151": ("proton_pump", "E1"), "MRDB002658": ("unassigned", "E5"), "MRDB003608": ("unresolved", "E5"),
    "MRDB004208": ("proton_pump", "E1"), "MRDB004210": ("proton_pump", "E2"),
    "MRDB004269": ("light_gated_channel", "E1"), "MRDB004335": ("proton_pump", "E2"),
    "MRDB004357": ("proton_pump", "E1"), "MRDB004438": ("light_gated_channel", "E1"),
    "MRDB004451": ("light_gated_channel", "E1"), "MRDB004453": ("light_gated_channel", "E1"),
    "MRDB004499": ("proton_pump", "E2"), "MRDB004541": ("light_gated_channel", "E2"),
    "MRDB004553": ("light_gated_channel", "E1"), "MRDB004636": ("light_gated_channel", "E1"),
    "MRDB004657": ("proton_pump", "E1"), "MRDB004658": ("proton_pump", "E1"),
    "MRDB004664": ("light_gated_channel", "E1"), "MRDB004666": ("proton_pump", "E1"),
    "MRDB004671": ("sensory", "E3"), "MRDB004722": ("proton_pump", "E1"),
    "MRDB004910": ("photoreceptor_unassigned", "E1"), "MRDB005087": ("photoreceptor_unassigned", "E1")}
# The fourth (2026-12-22): MRDB001089 keeps its v2.1.0 call by the signed motif-mismatch ruling (E2 from CarO declined).
CALLS_C4 = {"MRDB001089": ("unresolved", "E5")}
CALLS = CALLS_C1 | CALLS_C2 | CALLS_C3 | CALLS_C4


def release_path(variable):
    value = os.environ.get(variable)
    if not value:
        pytest.skip(f"Set {variable} to the file under test")
    path = Path(value).resolve()
    assert path.is_file(), path
    return path


def pair(new_variable, old_variable):
    new, old = release_path(new_variable), release_path(old_variable)
    con = sqlite3.connect(new.as_uri() + "?mode=ro", uri=True)
    con.execute("ATTACH DATABASE ? AS old", (old.as_uri() + "?mode=ro",))
    return con


@pytest.fixture(scope="module")
def core():
    with closing(pair("MRDB_DB220", "MRDB_BASE_DB210")) as con:
        yield con


@pytest.fixture(scope="module")
def audit():
    with closing(pair("MRDB_AUDIT220", "MRDB_BASE_AUDIT210")) as con:
        yield con


@pytest.fixture(scope="module")
def decisions():
    return build_v220.read_decisions(build_v220.DECISIONS)


@pytest.fixture(scope="module")
def edits():
    return build_v220.read_edits()


def missing(con, name, a, b):
    """Number of rows of a that b does not have."""
    return con.execute(f"SELECT count(*) FROM (SELECT * FROM {a}.{ident(name)} EXCEPT SELECT * FROM {b}.{ident(name)})"
                       ).fetchone()[0]


def test_inputs_are_the_published_v210_files():
    assert sha256(release_path("MRDB_BASE_DB210")) == build_v220.BASE_CORE_SHA256
    assert sha256(release_path("MRDB_BASE_AUDIT210")) == build_v220.BASE_AUDIT_SHA256


@pytest.mark.parametrize("fixture, changed", [("core", CORE_CHANGED), ("audit", AUDIT_CHANGED)])
def test_only_expected_objects_change(request, fixture, changed):
    con = request.getfixturevalue(fixture)
    assert con.execute("PRAGMA main.integrity_check").fetchall() == [("ok",)]
    assert con.execute("PRAGMA main.foreign_key_check").fetchall() == []
    schemas = [set(con.execute(f"SELECT type, name, sql FROM {db}.sqlite_schema")) for db in ("main", "old")]
    assert schemas[0] == schemas[1]
    names = [n for (n,) in con.execute("SELECT name FROM main.sqlite_schema WHERE type IN ('table', 'view')")]
    assert {n for n in names if missing(con, n, "main", "old") or missing(con, n, "old", "main")} == changed
    if fixture == "core":
        assert all(missing(con, n, "old", "main") == 0 for n in ADDED)


def test_the_decisions_change_exactly_their_cells(core, decisions):
    """Every decision cell holds its value; the other changed cells are calls of records no decision sets, which the
    rules give (test_unsigned_calls_are_those_of_the_rules)."""
    expected = {}
    for d in decisions:
        if (d["table_name"], d["field"]) != v210.FLAG:
            key = (d["mrdb_acc"], d["table_name"], d["field"])
            expected[key] = (expected.get(key, (d["old_value"],))[0], d["new_value"])   # a chain keeps its first old value
    # a chain that ends at its first old value leaves the cell as it was
    expected = {k: (None if old == new else (old, new)) for k, (old, new) in expected.items()}
    found = {}
    for table in ("function_call", "record"):
        for column in [row[1] for row in core.execute(f"PRAGMA main.table_info({ident(table)})")]:
            for acc, old, new in core.execute(f"""
                SELECT mrdb_acc, o.{ident(column)}, n.{ident(column)} FROM main.{ident(table)} n
                JOIN old.{ident(table)} o USING (mrdb_acc) WHERE n.{ident(column)} IS NOT o.{ident(column)}"""):
                found[acc, table, column] = tuple("" if v is None else str(v) for v in (old, new))
    assert {k: found.get(k) for k in expected} == expected
    signed = function_calls.signed_records(decisions)
    follow = {k for k in found.keys() - expected.keys()}
    # the rules set the calls of other records, and the clade function of every record (signed calls keep their call)
    assert all(t == "function_call" and f in v210_calls.FIELDS and (acc not in signed or f == "clade_function")
               for acc, t, f in follow)
    flags = {(d["mrdb_acc"], d["new_value"]) for d in decisions if (d["table_name"], d["field"]) == v210.FLAG}
    assert set(core.execute("SELECT mrdb_acc, flag FROM main.record_architecture_flag EXCEPT "
                            "SELECT mrdb_acc, flag FROM old.record_architecture_flag")) == flags


def test_unsigned_calls_are_those_of_the_rules(core, decisions):
    """A call no decision sets is what the v2.1.0 rules give on the release's E1 records and hits."""
    rows = v210_calls.records(core)
    clades = reference_tree.record_clades(core, reference_tree.TREE_ID, reference_tree.PRIMARY)
    entries = dict(core.execute("SELECT source_acc, mrdb_acc FROM main.source_entry"))
    calls, _ = v210_calls.calls(rows, entries, v210_calls.read_hits(function_calls.HITS), *clades)
    fixed = function_calls.signed_records(decisions) | function_calls.V210_SIGNED_RECORDS | {
        a for a, r in rows.items() if v210_calls.is_signed(r)}
    assert [a for a in rows if a not in fixed and any(calls[a][f] != rows[a][f] for f in v210_calls.CALL)] == []


def test_the_edits_change_exactly_their_cells(core, edits):
    """Each edited evidence row differs from v2.1.0 in exactly the edited cells; rows are removed or added only by a
    row edit, or added from curation/v220/evidence/."""
    evidence = {t: {tuple(r[k] for k in build_v220.EDIT_KEYS[t]) for r in v210.read_tsv(build_v220.EVIDENCE / f"{t}.tsv")}
                for t in build_v220.EDIT_KEYS if (build_v220.EVIDENCE / f"{t}.tsv").exists()}
    for table, keys in build_v220.EDIT_KEYS.items():
        types = v210.declared_types(core, table)
        columns = list(types)
        cells, added, removed = {}, set(), set()
        for e in (e for e in edits if e["table_name"] == table):
            key = tuple(build_v220.parse_key(e).values())
            if e["field"] == build_v220.ROW:
                (added if e["new_value"] == build_v220.PRESENT else removed).add(key)
            else:
                cells[key, e["field"]] = build_v220.stored(e["new_value"], types[e["field"]])
        rows = {s: {tuple(str(r[columns.index(k)]) for k in keys): r
                    for r in core.execute(f"SELECT * FROM {s}.{ident(table)}")} for s in ("main", "old")}
        assert rows["old"].keys() - rows["main"].keys() == removed, table
        assert rows["main"].keys() - rows["old"].keys() == added | evidence.get(table, set()), table
        changed = {(k, c): new[i] for k, new in rows["main"].items() if k in rows["old"]
                   for i, c in enumerate(columns) if new[i] != rows["old"][k][i]}
        assert changed.keys() == cells.keys(), table
        assert all(v210.same(changed[k], v) for k, v in cells.items()), table


def test_the_calls_are_those_of_the_approved_sheets(core, decisions):
    assert (len(CALLS_C1), len(CALLS_C2), len(CALLS_C3), len(CALLS_C4), len(CALLS)) == (17, 61, 55, 1, 133)
    calls = {a: (c, e) for a, c, e in core.execute("SELECT mrdb_acc, func_class, evidence_level FROM main.function_call")}
    assert {a: calls[a] for a in CALLS} == CALLS
    assert {d["mrdb_acc"] for d in decisions if (d["table_name"], d["field"]) != v210.FLAG} == CALLS.keys() - {"MRDB003515"}
    assert core.execute("SELECT is_engineered, wild_type_acc FROM main.record WHERE mrdb_acc = 'MRDB002830'").fetchone() == (
        1, "A0A6P3CW41")


def test_the_group_rule_stays_at_e4_and_within_its_motifs(core):
    rows = core.execute("""
        SELECT f.evidence_level, f.func_class, f.helixc_motif, a.clade_id FROM main.function_call f
        JOIN main.clade_assignment a ON a.mrdb_acc = f.mrdb_acc AND a.is_current = 1 WHERE f.override_rule = ?""",
                        (function_calls.GROUP_RULE,)).fetchall()
    # six records of the first sheet, less TcaR (MRDB001825), which the third raises to E1 on its own assay
    assert len(rows) == 5 and {r[:2] + r[3:] for r in rows} == {("E4", "anion_pump", "MR_CLD5_B01")}
    assert {r[2] for r in rows} == {"TSD", "TSA"}
    # no natural record of the group is left with a proton-pump or channel call
    assert core.execute("""
        SELECT f.mrdb_acc FROM main.function_call f JOIN main.record r USING (mrdb_acc)
        JOIN main.clade_assignment a ON a.mrdb_acc = f.mrdb_acc AND a.is_current = 1
        WHERE a.clade_id = 'MR_CLD5_B01' AND r.is_engineered = 0
          AND f.func_class NOT IN ('anion_pump', 'unresolved')""").fetchall() == []


def test_the_branch_rule_covers_only_the_tested_motifs(core):
    rows = core.execute("""
        SELECT mrdb_acc, func_class, evidence_level, helixc_motif, basis, call_conflict FROM main.function_call
        WHERE override_rule = ?""", (BRANCH_RULE,)).fetchall()
    assert {r[0] for r in rows} == {f"MRDB{n}" for n in PUMPS}
    assert {r[1:4] + r[5:] for r in rows} == {("proton_pump", "E4", m, 1) for m in ("DTG", "DTS")}
    assert all(r[4] == f"curated_rule:{BRANCH_RULE}:{r[3]}" for r in rows)


@pytest.mark.parametrize("run", [1, 2, 3])
def test_the_branch_rule_stops_at_the_branch_of_the_tested_pumps(core, run):
    """The smallest branch with SpaR, PvR and PspR (its near-identical tip MRDB003178) holds the tips of the rule only."""
    accessions = dict(core.execute("SELECT source_acc, mrdb_acc FROM main.source_entry"))
    tree = Phylo.read(REPO / "refpkg" / "MR_RT_005" / "tree" / f"run{run}.treefile", "newick")
    tips = {accessions[t.name]: t for t in tree.get_terminals() if t.name in accessions}
    tree.root_with_outgroup(tips["MRDB002892"])   # a tip of the other branch of the subclade
    branch = tree.common_ancestor([tips[a] for a in ("MRDB001838", "MRDB001575", "MRDB003178")])
    inside = {accessions[t.name] for t in branch.get_terminals()}
    assert {f"MRDB{n}" for n in PUMPS} & tips.keys() == {"MRDB002116", "MRDB003795", "MRDB003867"} <= inside
    assert {f"MRDB{n}" for n in OUTSIDE} & tips.keys() == {"MRDB002075", "MRDB003984"}
    assert not inside & {f"MRDB{n}" for n in UNRESOLVED}


def test_the_branch_rule_covers_every_tested_motif_of_the_branch(core):
    """All records, by their tip or best placement edge: the smallest branch with SpaR, PvR and PspR."""
    parent, node = {}, {}
    for above, below, edge in core.execute("SELECT parent_node, child_node, edge_id FROM main.tree_edge "
                                           "WHERE tree_id = 'MR_RT_005'"):
        parent[below], node[edge] = above, below
    at = {a: node[e] for a, e in core.execute("SELECT mrdb_acc, best_edge FROM main.clade_assignment "
                                              "WHERE is_current = 1 AND best_edge IS NOT NULL")}
    at |= dict(core.execute("SELECT s.mrdb_acc, n.node_id FROM main.tree_node n JOIN main.source_entry s USING (source_acc) "
                            "WHERE n.tree_id = 'MR_RT_005'"))

    def path(acc):
        nodes = [at[acc]]
        while nodes[-1] in parent:
            nodes.append(parent[nodes[-1]])
        return nodes

    spar, pvr, pspr = (path(a) for a in ("MRDB001838", "MRDB001575", "MRDB001251"))
    top = next(n for n in spar if n in pvr and n in pspr)
    calls = {a: rest for a, *rest in core.execute("SELECT mrdb_acc, evidence_level, helixc_motif, func_class "
                                                  "FROM main.function_call")}
    inside = {a for a in at if top in path(a)}
    assert len(inside) == 32 and not inside & {f"MRDB{n}" for n in OUTSIDE}
    assert {a for a in inside if calls[a][0] == "E4"} == {f"MRDB{n}" for n in PUMPS}
    assert {(a, *calls[a]) for a in inside if calls[a][0] not in ("E1", "E2", "E4")} == {("MRDB002595", "E5", "DTT", "unresolved")}
    assert {calls[a][2] for a in inside if calls[a][0] in ("E1", "E2")} == {"proton_pump"}


def test_counts_and_vocabulary(core):
    old, new = (dict(zip(("total", "natural", "engineered"), core.execute(f"SELECT * FROM {s}.v_record_counts").fetchone()))
                for s in ("old", "main"))
    assert new == {"total": 5299, "natural": 5292, "engineered": 7} and old == new | {"natural": 5293, "engineered": 6}
    v210.check_vocabulary(core)


def test_the_clade_function_of_each_record_is_that_of_its_group(core):
    """The subclade's function, or the clade's where the subclade has none; records off the rule are those of v2.1.0."""
    off = {s: {a for (a,) in core.execute(f"""
        SELECT f.mrdb_acc FROM {s}.function_call f JOIN {s}.clade_assignment a ON a.mrdb_acc = f.mrdb_acc AND a.is_current = 1
        LEFT JOIN {s}.clade_function_consensus sub ON sub.level = 'subclade' AND sub.group_id = a.subclade_id
        LEFT JOIN {s}.clade_function_consensus c ON c.level = 'clade' AND c.group_id = a.clade_id
        WHERE f.clade_function IS NOT coalesce(sub.clade_function, c.clade_function)""")} for s in ("old", "main")}
    assert off["main"] == off["old"] == set()


def test_the_inactive_phosphodiesterase_is_a_negative_result(core):
    assert core.execute("SELECT exp_class, e1_eligible, e1_exclusion_reason LIKE 'no_activity_detected%' "
                        "FROM main.characterized_entry WHERE source_acc = 'A0A513ZS48'").fetchall() == [(None, 0, 1)]
    assert core.execute("SELECT value_text FROM main.measurement WHERE source_acc = 'A0A513ZS48'").fetchall() == [
        ("no phosphodiesterase activity detected",)]


def test_new_e1_records_rest_on_a_paper(core):
    new = {a for (a,) in core.execute("SELECT mrdb_acc FROM main.function_call JOIN old.function_call o USING (mrdb_acc) "
                                      "WHERE main.function_call.evidence_level = 'E1' AND o.evidence_level <> 'E1'")}
    c3 = {a for a, (_, level) in CALLS_C3.items() if level == "E1"}
    assert new == {"MRDB002277", "MRDB000326", "MRDB002882", "MRDB000547", "MRDB000548"} | c3
    assert not new & build_v220.check_e1(core) and len(c3) == 44
    papers = core.execute("""
        SELECT s.mrdb_acc, coalesce(p.pmid, p.doi), l.counts_as_support FROM main.measurement_publication l
        JOIN main.measurement m USING (measurement_id) JOIN main.publication p USING (publication_id)
        JOIN main.source_entry s USING (source_acc)
        WHERE (l.measurement_id, l.publication_id) NOT IN (SELECT measurement_id, publication_id FROM old.measurement_publication)
        """).fetchall()
    papers = [p for p in papers if (p[0] in CALLS_C1 or p[0] in CALLS_C2) and p[0] not in CALLS_C3]   # C3 links: test_c3_e1_records_cite_their_papers
    assert set(papers) == {("MRDB002277", 29553064, 1), ("MRDB000326", 33742139, 1), ("MRDB000326", 29553064, 0),
                           ("MRDB002882", "10.1074/jbc.m115.688614", 1)} | {
        (a, pmid, n) for a, n in (("MRDB000547", 1), ("MRDB000548", 1), ("MRDB000549", 0))   # 0: tested without activity
        for pmid in (32426619, 35053236, 40081574)}


def test_the_phosphodiesterase_quotes_fit_their_assay(core):
    """The 2020 paper tested CfRhPDE1 and CfRhPDE4 with cAMP in cells and with cGMP by HPLC; the notes tell which."""
    links = {key: rest for *key, snippet, caveat in core.execute("""
        SELECT measurement_id, publication_id, snippet, caveat FROM main.measurement_publication
        WHERE measurement_id IN (643, 644)""") for key, rest in [(tuple(key), (snippet, caveat))]}
    assert len(links) == 6
    assert "toward cGMP" in links[643, 123][0] and "cAMP" in links[643, 123][1]
    assert "in response to cAMP" in links[644, 123][0] and "no clear activity" in links[644, 123][0]
    assert "1.4" in links[644, 124][1] and "did not detect any light dependence" in links[644, 125][0]
    assert core.execute("SELECT DISTINCT assay_type FROM main.measurement WHERE measurement_id BETWEEN 643 AND 647"
                        ).fetchall() == [("cyclic nucleotide (cGMP/cAMP) hydrolysis assay (dark vs. light)",)]


def test_consensus_counts_the_new_natural_e1_records(core):
    assert missing(core, "clade_function_consensus", "main", "old") == 24
    changed = core.execute("SELECT group_id, n_records, n_e1, clade_function, e1_classes FROM main.clade_function_consensus "
                           "EXCEPT SELECT group_id, n_records, n_e1, clade_function, e1_classes "
                           "FROM old.clade_function_consensus ORDER BY group_id").fetchall()
    assert changed == [
        ("MR_CLD5_003", 70, 11, "light_gated_channel", "light_gated_channel:11"),
        ("MR_CLD5_003.01", 62, 9, "light_gated_channel", "light_gated_channel:9"),
        ("MR_CLD5_004", 113, 5, "enzyme_rhodopsin", "enzyme_rhodopsin:5"),
        ("MR_CLD5_004.01", 84, 1, None, "enzyme_rhodopsin:1"),
        ("MR_CLD5_004.02", 26, 4, "enzyme_rhodopsin", "enzyme_rhodopsin:4"),
        ("MR_CLD5_006", 28, 1, None, "proton_pump:1"), ("MR_CLD5_006.01", 5, 1, None, "proton_pump:1"),
        ("MR_CLD5_007", 678, 4, None, "proton_pump:3;photoreceptor_unassigned:1"),
        ("MR_CLD5_007.04", 585, 3, None, "proton_pump:2;photoreceptor_unassigned:1"),
        ("MR_CLD5_009", 877, 4, "proton_pump", "proton_pump:4"), ("MR_CLD5_009.01", 547, 3, "proton_pump", "proton_pump:3"),
        ("MR_CLD5_010", 193, 9, None, "proton_pump:4;proton_pump_inward:2;anion_pump:2;sensory:1"),
        ("MR_CLD5_010.01", 79, 6, None, "proton_pump:4;anion_pump:2"),   # SlGHR (C3 B09) ends the proton-pump consensus
        ("MR_CLD5_010.02", 106, 3, None, "proton_pump_inward:2;sensory:1"),
        ("MR_CLD5_013", 160, 6, "anion_pump", "anion_pump:6"), ("MR_CLD5_013.01", 156, 6, "anion_pump", "anion_pump:6"),
        ("MR_CLD5_014", 168, 6, "sensory", "sensory:6"), ("MR_CLD5_014.03", 43, 2, "sensory", "sensory:2"),
        ("MR_CLD5_017", 600, 11, "proton_pump", "proton_pump:11"), ("MR_CLD5_017.01", 565, 10, "proton_pump", "proton_pump:10"),
        ("MR_CLD5_018", 702, 25, None, "proton_pump:16;sodium_pump:5;anion_pump:2;proton_pump_inward:1;"
                                       "photoreceptor_unassigned:1"),
        ("MR_CLD5_018.01", 511, 14, "proton_pump", "proton_pump:14"),
        ("MR_CLD5_018.02", 79, 4, None, "proton_pump:2;proton_pump_inward:1;photoreceptor_unassigned:1"),
        ("MR_CLD5_B01", 22, 5, "anion_pump", "anion_pump:5")]


def test_c3_e1_records_cite_their_papers(core):
    """Each E1 record of the third sheet rests on a supporting link to a paper of its row (its rationale names them)."""
    rows = {d["mrdb_acc"]: d["rationale"] for d in build_v220.read_decisions(build_v220.DECISIONS)
            if d["decision_id"].startswith("V220-C3") and d["field"] == "evidence_level" and d["new_value"] == "E1"}
    support = core.execute("""
        SELECT s.mrdb_acc, coalesce(CAST(p.pmid AS TEXT), p.doi) FROM main.measurement_publication l
        JOIN main.measurement m USING (measurement_id) JOIN main.publication p USING (publication_id)
        JOIN main.source_entry s USING (source_acc) JOIN main.characterized_entry c USING (source_acc)
        WHERE l.is_active = 1 AND l.counts_as_support = 1 AND c.e1_eligible = 1""").fetchall()
    cited = {}
    for acc, paper in support:
        cited.setdefault(acc, set()).add(paper)
    assert len(rows) == 44 and all(acc in cited for acc in rows)


def test_e2_hits_are_those_of_the_release(core):
    hits = v210.read_tsv(function_calls.HITS)
    e1 = {a for (a,) in core.execute("SELECT mrdb_acc FROM main.function_call JOIN main.record USING (mrdb_acc) "
                                     "WHERE evidence_level = 'E1' AND is_engineered = 0")}
    assert {h["t"] for h in hits} == e1 == {h["q"] for h in hits if h["q"] == h["t"] and float(h["fident"]) == 1}


def test_compatibility_views_keep_v170(core):
    for view in VIEWS:
        assert missing(core, view, "main", "old") == missing(core, view, "old", "main") == 0, view


def test_metadata_and_provenance(core, audit):
    meta, ameta = (dict(c.execute("SELECT key, value FROM main.release_metadata")) for c in (core, audit))
    assert (meta["version"], meta["schema_revision"], meta["base_release"]) == ("2.2.0", "v210.1", "2.1.0")
    assert meta["base_release_sha256"] == build_v220.BASE_CORE_SHA256
    assert ameta["version"] == "2.2.0" and ameta["base_release_sha256"] == build_v220.BASE_AUDIT_SHA256
    assert ameta["core_sha256"] == sha256(release_path("MRDB_DB220"))
    assert {t for (t,) in core.execute("SELECT table_name FROM main.build_provenance WHERE release = '2.2.0'")} == (
        ADDED - {"vocabulary"} | EDITED | {"vocabulary", "function_call", "record", "clade_function_consensus",
                                          "compat_entry_v1", "release_metadata"})
    for con in (core, audit):
        assert con.execute("SELECT DISTINCT release FROM main.data_dictionary").fetchall() == [("2.2.0",)]
        for name, n in con.execute("SELECT DISTINCT object_name, n_rows FROM main.data_dictionary").fetchall():
            assert con.execute(f"SELECT count(*) FROM main.{ident(name)}").fetchone()[0] == n, name


def test_decisions_are_recorded_in_the_audit(audit, decisions, edits):
    rows = audit.execute("""
        SELECT decision_id, mrdb_acc, table_name, field, old_value, new_value, rule, rationale, decided_by, decided_at,
               approval FROM main.curation_decision WHERE release = '2.2.0' AND decision_id NOT LIKE 'V220-C3-E%'
               ORDER BY decision_id""").fetchall()
    assert rows == sorted(tuple(d[f] for f in v210.FIELDS) for d in decisions)
    rows = audit.execute("""
        SELECT decision_id, mrdb_acc, table_name, object, field, old_value, new_value, rule, rationale, decided_by,
               decided_at, approval FROM main.curation_decision WHERE release = '2.2.0'
               AND decision_id LIKE 'V220-C3-E%' ORDER BY decision_id""").fetchall()
    assert rows == sorted(tuple(e[f] for f in build_v220.EDIT_FIELDS) for e in edits)
    for table in ("curation_decision", "value_history", "v170_row_change"):   # only additions
        assert missing(audit, table, "old", "main") == 0


def test_v170_tables_are_still_reconstructed_exactly():
    with release_path("MRDB_LOSSLESS220").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    assert len(rows) == 100 and [r["object"] for r in rows if r["equal"] != "yes"] == []
