"""Build the deterministic v2.0.0 audit SQLite from v1.7.0 and its v2 core.

Archive the legacy tables and normalize decisions, publication checks and old
cluster IDs. Store typed differences against the core projections, then build
the dictionary and check integrity before publishing the audit file.
"""

import argparse
import logging
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from build_core_v200 import BASE, BASE_SHA256, DEFINITIONS, RELEASE, RELEASE_DATE, SCHEMA
from v170_projections import PROJECTIONS, baseline
from v200_lib import DICTIONARY_DDL, Build, build_dictionary, export_dictionary, ident, read_definitions, readonly_uri, sha256

# The remaining archive tables have declared primary keys in v1.7.0.
ARCHIVE_KEYS = {
    "audit_agreement": "tier metric",
    "audit_blind": "audit_id",
    "benchmark_v2": "source_acc",
    "build_provenance": "release table_name",
    "clade_robustness": "tree rooting min_size max_size ufb alrt",
    "external_validation": "ext_acc",
    "external_validation_metric": "set method",
    "external_validation_operating_point": "set method threshold metric",
    "external_validation_stratum": "cls stratum threshold metric",
    "foldseek_funnel": "query_id db",
    "holdout_metric": "regime method",
    "holdout_operating_point": "regime method threshold metric",
    "legacy_external_validation_metric_v14": "metric_id",
    "legacy_holdout_metric_v14": "id",
    "legacy_placement_rt001": "source_acc track",
    "loco_validation": "release_set variant subset holdout policy",
    "loco_validation_record": "source_acc",
    "motif_benchmark": "call exp_class",
    "novel_family_funnel": "family",
    "placement_model_sensitivity": "primary alternative",
    "release_metadata": "release key",
    "route3_candidate_support": "source_acc",
    "spectral_audit": "source_acc",
}
ARCHIVE_NAMES = {"data_dictionary": "legacy_data_dictionary", "release_metadata": "legacy_release_metadata"}
NULLABLE_KEYS = {"external_validation_operating_point", "holdout_operating_point"}
HISTORICAL_RELEASES = {"14": "1.4.0", "150": "1.5.0", "160": "1.6.0", "161": "1.6.1",
                       "162": "1.6.2", "170": "1.7.0"}
HISTORICAL_FIELD = re.compile(r"(?:_v(14|1[4567]\d)$|^v(1[4567]\d)_)")

def base_objects(con):
    return list(con.execute("""
        SELECT name, type FROM base.sqlite_schema
        WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY name
    """))


def base_columns(con, table):
    return list(con.execute(f"PRAGMA base.table_info({ident(table)})"))


def old_key(columns):
    return tuple(row[1] for row in sorted(columns, key=lambda row: row[5]) if row[5])


def archive(b, source, target, keys, *, only=None, where=""):
    """Copy original typed cells in primary-key order, using lower-case column names."""
    columns = [row for row in base_columns(b.con, source) if only is None or row[1] in only]
    order_sql = ", ".join(ident(key.lower()) for key in keys)
    fields = ", ".join(ident(row[1]) for row in columns)
    flags = {column for (column,) in b.con.execute("""
        SELECT column_name FROM base.data_dictionary
        WHERE object_name = ? AND units_or_values LIKE '0/1%' AND declared_type IN ('INTEGER', 'REAL')
    """, (source,))}
    ddl = []
    for _, field, declared, _, _, _ in columns:
        storage = declared.upper() or "ANY"
        if storage not in {"INTEGER", "REAL", "TEXT", "BLOB", "ANY"}:
            raise ValueError(f"Unsupported archive datatype {source}.{field}: {declared}")
        name = ident(field.lower())
        ddl.append(f"{name} INTEGER CHECK ({name} IN (0, 1))" if field in flags else f"{name} {storage}")
    if source in NULLABLE_KEYS:
        # Some metrics were evaluated with no threshold. Preserve the NULL and
        # give the archival rows a stable surrogate ordered by their logical key.
        ddl.insert(0, "audit_row_id INTEGER")
        fields = f"row_number() OVER (ORDER BY {order_sql}), {fields}"
        order_sql = "audit_row_id"
    b.add(target, ", ".join([*ddl, f"PRIMARY KEY ({order_sql})"]),
          f"SELECT {fields} FROM base.{ident(source)}" + (f" WHERE {where}" if where else ""), source)
    return {row[1].lower(): row[1] for row in columns}


def add_archives(b):
    inventory, origins = [], {}
    for name, kind in base_objects(b.con):
        raw = base_columns(b.con, name)
        projection = PROJECTIONS.get(name)
        if projection:
            keys = tuple(projection.keys.split())
        else:
            keys = tuple(ARCHIVE_KEYS.get(name, "").split()) or old_key(raw)
        use_archive = kind == "table" and (projection is None or projection.legacy_filter)
        target = ARCHIVE_NAMES.get(name, name) if use_archive else None
        if use_archive:
            if not keys:
                raise ValueError(f"Missing archive key for {name}")
            origins[target] = (name, archive(b, name, target, keys, where=projection.legacy_filter if projection else ""))
        key_positions = {key: offset for offset, key in enumerate(keys, start=1)}
        inventory.extend((name, kind, column, cid + 1, key_positions.get(column), target)
                         for cid, column, *_ in raw)
    b.create("v170_column", """
        object_name TEXT, object_type TEXT NOT NULL CHECK (object_type IN ('table', 'view')),
        column_name TEXT, ordinal INTEGER NOT NULL,
        key_ordinal INTEGER, archive_table TEXT, PRIMARY KEY (object_name, column_name)
    """, "v1.7.0 schema", "Preserve the exact published column names, order and row keys")
    b.con.executemany("INSERT INTO v170_column VALUES (?, ?, ?, ?, ?, ?)",
                      sorted(inventory, key=lambda row: (row[0], row[2])))
    return origins


def add_curation(b):
    b.add("curation_decision", """
        release TEXT, decision_id TEXT, object TEXT, field TEXT, old_value TEXT, new_value TEXT,
        rule TEXT, rationale TEXT, decided_by TEXT, decided_at TEXT, source_acc TEXT, mrdb_acc TEXT,
        table_name TEXT, approval TEXT, assertion_id INTEGER, publication_id INTEGER,
        PRIMARY KEY (release, decision_id)
    """, """
        SELECT '1.5.0', CAST(row_id AS TEXT), source_acc, field, NULL, new_value, decision, curator_note,
               decided_by, decided_at, source_acc, NULL, NULL, approval, assertion_id, publication_id
        FROM base.curator_spotcheck_decision
        UNION ALL
        SELECT '1.6.0', CAST(decision_id AS TEXT), coalesce(nullif(source_acc, ''), nullif(item_id, ''), group_id),
               field_changed, old_value, new_value, coalesce(nullif(user_decision, ''), action),
               rationale, decided_by, decided_at,
               CASE WHEN source_acc IN (SELECT source_acc FROM core.source_entry) THEN source_acc END,
               mrdb_acc, NULL, NULL, NULL, NULL
        FROM base.curation_v160_decision
        UNION ALL
        SELECT '1.6.1', decision_id, source_acc, field, old_value, new_value, rule, rationale,
               decided_by, decided_at, source_acc, mrdb_acc, table_name, approval, NULL, NULL
        FROM base.curation_v161_decision
        UNION ALL
        SELECT '1.6.2', decision_id, source_acc, field, old_value, new_value, rule, rationale,
               decided_by, decided_at, source_acc, mrdb_acc, table_name, approval, NULL, NULL
        FROM base.curation_v162_decision
        UNION ALL
        SELECT '1.7.0', decision_id, object_id, field, old_value, new_value, rule, rationale,
               decided_by, decided_at, NULL, NULL, table_name, approval, NULL, NULL
        FROM base.curation_v170_decision
    """, "curator_spotcheck_decision, curation_v160_decision through curation_v170_decision",
          "Combine signed decisions under release and decision ID")


def add_context(b, origins):
    publication_fields = {row[1] for row in base_columns(b.con, "publication")}
    publication_fields -= {"doi", "pmid", "title", "journal", "year"}
    contexts = (
        ("publication", "publication_check", "publication_id", publication_fields),
        ("redundancy", "exact_nr_cluster", "source_acc", {"source_acc", "exact_nr_cluster", "exact_nr_is_rep"}),
        ("tier_a_evidence", "tier_a_context", "assertion_id", {
            "assertion_id", "evidence_subtype", "transported_ion", "transport_direction", "evidence_ref",
            "pdb_id", "db_version", "curator", "curation_date", "notes",
        }),
    )
    for source, target, key, fields in contexts:
        origins[target] = (source, archive(b, source, target, (key,), only=fields))
    add_curation(b)


def keyed_query(query, columns, keys):
    key = ", ".join(ident(column) for column in keys)
    select = ", ".join(ident(column) for column in columns)
    return f"SELECT json_array({key}) AS row_key, {select} FROM ({query}) ORDER BY row_key COLLATE BINARY"


def keyed_rows(con, query, columns, keys):
    previous = None
    for key, *row in con.execute(keyed_query(query, columns, keys)):
        if key == previous:
            raise ValueError(f"Duplicate key {key} in {query}")
        previous = key
        yield key, row


def historical_release(table, field):
    if table == "legacy_membership_v14" and field == "module":
        return "1.4.0"
    match = HISTORICAL_FIELD.search(field.lower())
    return HISTORICAL_RELEASES[match.group(1) or match.group(2)] if match else None


def add_differences(b):
    b.create("value_history", """
        table_name TEXT, key TEXT CHECK (json_type(key) = 'array'), field TEXT, release TEXT, value ANY,
        PRIMARY KEY (table_name, key, field, release),
        FOREIGN KEY (table_name, field) REFERENCES v170_column (object_name, column_name)
    """, "v1.7.0 tables, v2 core, normalized audit tables", "Keep typed historical and otherwise unavailable cells")
    b.create("entry_divergence", """
        source_acc TEXT, table_name TEXT, field TEXT, row_key TEXT CHECK (json_type(row_key) = 'array'), value ANY,
        PRIMARY KEY (source_acc, table_name, field, row_key),
        FOREIGN KEY (table_name, field) REFERENCES v170_column (object_name, column_name)
    """, "v1.7.0 tables, v2 core", "Keep differing entry values outside the compatibility views")
    b.create("v170_row_change", """
        table_name TEXT, key TEXT CHECK (json_type(key) = 'array'), present INTEGER NOT NULL CHECK (present IN (0, 1)),
        PRIMARY KEY (table_name, key)
    """, "v1.7.0 tables, v2 core", "Store only differences in source row presence")

    history, divergence, presence = [], [], []
    for table, projection in PROJECTIONS.items():
        columns = tuple(row[1] for row in base_columns(b.con, table))
        keys = tuple(projection.keys.split())
        source_index = columns.index("source_acc") if "source_acc" in keys else None
        entry_fields = set(projection.entry_fields.split())
        fields = [(index, field, historical_release(table, field))
                  for index, field in enumerate(columns) if field not in keys]
        old_query = f"SELECT * FROM base.{ident(table)}"
        if projection.legacy_filter:
            old_query += f" WHERE NOT ({projection.legacy_filter})"
        before = keyed_rows(b.con, old_query, columns, keys)
        current = keyed_rows(b.con, baseline(b.con, table, columns, "core", "main"), columns, keys)
        old, new = next(before, None), next(current, None)
        while old is not None or new is not None:
            if old is None or (new is not None and new[0] < old[0]):
                presence.append((table, new[0], 0))
                new = next(current, None)
                continue
            key, old_row = old
            if new is None or key < new[0]:
                presence.append((table, key, 1))
                new_row = [None] * len(columns)
            else:
                new_row = new[1]
                new = next(current, None)
            for index, field, release in fields:
                original = old_row[index]
                if original == new_row[index] and not release:
                    continue
                if field in entry_fields:
                    divergence.append((old_row[source_index], table, field, key, original))
                else:
                    history.append((table, key, field, release or BASE, original))
            old = next(before, None)

    # Index the historical columns of archive-only objects, including NULLs,
    # while keeping their archival rows intact.
    for table, kind in base_objects(b.con):
        if kind != "table" or table in PROJECTIONS or (table.startswith("legacy_") and table != "legacy_membership_v14"):
            continue
        raw = base_columns(b.con, table)
        for _, field, *_ in raw:
            release = historical_release(table, field)
            if release:
                keys = tuple(ARCHIVE_KEYS.get(table, "").split()) or old_key(raw)
                key = ", ".join(ident(column) for column in keys)
                history.extend((table, row_key, field, release, value) for row_key, value in b.con.execute(f"""
                    SELECT json_array({key}), {ident(field)} FROM base.{ident(table)}
                """))

    b.con.executemany("INSERT INTO value_history VALUES (?, ?, ?, ?, ?)", sorted(history, key=lambda row: row[:4]))
    b.con.executemany("INSERT INTO entry_divergence VALUES (?, ?, ?, ?, ?)", sorted(divergence, key=lambda row: row[:4]))
    b.con.executemany("INSERT INTO v170_row_change VALUES (?, ?, ?)", sorted(presence))
    b.log(f"Audit differences: {len(history):,} historical cells, {len(divergence):,} entry cells, {len(presence):,} row changes")


def add_dictionary(b, origins):
    b.create("data_dictionary", DICTIONARY_DDL, "v1.7.0 data dictionary, v2 column definitions", "Describe all audit objects")
    tables, columns = {}, {}
    source_defs = {
        (table, field): (group, desc, definition, units)
        for table, field, group, desc, definition, units in b.con.execute("""
            SELECT object_name, column_name, object_group, object_description, definition, units_or_values
            FROM base.data_dictionary
        """)
    }
    for table, (origin, fields) in origins.items():
        for field, old_field in fields.items():
            group, desc, definition, units = source_defs[(origin, old_field)]
            tables[(table,)] = {"group": group, "description": desc}
            columns[(table, field)] = {"definition": definition, "units_or_values": units}
        if origin in NULLABLE_KEYS:
            columns[(table, "audit_row_id")] = {
                "definition": "Stable archive row identifier for rows with nullable threshold keys.",
                "units_or_values": "integer",
            }
    # These contexts store a subset of the published fields.
    table_descriptions = {
        "publication_check": "Frozen Crossref checks and historical bibliography fields by publication.",
        "exact_nr_cluster": "Published exact-sequence cluster IDs and representative flags by source entry.",
        "tier_a_context": "Source metadata for the published Tier-A evidence assertions.",
    }
    for table, description in table_descriptions.items():
        tables[(table,)]["description"] = description
    core_tdefs = read_definitions(DEFINITIONS / "table_definitions_v200.tsv", ("table_name",))
    core_cdefs = read_definitions(DEFINITIONS / "column_definitions_v200.tsv", ("table_name", "column_name"))
    for table in ("data_dictionary", "release_metadata"):
        tables[(table,)] = core_tdefs[(table,)]
        columns.update({key: value for key, value in core_cdefs.items() if key[0] == table})
    rows, objects = build_dictionary(
        b.con, DEFINITIONS / "table_definitions_audit_v200.tsv", DEFINITIONS / "column_definitions_audit_v200.tsv",
        RELEASE, extra_tables=tables, extra_columns=columns,
    )
    b.log(f"Audit data dictionary: {rows:,} columns across {objects} objects")


def build(base, core, out, log):
    if sha256(base) != BASE_SHA256:
        raise ValueError(f"The input does not match the frozen v{BASE} SHA-256")
    core_sha = sha256(core)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".v200-audit-", dir=out.parent) as directory:
        tmp = Path(directory) / "audit.sqlite"
        with closing(sqlite3.connect(tmp, uri=True)) as con:
            con.execute("PRAGMA foreign_keys = ON")
            con.execute("ATTACH DATABASE ? AS base", (readonly_uri(base),))
            con.execute("ATTACH DATABASE ? AS core", (readonly_uri(core),))
            metadata = dict(con.execute("SELECT key, value FROM core.release_metadata"))
            if (metadata["version"], metadata["schema_revision"], metadata["base_release_sha256"]) != (
                RELEASE, SCHEMA, BASE_SHA256
            ):
                raise ValueError("The core was not built from the frozen v1.7.0 input")
            b = Build(con, log)
            con.execute("BEGIN")
            origins = add_archives(b)
            add_context(b, origins)
            add_differences(b)
            b.add("release_metadata", "key TEXT PRIMARY KEY, value TEXT NOT NULL", f"""
                VALUES ('version', '{RELEASE}'), ('schema_revision', '{SCHEMA}'), ('base_release', '{BASE}'),
                       ('base_release_sha256', '{BASE_SHA256}'), ('release_date', '{RELEASE_DATE}'),
                       ('core_sha256', '{core_sha}')
            """, "v1.7.0 and v2.0.0 core SQLite", "Identify the immutable base and companion core")
            add_dictionary(b, origins)
            con.commit()
            con.execute("DETACH DATABASE base")
            con.execute("DETACH DATABASE core")
            con.execute("VACUUM")
            if con.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Audit integrity_check failed")
            if con.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Audit foreign_key_check failed")
        tmp.replace(out)
    log(f"Wrote {out} ({out.stat().st_size:,} bytes), SHA-256 {sha256(out)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--core", type=Path, required=True)
    parser.add_argument("--out-db", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--dict-tsv", type=Path)
    args = parser.parse_args()
    paths = [args.base, args.core, args.out_db, args.log, *([args.dict_tsv] if args.dict_tsv else [])]
    for i, path in enumerate(paths):
        if any(path.resolve() == other.resolve() or (path.exists() and other.exists() and path.samefile(other))
               for other in paths[:i]):
            parser.error(f"Each input and output must be a different file: {path}")
    args.log.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=args.log, filemode="w", level=logging.INFO, format="%(message)s", encoding="utf-8")
    build(args.base, args.core, args.out_db, logging.info)
    if args.dict_tsv:
        args.dict_tsv.parent.mkdir(parents=True, exist_ok=True)
        export_dictionary(args.out_db, args.dict_tsv)


if __name__ == "__main__":
    main()
