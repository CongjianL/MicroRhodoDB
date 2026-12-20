"""Release checks for v2.1.0 against the immutable v2.0.1 core and audit files (docs/adr/0006, curation/v210/).

Environment: MRDB_DB210 / MRDB_AUDIT210 (the build under test), MRDB_BASE_DB201 / MRDB_BASE_AUDIT201 (published v2.0.1)
and MRDB_LOSSLESS210 (pipeline/v200/reconstruct_v170.py report on the build).
"""

import csv
import os
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "pipeline" / "v200"))
sys.path.insert(0, str(REPO / "pipeline" / "v210"))
import build_v210  # noqa: E402
from compat_v200 import VIEWS  # noqa: E402
from v200_lib import ident, sha256  # noqa: E402

# Tables whose contents may differ from v2.0.1 (record_domain is new); every other table and view must be identical,
# except the two current views built on the changed tables.
TREE_TABLES = {"tree", "tree_node", "tree_edge", "clade", "clade_tip", "clade_assignment", "clade_function_consensus",
               "clade_crosswalk"}
CORE_CHANGED = TREE_TABLES | {"function_call", "v_clade_counts", "v_func_class_counts", "membership", "record_qc", "record_architecture_flag", "compat_entry_v1",
                "status_definition", "vocabulary", "release_metadata", "build_provenance", "data_dictionary",
                "structure", "v_status_counts"}
AUDIT_CHANGED = {"curation_decision", "value_history", "v170_row_change", "release_metadata", "data_dictionary"}
# Objects whose definition changes: clade gains columns, and the views select their tree by model, not by is_current.
SCHEMA_CHANGED = {"clade", "v_master", "v_record_clade_mr_cld4", "v_clade_counts"}
# Record counts by status with the signed decisions (the curation review's expectation).
STATUS_COUNTS = {"typeI_member_core": 2619, "typeI_member_architecture_supported": 373, "typeI_member_curated": 4,
                 "typeI_candidate": 214, "typeI_candidate_architecture_supported": 273,
                 "typeI_candidate_unresolved": 856, "boundary_family": 487, "heliorhodopsin": 353,
                 "decoy_or_rejected": 120}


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
    with closing(pair("MRDB_DB210", "MRDB_BASE_DB201")) as con:
        yield con


@pytest.fixture(scope="module")
def audit():
    with closing(pair("MRDB_AUDIT210", "MRDB_BASE_AUDIT201")) as con:
        yield con


@pytest.fixture(scope="module")
def decisions():
    return build_v210.read_decisions(build_v210.DECISIONS)


def objects(con, schema):
    return dict(con.execute(f"SELECT name, sql FROM {schema}.sqlite_schema WHERE type IN ('table', 'view', 'index')"))


def differences(con, name):
    """Rows that differ in the columns both releases have."""
    columns = ", ".join(ident(c[1]) for c in con.execute(f"PRAGMA old.table_info({ident(name)})"))
    q = "SELECT count(*) FROM (SELECT {1} FROM {2}.{0} EXCEPT SELECT {1} FROM {3}.{0})"
    return sum(con.execute(q.format(ident(name), columns, a, b)).fetchone()[0]
               for a, b in (("main", "old"), ("old", "main")))


def test_inputs_are_the_published_v201_files():
    assert sha256(release_path("MRDB_BASE_DB201")) == build_v210.BASE_CORE_SHA256
    assert sha256(release_path("MRDB_BASE_AUDIT201")) == build_v210.BASE_AUDIT_SHA256


@pytest.mark.parametrize("fixture, changed, added", [("core", CORE_CHANGED, {"record_domain"}),
                                                     ("audit", AUDIT_CHANGED, set())])
def test_only_expected_objects_change(request, fixture, changed, added):
    con = request.getfixturevalue(fixture)
    assert con.execute("PRAGMA main.integrity_check").fetchall() == [("ok",)]
    assert con.execute("PRAGMA main.foreign_key_check").fetchall() == []
    new, old = objects(con, "main"), objects(con, "old")
    assert {name for name in new if name not in old and not name.startswith("sqlite_autoindex")} == added
    redefined = {k for k in old if new[k] != old[k]}
    assert redefined == (SCHEMA_CHANGED if fixture == "core" else set())
    names = [name for (name,) in con.execute("SELECT name FROM main.sqlite_schema WHERE type IN ('table', 'view')")]
    touched = {name for name in names if name not in added and differences(con, name)}
    assert touched <= changed, touched - changed


def test_the_decisions_change_exactly_their_cells(core, decisions):
    """Nothing else changes in these tables, except the function_call fields that follow from the new clades."""
    expected = {(d["mrdb_acc"], d["table_name"], d["field"]): d for d in decisions
                if d["table_name"] != "record_architecture_flag"}
    found = {}
    for table in {d["table_name"] for d in expected.values()}:
        for column in [row[1] for row in core.execute(f"PRAGMA main.table_info({ident(table)})")]:
            for acc, new, old in core.execute(f"""
                SELECT n.mrdb_acc, n.{ident(column)}, o.{ident(column)}
                FROM main.{ident(table)} n JOIN old.{ident(table)} o USING (mrdb_acc)
                WHERE n.{ident(column)} IS NOT o.{ident(column)}
            """):
                found[(acc, table, column)] = (old, new)
    by_clades = {k for k in found.keys() - expected.keys() if k[1] == "function_call" and k[2] in CLADE_FIELDS}
    found = {k: v for k, v in found.items() if k not in by_clades}
    assert found.keys() == expected.keys()
    for key, (old, new) in found.items():
        d = expected[key]
        assert ("" if old is None else str(old)) == d["old_value"] or float(old) == float(d["old_value"]), key
        assert ("" if new is None else str(new)) == d["new_value"] or float(new) == float(d["new_value"]), key
    flags = set(core.execute("SELECT mrdb_acc, flag FROM main.record_architecture_flag EXCEPT "
                             "SELECT mrdb_acc, flag FROM old.record_architecture_flag").fetchall())
    assert flags == {(d["mrdb_acc"], d["new_value"]) for d in decisions
                     if d["table_name"] == "record_architecture_flag"}


def test_status_counts(core):
    assert dict(core.execute("SELECT membership_status, count(*) FROM main.membership GROUP BY 1")) == STATUS_COUNTS


def test_record_domain(core):
    assert core.execute("SELECT count(*), count(DISTINCT mrdb_acc), sum(is_primary), sum(is_call_domain) "
                        "FROM main.record_domain").fetchone() == (5303, 5299, 5299, 5299)
    assert core.execute("SELECT mrdb_acc, domain_index, retinal_site_position FROM main.record_domain "
                        "WHERE is_call_domain AND NOT is_primary").fetchall() == [("MRDB001935", 2, 603)]
    assert core.execute("SELECT mrdb_acc, retinal_site_residue, retinal_site_position FROM main.record_domain "
                        "WHERE site_source = 'curated'").fetchall() == [("MRDB005113", "K", 329)]
    assert core.execute("SELECT count(*) FROM main.record_domain WHERE n_pieces > 1 AND is_primary"
                        ).fetchone() == (55,)
    # Every record the decisions credit with a lysine has one at the retinal site of its call domain.
    lysine = {acc for (acc,) in core.execute("SELECT mrdb_acc FROM main.record_qc WHERE has_retinal_lysine = 1")}
    calls = {acc for (acc,) in core.execute("SELECT mrdb_acc FROM main.record_domain "
                                            "WHERE is_call_domain AND retinal_site_residue = 'K'")}
    assert lysine == calls


CLADE_FIELDS = {"evidence_level", "basis", "e2_ref", "e2_identity", "clade_function", "call_conflict_detail",
                "override_rule"}
REFPKG = REPO / "refpkg" / "MR_RT_005"


def test_every_record_has_one_current_clade_row(core):
    assert core.execute("SELECT tree_id, model, basis, count(*), count(DISTINCT mrdb_acc), count(clade_id) "
                        "FROM main.clade_assignment WHERE is_current = 1 GROUP BY 1, 2, 3").fetchall() == [
        ("MR_RT_005", "Q_pfam_F_I_R8", "outgroup_tip", 14, 14, 0),
        ("MR_RT_005", "Q_pfam_F_I_R8", "placement", 4833, 4833, 3592),
        ("MR_RT_005", "Q_pfam_F_I_R8", "reference_tip", 452, 452, 422)]
    # the rows of the earlier trees are unchanged except is_current
    names = [c[1] for c in core.execute("PRAGMA old.table_info(clade_assignment)") if c[1] != "is_current"]
    assert core.execute(f"""SELECT count(*) FROM (SELECT {', '.join(names)} FROM old.clade_assignment EXCEPT
                            SELECT {', '.join(names)} FROM main.clade_assignment)""").fetchone() == (0,)


def test_record_clades_equal_the_placement_table(core):
    """Read again from the package, without the builder: a clade needs weight >= 0.90 and pendant length <= 1.0."""
    entry = dict(core.execute("SELECT representative_source_acc, mrdb_acc FROM main.record"))
    want = {}
    for r in build_v210.read_tsv(REFPKG / "placement" / "mr_rt_005_placements_all_models.tsv"):
        near = float(r["lwr_weighted_pendant"]) <= 1.0
        usable = [r[f"{g}_id"] if near and float(r[f"{g}_lwr"]) >= 0.90 and r[f"{g}_id"].startswith("MR_CLD5_") else None
                  for g in ("clade", "subclade")]
        if usable[0] is None and (usable[1] or "").startswith("MR_CLD5_B"):   # a backbone group is the clade
            usable = [usable[1], None]
        want[entry[r["source_acc"]], r["model_tag"]] = (*usable, f"E{int(r['best_edge']):04d}", float(r["best_lwr"]))
    got = {(a, m): (c, s, e, w) for a, m, c, s, e, w in core.execute("""
        SELECT mrdb_acc, model, clade_id, subclade_id, best_edge, best_lwr FROM main.clade_assignment
        WHERE tree_id = 'MR_RT_005' AND basis = 'placement'""")}
    assert len(got) == 3 * 4833 and got == want


def test_the_package_tables_follow_from_its_trees(core):
    """Support of every MR_RT_005 branch, read from run1 by bipartition, and the clades from the three searches."""
    ete3 = pytest.importorskip("ete3")
    trees = [ete3.Tree(str(REFPKG / "tree" / f"run{i}.treefile"), format=1) for i in (1, 2, 3)]
    every = frozenset(trees[0].get_leaf_names())

    def split(tips):
        return min(frozenset(tips), every - frozenset(tips), key=lambda x: (len(x), sorted(x)))

    support = []
    for t in trees:
        support.append({split(n.get_leaf_names()): tuple(map(float, n.name.split("/"))) for n in t.traverse()
                        if not n.is_leaf() and "/" in n.name})
    children = {}
    for parent, child in core.execute("SELECT parent_node, child_node FROM main.tree_edge WHERE tree_id = 'MR_RT_005'"):
        children.setdefault(parent, []).append(child)
    tip = dict(core.execute("SELECT node_id, tip_accession FROM main.tree_node WHERE tree_id = 'MR_RT_005'"))

    def below(node):
        return [x for c in children[node] for x in below(c)] if node in children else [tip[node]]

    nodes = core.execute("SELECT node_id, sh_alrt, ufboot FROM main.tree_node WHERE tree_id = 'MR_RT_005' "
                         "AND kind = 'internal' AND ufboot IS NOT NULL").fetchall()
    assert len(nodes) == 468 and {split(below(n)): (a, u) for n, a, u in nodes} == support[0]
    tips = {}
    for acc, clade, subclade in core.execute("SELECT source_acc, clade_id, subclade_id FROM main.clade_tip "
                                             "WHERE tree_id = 'MR_RT_005'"):
        for group in (clade, subclade):
            tips.setdefault(group, set()).add(acc)
    for group, passed, ufb, alrt in core.execute("SELECT clade_id, searches_passed, ufboot_searches, sh_alrt_searches "
                                                 "FROM main.clade WHERE scheme = 'MR_CLD5'"):
        found = [s.get(split(tips[group])) for s in support]
        assert sum(v is not None and v[1] >= 95 and v[0] >= 80 for v in found) == passed >= 2, group
        for text, i in ((alrt, 0), (ufb, 1)):
            assert [None if x == "-" else float(x) for x in text.split("/")] == [v and v[i] for v in found], group


def test_clades_of_the_release(core):
    names = {r["clade_id"]: r["name"] for r in build_v210.read_tsv(REPO / "curation/v210/clade_names_v210.tsv")}
    assert dict(core.execute("SELECT clade_id, name FROM main.clade WHERE scheme = 'MR_CLD5' AND level = 1")) == names
    assert core.execute("SELECT level, parent_label, count(*), min(searches_passed) FROM main.clade "
                        "WHERE scheme = 'MR_CLD5' GROUP BY 1, 2").fetchall() == [
        (1, None, 18, 2), (1, "backbone", 2, 2), (2, None, 28, 2)]
    assert core.execute("SELECT tree_id, role FROM main.tree ORDER BY 1").fetchall() == [
        ("MR_RT_003", "superseded"), ("MR_RT_004", "supplementary"), ("MR_RT_005", "canonical_release")]
    # Consensus counts are those of the current calls (engineered constructs do not vote).
    assert core.execute("""
        SELECT c.group_id FROM main.clade_function_consensus c LEFT JOIN (
            SELECT g, count(*) AS n, sum(f.evidence_level = 'E1' AND r.is_engineered = 0) AS e1 FROM (
                SELECT mrdb_acc, clade_id AS g FROM main.clade_assignment WHERE is_current = 1
                UNION ALL SELECT mrdb_acc, subclade_id FROM main.clade_assignment WHERE is_current = 1)
            JOIN main.function_call f USING (mrdb_acc) JOIN main.record r USING (mrdb_acc) GROUP BY g
        ) x ON x.g = c.group_id
        WHERE c.group_id LIKE 'MR_CLD5%' AND (x.n IS NOT c.n_records OR x.e1 IS NOT c.n_e1)""").fetchall() == []


def test_clade_function_follows_the_documented_rule(core):
    """The subclade's function if it has one, else the clade's, for every record."""
    assert core.execute("""
        SELECT f.mrdb_acc FROM main.function_call f JOIN main.clade_assignment a ON a.mrdb_acc = f.mrdb_acc AND a.is_current = 1
        LEFT JOIN main.clade_function_consensus s ON s.group_id = a.subclade_id
        LEFT JOIN main.clade_function_consensus c ON c.group_id = a.clade_id
        WHERE f.clade_function IS NOT coalesce(s.clade_function, c.clade_function)""").fetchall() == []
    assert core.execute("SELECT count(*) FROM main.function_call WHERE override_rule IS NOT NULL "
                        "AND evidence_level IN ('E1', 'E2', 'E3')").fetchone() == (0,)


def test_e2_hits_are_those_of_the_release(core):
    """The frozen hits name the E1 records that transfer now, each with its own full-length hit."""
    hits = build_v210.read_tsv(REPO / "curation" / "v210" / "e2_hits_v210.tsv")
    e1 = {a for (a,) in core.execute("SELECT mrdb_acc FROM main.function_call JOIN main.record USING (mrdb_acc) "
                                     "WHERE evidence_level = 'E1' AND is_engineered = 0")}
    assert {h["t"] for h in hits} == e1 == {h["q"] for h in hits if h["q"] == h["t"] and float(h["fident"]) == 1}


def test_function_calls_on_the_new_clades(core):
    changed = core.execute("""
        SELECT n.mrdb_acc, o.evidence_level || n.evidence_level, a.clade_id FROM main.function_call n
        JOIN old.function_call o USING (mrdb_acc) JOIN main.clade_assignment a ON a.mrdb_acc = n.mrdb_acc AND a.is_current = 1
        WHERE (n.evidence_level, n.func_class) <> (o.evidence_level, o.func_class)""").fetchall()
    assert {a for a, c, _ in changed if c == "E4E2"} == {"MRDB003836", "MRDB003960"}   # 97% to B1YFV8
    # five records whose published clade function was missing; the rest follow from the new clades
    corrected = {"MRDB001338", "MRDB002786", "MRDB003518", "MRDB003572", "MRDB003582"}
    assert {a for a, c, clade in changed if clade != "MR_CLD5_017"} == corrected
    assert sorted(c for a, c, _ in changed if a not in corrected) == ["E4E2"] * 2 + ["E4E3"] * 10
    assert {c for a, c, _ in changed if a in corrected} == {"E4E3"}
    assert core.execute("SELECT count(*) FROM main.function_call n JOIN old.function_call o USING (mrdb_acc) "
                        "WHERE n.func_class <> o.func_class").fetchone() == (0,)
    # E2 and E3 rest on the current clade; signed rulings and curated rules keep their calls
    assert core.execute("""
        SELECT f.mrdb_acc FROM main.function_call f JOIN main.clade_assignment a ON a.mrdb_acc = f.mrdb_acc AND a.is_current = 1
        LEFT JOIN main.source_entry s ON s.source_acc = f.e2_ref
        LEFT JOIN main.clade_assignment b ON b.mrdb_acc = s.mrdb_acc AND b.is_current = 1
        WHERE (f.evidence_level = 'E2' AND a.clade_id IS NOT b.clade_id)
           OR (f.evidence_level = 'E3' AND f.basis IS NOT 'motif+phylogeny:' || a.clade_id)""").fetchall() == []
    assert core.execute("SELECT count(*) FROM main.function_call WHERE basis LIKE '%MR_CLD3%'").fetchone() == (0,)


def test_crosswalk_from_the_published_clades(core):
    rows = core.execute("""
        SELECT x.clade_id, x.other_id, x.n_shared, x.frac_of_mr_cld3, n.r FROM main.clade_crosswalk x JOIN (
            SELECT o.clade_id AS c, n.clade_id AS d, count(*) AS r FROM old.clade_assignment o
            JOIN main.clade_assignment n ON n.mrdb_acc = o.mrdb_acc AND n.is_current = 1
            WHERE o.is_current = 1 GROUP BY 1, 2) n ON (n.c, n.d) = (x.clade_id, x.other_id)
        WHERE x.scheme = 'MR_CLD5' AND x.level = 'clade'""").fetchall()
    assert len(rows) == 20 and all(shared == r for _, _, shared, _, r in rows)
    split = {old: {d for c, d, *_ in rows if c == old} for old in ("MR_CLD3_009", "MR_CLD3_017")}
    assert split == {"MR_CLD3_009": {"MR_CLD5_010", "MR_CLD5_B01"}, "MR_CLD3_017": {"MR_CLD5_007", "MR_CLD5_009"}}
    assert len({c for c, *_ in rows}) == 18 and len({d for _, d, *_ in rows}) == 20
    for level, column in (("clade", "clade_id"), ("subclade", "subclade_id")):
        groups = [dict(core.execute(f"SELECT mrdb_acc, {column} FROM {db}.clade_assignment WHERE is_current = 1"))
                  for db in ("old", "main")]
        sizes = [Counter(g.values()) for g in groups]
        shared = Counter((groups[0][a], groups[1][a]) for a in groups[0] if groups[0][a] and groups[1][a])
        assert {(c, d): (n, f, g) for c, d, n, f, g in core.execute(
            "SELECT clade_id, other_id, n_shared, frac_of_mr_cld3, frac_of_other FROM main.clade_crosswalk "
            "WHERE scheme = 'MR_CLD5' AND level = ?", (level,))} == {
            (c, d): (n, round(n / sizes[0][c], 3), round(n / sizes[1][d], 3)) for (c, d), n in shared.items()}


def test_compatibility_views_keep_v170(core):
    for view in VIEWS:
        assert differences(core, view) == 0, view


def test_vocabulary_and_definitions(core):
    rows = {(r["table_name"], r["column_name"], r["value"]) for r in build_v210.read_tsv(build_v210.DEFINITIONS)
            if r["kind"] == "vocabulary"}
    assert rows <= set(core.execute("SELECT table_name, column_name, value FROM main.vocabulary").fetchall())
    definition = dict(core.execute("SELECT status, definition FROM main.status_definition"))
    assert "heliorhodopsin_retinal_site_lacking_homolog" in definition["boundary_family"]
    assert "retinal lysine" in definition["decoy_or_rejected"]


def test_metadata_and_provenance(core, audit):
    meta = dict(core.execute("SELECT key, value FROM main.release_metadata"))
    assert meta["version"] == "2.1.0" and meta["schema_revision"] == "v210.1"
    assert (meta["base_release"], meta["base_release_sha256"]) == ("2.0.1", build_v210.BASE_CORE_SHA256)
    ameta = dict(audit.execute("SELECT key, value FROM main.release_metadata"))
    assert ameta["version"] == "2.1.0" and ameta["base_release_sha256"] == build_v210.BASE_AUDIT_SHA256
    assert ameta["core_sha256"] == sha256(release_path("MRDB_DB210"))
    assert {t for (t,) in core.execute("SELECT table_name FROM main.build_provenance WHERE release = '2.1.0'")} == {
        "compat_entry_v1", "function_call", "membership", "record_architecture_flag", "record_domain", "record_qc",
        "release_metadata", "status_definition", "vocabulary"} | TREE_TABLES
    for con in (core, audit):
        assert con.execute("SELECT DISTINCT release FROM main.data_dictionary").fetchall() == [("2.1.0",)]
        for name, n in con.execute("SELECT DISTINCT object_name, n_rows FROM main.data_dictionary "
                                   "WHERE object_name <> 'data_dictionary'").fetchall():
            assert con.execute(f"SELECT count(*) FROM main.{ident(name)}").fetchone()[0] == n, name
            assert con.execute("SELECT column_name FROM main.data_dictionary WHERE object_name = ? ORDER BY ordinal",
                               (name,)).fetchall() == [(c[1],) for c in con.execute(
                                   f"PRAGMA main.table_info({ident(name)})")], name


def test_decisions_are_recorded_in_the_audit(audit, decisions):
    rows = audit.execute("""
        SELECT decision_id, mrdb_acc, table_name, field, old_value, new_value, rule, rationale, decided_by,
               decided_at, approval
        FROM main.curation_decision WHERE release = '2.1.0' ORDER BY decision_id
    """).fetchall()
    assert rows == sorted(tuple(d[f] for f in build_v210.FIELDS) for d in decisions)
    assert audit.execute("SELECT count(*) FROM main.curation_decision WHERE release <> '2.1.0'").fetchone() == \
        audit.execute("SELECT count(*) FROM old.curation_decision").fetchone()
    for table in ("value_history", "v170_row_change"):   # only additions
        assert audit.execute(f"SELECT count(*) FROM (SELECT * FROM old.{table} EXCEPT SELECT * FROM main.{table})"
                             ).fetchone() == (0,)


def test_v170_tables_are_still_reconstructed_exactly():
    report = release_path("MRDB_LOSSLESS210")
    with report.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    assert len(rows) == 100
    assert all(row["equal"] == "yes" for row in rows), [row["object"] for row in rows if row["equal"] != "yes"]


# ------------------------------------------------------------------------- builder rules (no release files needed)

def test_decisions_must_be_signed_and_distinct(tmp_path):
    rows = list(csv.DictReader(build_v210.DECISIONS.open(encoding="utf-8", newline=""), delimiter="\t"))

    def write(edit):
        path = tmp_path / "d.tsv"
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, build_v210.FIELDS, delimiter="\t", lineterminator="\n")
            w.writeheader()
            w.writerows(edit([dict(r) for r in rows[:3]]))
        return path

    assert len(build_v210.read_decisions(write(lambda r: r))) == 3
    with pytest.raises(ValueError, match="not signed"):
        build_v210.read_decisions(write(lambda r: [{**r[0], "decided_by": "UNSIGNED"}, *r[1:]]))
    with pytest.raises(ValueError, match="duplicate decision_id"):
        build_v210.read_decisions(write(lambda r: [r[0], {**r[1], "decision_id": r[0]["decision_id"]}]))
    with pytest.raises(ValueError, match="same cell"):
        build_v210.read_decisions(write(lambda r: [r[0], {**r[0], "decision_id": "X"}]))


def test_values_are_typed_by_the_column():
    assert build_v210.typed("", "TEXT") is None and build_v210.typed("0.8701", "REAL") == 0.8701
    assert build_v210.typed("1", "INTEGER") == 1 and build_v210.typed("K", "TEXT") == "K"


def test_a_decision_on_a_changed_value_is_refused():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE membership (mrdb_acc TEXT PRIMARY KEY, membership_score REAL, status_reason TEXT)")
    con.execute("INSERT INTO membership VALUES ('M1', 0.62, NULL)")
    decision = {"decision_id": "X1", "mrdb_acc": "M1", "table_name": "membership", "field": "membership_score",
                "old_value": "0.6201", "new_value": "0.8701"}
    with pytest.raises(ValueError, match="expected '0.6201'"):
        build_v210.apply_decisions(con, [decision], print)
    build_v210.apply_decisions(con, [{**decision, "old_value": "0.62"},
                                     {**decision, "decision_id": "X2", "field": "status_reason", "old_value": "",
                                      "new_value": "TANDEM"}], lambda *_: None)
    assert con.execute("SELECT membership_score, status_reason FROM membership").fetchone() == (0.8701, "TANDEM")
