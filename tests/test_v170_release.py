"""Release-gate tests for MicroRhodoDB v1.7.0 (genome context + supplementary tree on top of the immutable v1.6.2).

Environment:
    MRDB_DB170     database under test (default releases/v1.7.0/db/microrhododb_v1.7.0.sqlite)
    MRDB_REPO      repository / archive root (default '.')
test_decisions_signed fails while curation/v170 decisions are UNSIGNED (release candidate).
"""
import hashlib
import os
import sqlite3

import pandas as pd
import pytest

REPO = os.path.abspath(os.environ.get("MRDB_REPO", "."))
DB = os.environ.get("MRDB_DB170", os.path.join(REPO, "releases/v1.7.0/db/microrhododb_v1.7.0.sqlite"))
V162 = os.path.join(REPO, "releases/v1.6.2/db/microrhododb_v1.6.2.sqlite")
V162_SHA256 = "7f2bf0c766ffa1f3f2730c493a1bbeca8b50871f6e2a2f462ab6f9c49dc03288"
NEW_OBJECTS = {"genome_occurrence", "species_rhodopsin_profile", "env_scan_parameter", "v_prevalence_phylum",
               "v_record_clade_mr_cld4", "curation_v170_decision"}
UNCHANGED = ("membership", "function_evidence", "record_clade", "protein", "accession_map", "mrdb_accession",
             "publication", "assertion_publication", "characterized_protein")


@pytest.fixture(scope="module")
def con():
    if not os.path.exists(DB):
        pytest.skip(f"v1.7.0 DB not present: {os.path.relpath(DB, REPO)}")
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    yield c
    c.close()


@pytest.fixture(scope="module")
def base():
    if not os.path.exists(V162):
        pytest.skip("v1.6.2 DB not present")
    c = sqlite3.connect(f"file:{V162}?mode=ro", uri=True)
    yield c
    c.close()


def q(con, sql, *a):
    return con.execute(sql, a).fetchall()


def meta(con, key):
    return q(con, "select value from release_metadata where release='1.7.0' and key=?", key)[0][0]


def test_integrity_and_identity(con):
    assert q(con, "PRAGMA integrity_check")[0][0] == "ok"
    assert q(con, "PRAGMA foreign_key_check") == []
    assert meta(con, "version") == "1.7.0" and meta(con, "schema_revision") == "v170.1"
    assert meta(con, "base_release").startswith("1.6.2")


def test_v162_untouched():
    if not os.path.exists(V162):
        pytest.skip("v1.6.2 DB not present")
    assert hashlib.sha256(open(V162, "rb").read()).hexdigest() == V162_SHA256


def test_packages_verified():
    for d in ("envpkg/gtdb_r232", "refpkg/MR_RT_004"):
        for line in open(os.path.join(REPO, d, "SHA256SUMS")):
            want, name = line.split(maxsplit=1)
            assert hashlib.sha256(open(os.path.join(REPO, d, name.strip()), "rb").read()).hexdigest() == want, name


def test_core_tables_unchanged(con, base):
    for t in UNCHANGED:
        assert q(con, f"select * from {t} order by 1, 2") == q(base, f"select * from {t} order by 1, 2"), t
    for v in ("v_master", "v_counted", "v_typeI_member", "v_typeI_candidate", "v_heliorhodopsin"):
        assert q(con, f"select * from {v} order by source_acc") == q(base, f"select * from {v} order by source_acc"), v


def test_canonical_tree_and_current_placements(con, base):
    assert dict(q(con, "select tree_id, status from reference_tree")) == {
        "MR_RT_001": "legacy", "MR_RT_002": "legacy", "MR_RT_003": "canonical_release", "MR_RT_004": "supplementary"}
    cur = "select * from placement where is_current = 1 order by tree_id, source_acc, model_tag"
    assert q(con, cur) == q(base, cur)
    assert q(con, "select count(*) from placement where tree_id = 'MR_RT_004' and is_current != 0")[0][0] == 0
    for t in ("tree_node", "tree_edge", "clade_tip"):
        assert q(con, f"select * from {t} where tree_id != 'MR_RT_004' order by 1, 2") == \
               q(base, f"select * from {t} order by 1, 2"), t


def test_only_decided_cells_changed(con, base):
    d = pd.read_sql("select * from curation_v170_decision", con)
    assert set(d.rule) == {"DOC1", "CLD4N"}
    assert set(d[d.rule == "DOC1"].object_id) == {"MR_RT_003", "MR_CLD3_007"}
    old = dict(q(base, "select tree_id, note from reference_tree"))
    new = dict(q(con, "select tree_id, note from reference_tree"))
    doc = d[(d.rule == "DOC1") & (d.table_name == "reference_tree")].iloc[0]
    assert old["MR_RT_003"] == doc.old_value and new["MR_RT_003"] == doc.new_value
    assert "kpic-smart-gap" in new["MR_RT_003"] and "kpic-gappy" not in new["MR_RT_003"]
    assert {k: v for k, v in old.items() if k != "MR_RT_003"} == {k: v for k, v in new.items() if k not in ("MR_RT_003", "MR_RT_004")}
    # pre-existing clade rows: only the cells named by a decision differ
    ob = pd.read_sql("select * from clade order by clade_id", base).set_index("clade_id")
    nb = pd.read_sql("select * from clade where scheme != 'MR_CLD4' order by clade_id", con).set_index("clade_id")
    assert list(ob.index) == list(nb.index)
    decided = {(r.object_id, r.field) for r in d[d.table_name == "clade"].itertuples()}
    for col in ob.columns:
        a, b = ob[col].astype(object).where(ob[col].notna(), None), nb[col].astype(object).where(nb[col].notna(), None)
        assert {i for i in ob.index if a[i] != b[i]} == {i for i, f in decided if f == col and i in ob.index}, col
    # MR_CLD4 naming fields are set exactly by the CLD4N decisions and are empty otherwise
    c4 = pd.read_sql("select clade_id, name, naming_basis, name_basis_type from clade where scheme = 'MR_CLD4'", con) \
           .set_index("clade_id")
    for field in ("name", "naming_basis", "name_basis_type"):
        want = {r.object_id: r.new_value for r in d[(d.rule == "CLD4N") & (d.field == field)].itertuples()}
        got = {k: v for k, v in c4[field].items() if pd.notna(v) and v != ""}
        assert got == want, field
    assert pd.isna(c4.at["MR_CLD4_004", "name"]) and c4.at["MR_CLD4_004", "naming_basis"]
    assert c4.at["MR_CLD4_019.01", "name"] and c4.at["MR_CLD4_B04", "name"]


def test_decisions_signed(con):
    d = pd.read_sql("select * from curation_v170_decision", con)
    assert (d.decided_by != "UNSIGNED").all(), "curation_v170 decisions are not signed (release candidate)"
    assert (d.decided_at.str.match(r"^\d{4}-\d{2}-\d{2}$")).all()


def test_genome_occurrence_identity(con):
    assert q(con, """select count(*) from genome_occurrence g left join mrdb_accession m using(mrdb_acc)
                     where m.mrdb_acc is null""")[0][0] == 0
    assert q(con, "select count(*), count(distinct mrdb_acc) from genome_occurrence")[0] == (1544, 1504)
    assert q(con, """select count(*) from genome_occurrence g left join species_rhodopsin_profile s
                     on s.genome_accession = g.genome_accession where s.genome_accession is null""")[0][0] == 0
    assert {r[0] for r in q(con, "select distinct match_basis from genome_occurrence")} == {"exact_sequence_sha256"}


def test_species_profile(con):
    assert q(con, "select count(*) from species_rhodopsin_profile")[0][0] == 199923
    assert q(con, "select sum(n_typeI > 0), sum(n_helio > 0), sum(is_high_quality) from species_rhodopsin_profile")[0] == \
           (13147, 7834, 124672)
    assert q(con, "select sum(n_species) from v_prevalence_phylum")[0][0] == 199923


def test_mr_rt_004(con):
    assert q(con, "select n_tips, model from reference_tree where tree_id = 'MR_RT_004'")[0] == (872, "Q.pfam+F+R9")
    assert q(con, "select count(*) from clade where scheme = 'MR_CLD4' and level = 1 and clade_id glob 'MR_CLD4_[0-9][0-9][0-9]'")[0][0] == 27
    bad = q(con, """select count(*) from placement p left join tree_edge e
                    on e.tree_id = p.tree_id and e.edge_id = p.best_edge where p.tree_id = 'MR_RT_004' and e.edge_id is null""")
    assert bad[0][0] == 0
    assert q(con, "select count(*) from placement where tree_id = 'MR_RT_004'")[0][0] == 3 * 4996
    calls = dict(q(con, "select coalesce(mr_cld4_call, ''), count(*) from v_record_clade_mr_cld4 group by 1"))
    assert "" not in calls and sum(calls.values()) == q(con, "select count(*) from accession_map")[0][0]


def test_curation_decider_view(con):
    rows = dict(q(con, "select release, count(*) from v_curation_decision group by 1"))
    assert rows == {"1.6.0": 622, "1.6.1": 107, "1.6.2": 270,
                    "1.7.0": q(con, "select count(*) from curation_v170_decision")[0][0]}


def test_data_dictionary_complete(con):
    objs = {r[0] for r in q(con, "select name from sqlite_master where type in ('table','view') "
                                 "and name not like 'sqlite_%' and name<>'data_dictionary'")}
    dd = {r[0] for r in q(con, "select distinct object_name from data_dictionary")}
    assert objs <= dd and NEW_OBJECTS <= dd
    assert {r[0] for r in q(con, "select distinct release from data_dictionary")} == {"1.7.0"}
