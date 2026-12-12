"""Release checks for the v2.0.0 core and its immutable v1.7.0 input."""

import hashlib
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
BUILDER = REPO / "pipeline" / "v200" / "build_core_v200.py"
sys.path.insert(0, str(BUILDER.parent))
from build_core_v200 import CONTROLLED  # noqa: E402


def release_path(variable):
    value = os.environ.get(variable)
    if not value:
        pytest.skip(f"Set {variable} to the SQLite file under test")
    path = Path(value).resolve()
    assert path.is_file(), path
    return path


@pytest.fixture(scope="module")
def base():
    return release_path("MRDB_DB170")


@pytest.fixture(scope="module")
def core(base):
    path = release_path("MRDB_DB200")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as con:
        con.execute("ATTACH DATABASE ? AS base", (base.as_uri() + "?mode=ro",))
        yield con


def assert_rows(core, actual, expected):
    actual_rows = Counter(core.execute(actual))
    expected_rows = Counter(core.execute(expected))
    assert actual_rows == expected_rows, (
        f"Unexpected rows: {list((actual_rows - expected_rows).items())[:5]}; "
        f"missing rows: {list((expected_rows - actual_rows).items())[:5]}"
    )


def test_strict_schema_and_controlled_values(core):
    assert core.execute("PRAGMA main.integrity_check").fetchall() == [("ok",)]
    assert core.execute("PRAGMA main.foreign_key_check").fetchall() == []
    tables = {name: strict for _, name, kind, _, _, strict in core.execute("PRAGMA main.table_list")
              if kind == "table" and not name.startswith("sqlite_")}
    assert tables
    controlled = {table: set(columns.split()) for table, columns in CONTROLLED.items()}
    controlled["retinal_pocket_summary"] = {"has_afdb_model"}
    controlled["structure"].update(("has_experimental_structure", "rep_has_retinal"))
    controlled["data_dictionary"] = {"object_type", "definition_scope"}
    for table, strict in tables.items():
        assert strict == 1, table
        columns = core.execute(f"PRAGMA main.table_info({table})").fetchall()
        assert any(column[-1] for column in columns), table
        assert all(re.fullmatch(r"[a-z][a-z0-9_]*", column[1]) for column in columns), table
        ddl = core.execute("SELECT sql FROM main.sqlite_schema WHERE name = ?", (table,)).fetchone()[0]
        for column in re.findall(r"CHECK \((\w+) IN \(0, 1\)\)", ddl):
            assert (column, "INTEGER") in [(row[1], row[2]) for row in columns]
            controlled.setdefault(table, set()).add(column)
    for table, columns in controlled.items():
        for column in columns:
            missing = core.execute(f"""
                SELECT DISTINCT CAST({column} AS TEXT) FROM main.{table} WHERE {column} IS NOT NULL
                EXCEPT SELECT value FROM main.vocabulary WHERE table_name = ? AND column_name = ?
            """, (table, column)).fetchall()
            assert not missing, (table, column, missing)
    for table, target, column, key in (
        ("membership", "status_definition", "membership_status", "status"),
        ("function_call", "func_class_definition", "func_class", "func_class"),
        ("function_call", "evidence_level_definition", "evidence_level", "evidence_level"),
    ):
        declared = core.execute(f"PRAGMA main.foreign_key_list({table})").fetchall()
        assert (target, column) in {(row[2], row[3]) for row in declared}
        assert core.execute(f"SELECT {column} FROM main.{table} EXCEPT SELECT {key} FROM main.{target}").fetchall() == []
    assert {x for (x,) in core.execute("SELECT evidence_level FROM main.evidence_level_definition")} == {
        "E1", "E2", "E3", "E4", "E5"
    }
    assert_rows(core, "SELECT table_name FROM build_provenance WHERE release = '2.0.0'",
                "SELECT name FROM main.sqlite_schema WHERE type = 'table'")
    assert core.execute("SELECT DISTINCT release FROM build_provenance").fetchall() == [("2.0.0",)]


def test_records_and_source_entries(core, base):
    assert core.execute("""
        SELECT count(*), sum(is_engineered = 0), sum(is_engineered) FROM main.record
    """).fetchone() == (5299, 5293, 6)
    assert core.execute("""
        SELECT count(*), sum(is_engineered = 0), sum(is_engineered)
        FROM main.source_entry JOIN main.record USING (mrdb_acc)
    """).fetchone() == (5466, 5460, 6)
    assert core.execute("SELECT * FROM main.v_record_counts").fetchall() == [(5299, 5293, 6, 5466, 5460, 6)]
    assert_rows(core, "SELECT clade_id, n_tips FROM main.v_clade_counts", "SELECT clade_id, n_tips FROM base.clade")
    for view in ("v_status_counts", "v_func_class_counts"):
        assert core.execute(f"SELECT sum(n_records), sum(n_records_incl_engineered) FROM {view}").fetchone() == (5293, 5299)
    assert_rows(core, "SELECT source_acc, mrdb_acc FROM main.source_entry",
                "SELECT source_acc, mrdb_acc FROM base.protein")
    metadata = dict(core.execute("SELECT key, value FROM main.release_metadata"))
    assert (metadata["version"], metadata["schema_revision"], metadata["base_release"]) == ("2.0.0", "v200.1", "1.7.0")
    with base.open("rb") as stream:
        assert metadata["base_release_sha256"] == hashlib.file_digest(stream, "sha256").hexdigest()
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", metadata["release_date"])


def test_record_level_value_rule(core):
    assert_rows(core, "SELECT * FROM main.record", """
        SELECT m.mrdb_acc, m.sequence_sha256, p.sequence, p.length, m.representative_source_acc,
               m.first_release, f.is_engineered, f.wild_type_acc
        FROM base.mrdb_accession m JOIN base.protein p ON p.source_acc = m.representative_source_acc
        JOIN base.function_evidence f USING (source_acc)
    """)
    for table, base_table, columns in (
        ("membership", "membership", """
            membership_status boundary_subtype status_reason membership_score architecture_class arch_route
            retinal_site_residue covers_TM7 nearest_fulllength_homolog homolog_identity provisional_inference
        """),
        ("record_qc", "qc_feature", "hmm_cov has_retinal_lysine complete_core arch_primary"),
        ("record_architecture_flag", "protein_architecture_flag", "flag"),
        ("novel_family_flag", "novel_family_flag", "novel_family_hit family_evalue family_bits pf01036_bits"),
    ):
        projection = ", ".join(columns.split())
        assert_rows(core, f"SELECT mrdb_acc, {projection} FROM main.{table}", f"""
            SELECT r.mrdb_acc, {projection} FROM base.mrdb_accession r
            JOIN base.{base_table} b ON b.source_acc = r.representative_source_acc
        """)
    for level in ("std_90", "intermediate", "backbone"):
        assert_rows(core, f"SELECT mrdb_acc, cluster_id, is_representative FROM main.cluster_membership WHERE level = '{level}'", f"""
            SELECT r.mrdb_acc, d.{level}_cluster, d.{level}_is_rep FROM base.mrdb_accession r
            JOIN base.redundancy d ON d.source_acc = r.representative_source_acc
        """)
    assert_rows(core, "SELECT * FROM main.residue_feature", """
        SELECT r.mrdb_acc, 'BR', p.br_position, p.residue, p.seq_position, p.pf01036_match_state
        FROM base.mrdb_accession r JOIN base.retinal_pocket p ON p.source_acc = r.representative_source_acc
    """)
    assert_rows(core, "SELECT * FROM main.predicted_structure", """
        SELECT r.mrdb_acc, p.method, p.mean_plddt, p.pdb_file, p.note, p.subfamily
        FROM base.mrdb_accession r JOIN base.predicted_structure p ON p.source_acc = r.representative_source_acc
    """)
    assert_rows(core, "SELECT * FROM main.function_call", """
        WITH entries AS (
            SELECT p.mrdb_acc, f.* FROM base.protein p JOIN base.function_evidence f USING (source_acc)
        ), selected AS (
            SELECT m.mrdb_acc, m.representative_source_acc,
                   CASE WHEN rep.evidence_level = 'E2'
                        THEN coalesce((SELECT min(e.source_acc) FROM entries e
                                       WHERE e.mrdb_acc = m.mrdb_acc AND e.evidence_level = 'E1'), rep.source_acc)
                        ELSE rep.source_acc END AS evidence_source
            FROM base.mrdb_accession m JOIN entries rep ON rep.source_acc = m.representative_source_acc
        )
        SELECT s.mrdb_acc, r.func_class, e.evidence_level, e.basis, r.helixC_motif, r.motif_class, e.exp_class,
               e.e2_ref, e.e2_identity, r.clade_function, r.override_rule, r.call_conflict, r.call_conflict_exact,
               r.call_conflict_detail
        FROM selected s JOIN entries r ON r.source_acc = s.representative_source_acc
        JOIN entries e ON e.source_acc = s.evidence_source
    """)
    assert core.execute("""
        SELECT count(*) FROM (
            SELECT p.mrdb_acc FROM base.protein p JOIN base.function_evidence f USING (source_acc)
            GROUP BY p.mrdb_acc HAVING min(f.evidence_level) = 'E1' AND max(f.evidence_level) = 'E2'
        )
    """).fetchone() == (9,)
    assert core.execute("""
        SELECT count(*) FROM main.function_call c JOIN main.source_entry s USING (mrdb_acc)
        JOIN base.function_evidence e USING (source_acc) WHERE c.evidence_level = 'E1' AND e.evidence_level = 'E2'
    """).fetchone() == (9,)
    # Seven mixed records already have an E1 representative in the published accession registry.
    assert core.execute("""
        SELECT r.mrdb_acc FROM main.function_call c JOIN main.record r USING (mrdb_acc)
        JOIN base.function_evidence e ON e.source_acc = r.representative_source_acc
        WHERE c.evidence_level <> e.evidence_level ORDER BY r.mrdb_acc
    """).fetchall() == [("MRDB001659",), ("MRDB001838",)]
    assert_rows(core, """
        SELECT mrdb_acc, basis, coalesce(clade_id, clade_label), coalesce(subclade_id, subclade_label),
               clade_lwr, clade_call, placement_qc_flag
        FROM main.clade_assignment
        WHERE tree_id = 'MR_RT_003' AND is_current = 1 AND basis <> 'outgroup_tip'
    """, """
        SELECT r.mrdb_acc, c.source, c.clade_id, c.subclade_id, c.clade_lwr, c.clade_call, c.placement_qc_flag
        FROM base.mrdb_accession r JOIN base.record_clade c ON c.source_acc = r.representative_source_acc
    """)
    assert_rows(core, """
        SELECT mrdb_acc, tree_id, model, coalesce(placement_clade_id, placement_clade_label),
               placement_subclade_id, subclade_lwr, best_edge, best_lwr, best_pendant, n_credible95,
               lwr_weighted_pendant, subclade_call, placement_qc, clade_call_qc, is_current
        FROM main.clade_assignment WHERE best_edge IS NOT NULL
    """, """
        SELECT r.mrdb_acc, p.tree_id, p.model_tag, p.clade_id, p.subclade_id,
               p.subclade_lwr, p.best_edge, p.best_lwr, p.best_pendant, p.n_credible95, p.lwr_weighted_pendant,
               p.subclade_call, p.placement_qc, p.clade_call_qc, p.is_current
        FROM base.mrdb_accession r JOIN base.placement p ON p.source_acc = r.representative_source_acc
        WHERE p.tree_id IN ('MR_RT_003', 'MR_RT_004') AND p.best_edge IS NOT NULL
    """)


@pytest.mark.parametrize("view", ["structure", "retinal_pocket_summary", "v_prevalence_phylum"])
def test_derived_views_equal_v170(core, view):
    before = [row[1].lower() for row in core.execute(f"PRAGMA base.table_info({view})")]
    after = [row[1] for row in core.execute(f"PRAGMA main.table_info({view})")]
    assert after == before
    assert_rows(core, f"SELECT * FROM main.{view}", f"SELECT * FROM base.{view}")


def test_data_dictionary(core):
    expected = {}
    for name, kind in core.execute("SELECT name, type FROM main.sqlite_schema WHERE type IN ('table', 'view')"):
        n = core.execute(f"SELECT count(*) FROM main.{name}").fetchone()[0]
        for cid, column, dtype, _, _, pk in core.execute(f"PRAGMA main.table_info({name})"):
            expected[(name, column)] = (kind, n, cid + 1, dtype, int(pk > 0))
    actual = {}
    for name, column, kind, n, ordinal, dtype, pk, description, definition, release in core.execute("""
        SELECT object_name, column_name, object_type, n_rows, ordinal, declared_type, is_primary_key,
               object_description, definition, release FROM main.data_dictionary
    """):
        assert description.strip() and definition.strip()
        assert release == "2.0.0"
        actual[(name, column)] = (kind, n, ordinal, dtype, pk)
    assert actual == expected


def test_input_discrepancies_are_preserved(core):
    assert_rows(core, """
        SELECT s.source_acc, coalesce(s.lineage_override, t.lineage), s.pdb_crossrefs
        FROM main.source_entry s JOIN main.taxon t USING (taxid)
    """, "SELECT source_acc, lineage, pdb FROM base.protein")
    assert_rows(core, "SELECT tree_id, tip_accession FROM main.tree_node WHERE kind = 'tip'", """
        SELECT tree_id, source_acc FROM base.tree_node WHERE kind = 'tip' AND tree_id IN ('MR_RT_003', 'MR_RT_004')
    """)
    assert_rows(core, """
        SELECT tree_id, source_acc, coalesce(clade_id, clade_label), subclade_id FROM main.clade_tip
    """, "SELECT tree_id, source_acc, clade_id, subclade_id FROM base.clade_tip")
    assert_rows(core, "SELECT family, source_db, query_accession, identifier FROM main.watchlist_candidate",
                "SELECT family, source_db, query_accession, identifier FROM base.novel_family_candidate")
    assert_rows(core, "SELECT target_id, coalesce(nearest_corpus_acc, nearest_corpus_label) FROM main.foldseek_hit",
                "SELECT target_id, nearest_corpus_acc FROM base.foldseek_hit")
    assert_rows(core, """
        SELECT m.measurement_id, l.publication_id, m.source_acc, coalesce(l.assertion_override, m.value_text)
        FROM main.measurement_publication l JOIN main.measurement m USING (measurement_id)
    """, "SELECT assertion_id, publication_id, source_acc, assertion FROM base.assertion_publication")
    assert_rows(core, """
        SELECT source_acc, value_num, conditions, source_pmid FROM main.measurement
        WHERE property = 'lambda_max' AND value_num IS NOT NULL
    """, """
        SELECT source_acc, lambda_max_nm, lambda_max_conditions, lambda_max_source_pmid
        FROM base.characterized_protein WHERE lambda_max_nm IS NOT NULL
    """)


def test_deterministic_build(tmp_path, base, core):
    digests = []
    for label in ("first build", "second build"):
        directory = tmp_path / label
        out = directory / "core.sqlite"
        subprocess.run([sys.executable, str(BUILDER), "--base", str(base), "--out-db", str(out),
                        "--log", str(directory / "build.log")], check=True)
        with out.open("rb") as stream:
            digests.append(hashlib.file_digest(stream, "sha256").hexdigest())
    assert digests[0] == digests[1]
    built_path = Path(core.execute("PRAGMA database_list").fetchone()[2])
    with built_path.open("rb") as stream:
        assert digests[0] == hashlib.file_digest(stream, "sha256").hexdigest()
