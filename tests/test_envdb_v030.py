"""Release checks for MRDB_ENV030, its MRDB_ENV020 base, and optional MRDB_DB200."""

import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from itertools import zip_longest
from pathlib import Path

import pytest

BUILDER = Path(__file__).resolve().parents[1] / "pipeline" / "v200" / "build_env_v030.py"
sys.path.insert(0, str(BUILDER.parent))
from build_env_v030 import BASE, BASE_SHA256, RELEASE, SCHEMA, legacy_query  # noqa: E402
from reconstruct_v170 import sort_query  # noqa: E402
from v200_lib import ident, readonly_uri, sha256  # noqa: E402

PUBLISHED = (
    "data_dictionary", "env_genome", "env_protein", "env_sequence", "release_metadata", "scan_parameter",
    "v_env_heliorhodopsin", "v_env_prevalence_phylum", "v_env_typeI",
)


@pytest.fixture(scope="module")
def release_path():
    return database_path("MRDB_ENV030")


@pytest.fixture(scope="module")
def base_path():
    return database_path("MRDB_ENV020")


def database_path(variable):
    value = os.environ.get(variable)
    if not value:
        pytest.skip(f"Set {variable} to the SQLite file under test")
    path = Path(value).resolve()
    assert path.is_file(), path
    return path


@pytest.fixture(scope="module")
def env(release_path):
    with closing(sqlite3.connect(readonly_uri(release_path), uri=True)) as con:
        yield con


@pytest.fixture(scope="module")
def base(base_path):
    with closing(sqlite3.connect(readonly_uri(base_path), uri=True)) as con:
        yield con


def columns(con, table):
    return con.execute(f"PRAGMA table_info({ident(table)})").fetchall()


def test_integrity_and_schema(env):
    assert env.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert env.execute("PRAGMA foreign_key_check").fetchall() == []
    tables = {name: strict for _, name, kind, _, _, strict in env.execute("PRAGMA table_list")
              if kind == "table" and not name.startswith("sqlite_")}
    assert tables
    for table, strict in tables.items():
        assert strict == 1, table
        assert any(pk for *_, pk in columns(env, table)), table
        assert all(re.fullmatch(r"[a-z][a-z0-9_]*", column[1]) for column in columns(env, table)), table
    occurrence_fks = {(target, column, key) for _, _, target, column, key, *_ in
                      env.execute("PRAGMA foreign_key_list(occurrence)")}
    assert occurrence_fks == {
        ("env_record", "env_acc", "env_acc"),
        ("genome", "genome_collection", "genome_collection"),
        ("genome", "genome_accession", "genome_accession"),
    }
    assert env.execute("PRAGMA foreign_key_list(mrdb_annotation_history)").fetchone()[2:5] == (
        "env_record", "env_acc", "env_acc",
    )
    unique_indexes = [index for _, index, unique, _, partial in env.execute("PRAGMA index_list(env_record)")
                      if unique and not partial]
    assert ["seq_sha256"] in [
        [column for _, _, column in env.execute(f"PRAGMA index_info({ident(index)})")] for index in unique_indexes
    ]
    metadata = dict(env.execute("SELECT key, value FROM release_metadata"))
    assert (metadata["version"], metadata["base_release"], metadata["base_release_sha256"],
            metadata["schema_revision"]) == (RELEASE, BASE, BASE_SHA256, SCHEMA)


def test_counts(env):
    for table, expected in (("env_record", 23_834), ("occurrence", 25_429), ("genome", 218_953)):
        assert env.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == expected


def test_dictionary(env):
    actual = {}
    for name, kind in env.execute("SELECT name, type FROM sqlite_schema WHERE type IN ('table', 'view')"):
        n_rows = env.execute(f"SELECT count(*) FROM {ident(name)}").fetchone()[0]
        for cid, column, dtype, _, _, pk in columns(env, name):
            actual[name, column] = kind, n_rows, cid + 1, dtype, int(bool(pk))
    documented = {(name, column): tuple(details) for name, column, *details in env.execute("""
        SELECT object_name, column_name, object_type, n_rows, ordinal, declared_type, is_primary_key
        FROM data_dictionary WHERE definition <> '' AND release = ?
    """, (RELEASE,))}
    assert documented == actual


def test_core_links_and_shared_names(env):
    core_path = database_path("MRDB_DB200")
    with closing(sqlite3.connect(readonly_uri(core_path), uri=True)) as core:
        shared = {
            "occurrence": set("genome_collection protein_id genome_accession contig gene_num start end strand "
                              "is_partial contig_n_genes edge_dist".split()),
            "genome": set("genome_collection genome_accession gtdb_taxonomy gtdb_domain gtdb_phylum gtdb_class "
                          "gtdb_order gtdb_family gtdb_genus gtdb_species genome_type checkm2_completeness "
                          "checkm2_contamination is_high_quality habitat_keyword n_typei n_helio n_other".split()),
        }
        for table, names in shared.items():
            env_types = {column: dtype for _, column, dtype, *_ in columns(env, table)}
            core_types = {column: dtype for _, column, dtype, *_ in columns(core, table)}
            assert names <= env_types.keys() & core_types.keys()
            assert {name: env_types[name] for name in names} == {name: core_types[name] for name in names}
        core_records = dict(core.execute("SELECT mrdb_acc, sequence_sha256 FROM record"))
    linked = env.execute("SELECT release_mrdb_acc, seq_sha256 FROM env_record WHERE release_mrdb_acc IS NOT NULL").fetchall()
    assert len(linked) == 1_504
    assert all(core_records.get(acc) == digest for acc, digest in linked)


def test_frozen_input(base, base_path):
    assert sha256(base_path) == BASE_SHA256
    assert tuple(name for (name,) in base.execute("""
        SELECT name FROM sqlite_schema WHERE type IN ('table', 'view') AND name NOT GLOB 'sqlite_*' ORDER BY name
    """)) == PUBLISHED


@pytest.mark.parametrize("name", PUBLISHED)
def test_lossless(base, env, name):
    original_cols = [column[1] for column in columns(base, name)]
    original = base.execute(sort_query(f"SELECT * FROM {ident(name)}", len(original_cols)))
    rebuilt = env.execute(sort_query(legacy_query(env, name), len(original_cols)))
    assert original_cols == [column[0] for column in rebuilt.description]
    # Sorted streams compare multisets. Tuple equality normalizes only equal
    # SQLite INTEGER and REAL values and preserves text, blobs and NULL.
    for old, new in zip_longest(original, rebuilt):
        assert old == new, (name, old, new)


def test_deterministic_build(tmp_path, base_path, release_path):
    digests = []
    for n in (1, 2):
        out = tmp_path / f"env-{n}.sqlite"
        subprocess.run([sys.executable, str(BUILDER), "--base", str(base_path), "--out-db", str(out)], check=True)
        digests.append(sha256(out))
    assert digests[0] == digests[1] == sha256(release_path)
