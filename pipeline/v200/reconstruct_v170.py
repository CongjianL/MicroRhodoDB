"""Reconstruct and compare all published v1.7.0 objects using only core and audit.

Attach the audit file as audit to the v2 core and use Reconstruction.query(name)
to obtain the SQL for any published table or view. The validation CLI opens the
v1.7.0 input separately and writes one multiset comparison result per object.
"""

import argparse
import csv
import sqlite3
from collections import defaultdict
from contextlib import closing
from itertools import zip_longest
from pathlib import Path

from build_core_v200 import BASE_SHA256
from compat_v200 import VIEWS
from v170_projections import PROJECTIONS, baseline
from v200_lib import ident, readonly_uri, sha256


def literal(value):
    return "'" + value.replace("'", "''") + "'"


class Reconstruction:
    def __init__(self, con):
        self.con = con
        self.objects = defaultdict(list)
        for name, kind, column, key_ordinal, archive in con.execute("""
            SELECT object_name, object_type, column_name, key_ordinal, archive_table
            FROM audit.v170_column ORDER BY object_name, ordinal
        """):
            self.objects[name].append((kind, column, key_ordinal, archive))

    def columns(self, name):
        return [column for _, column, _, _ in self.objects[name]]

    def query(self, name):
        info = self.objects[name]
        if info[0][0] == "view":
            if name in (*VIEWS, "v_prevalence_phylum"):
                columns = ", ".join(f"{ident(col)} AS {ident(col)}" for col in self.columns(name))
                return f"SELECT {columns} FROM main.{ident(name)}"
            if name == "v_curation_decision":
                return self.curation_view()
            raise ValueError(f"No reconstruction query for view {name}")

        columns = self.columns(name)
        archive = info[0][3]
        if archive:
            archive_cols = ", ".join(f"{ident(col.lower())} AS {ident(col)}" for col in columns)
            archived = f"SELECT {archive_cols} FROM audit.{ident(archive)}"
        if name not in PROJECTIONS:
            if not archive:
                raise ValueError(f"No reconstruction query for table {name}")
            return archived

        keys = [column for _, column, _, _ in sorted(
            (row for row in info if row[2]), key=lambda row: row[2]
        )]
        projected = self.projected_table(name, columns, keys)
        if archive:
            return f"SELECT * FROM ({projected}) UNION ALL {archived}"
        return projected

    def projected_table(self, name, columns, keys):
        table = literal(name)
        column_sql = ", ".join(ident(col) for col in columns)
        key_sql = ", ".join(f"p.{ident(key)}" for key in keys)
        added = ", ".join(
            (f"json_extract(key, '$[{keys.index(col)}]')" if col in keys else "NULL") + f" AS {ident(col)}"
            for col in columns
        )
        source = baseline(self.con, name, columns, "main", "audit")
        changed = {field for (field,) in self.con.execute("""
            SELECT field FROM audit.value_history WHERE table_name = ?
            UNION SELECT field FROM audit.entry_divergence WHERE table_name = ?
        """, (name, name))}
        projection, cells = [], []
        for ordinal, col in enumerate(columns):
            field = ident(col)
            if col in changed:
                value = f"v{ordinal}"
                mark = f"n{ordinal}"
                test = f"WHERE field = {literal(col)}"
                cells.extend((f"max(value) FILTER ({test}) AS {value}", f"count(*) FILTER ({test}) AS {mark}"))
                projection.append(f"CASE WHEN delta.{mark} > 0 THEN delta.{value} ELSE b.{field} END AS {field}")
            else:
                projection.append(f"b.{field}")

        ctes = f"""
            baseline AS ({source}),
            rows AS (
                SELECT json_array({key_sql}) AS row_key, {column_sql} FROM baseline p
                WHERE NOT EXISTS (
                    SELECT 1 FROM audit.v170_row_change
                    WHERE table_name = {table} AND key = json_array({key_sql}) AND present = 0
                )
                UNION ALL
                SELECT key, {added} FROM audit.v170_row_change WHERE table_name = {table} AND present = 1
            )
        """
        if cells:
            ctes += f""",
                changes AS (
                    SELECT key AS row_key, field, value FROM audit.value_history WHERE table_name = {table}
                    UNION ALL
                    SELECT row_key, field, value FROM audit.entry_divergence WHERE table_name = {table}
                ),
                delta AS (SELECT row_key, {', '.join(cells)} FROM changes GROUP BY row_key)
            """
        join = "LEFT JOIN delta USING (row_key)" if cells else ""
        return f"WITH {ctes} SELECT {', '.join(projection)} FROM rows b {join}"

    def curation_view(self):
        revisions = {release: self.query(f"curation_v{release}_decision") for release in ("160", "161", "162", "170")}
        return f"""
            SELECT '1.6.0' AS release, CAST(decision_id AS TEXT) AS decision_id, group_id, source_acc, mrdb_acc,
                   coalesce(field_changed, '') AS field, old_value, new_value,
                   coalesce(user_decision, action, '') AS decision,
                   coalesce(nullif(signed_by, ''), decided_by) AS decider,
                   coalesce(nullif(signed_date, ''), decided_at) AS decided_on
            FROM ({revisions['160']})
            UNION ALL
            SELECT '1.6.1', decision_id, rule, source_acc, mrdb_acc, table_name || '.' || field, old_value, new_value,
                   'APPROVE', decided_by, decided_at FROM ({revisions['161']})
            UNION ALL
            SELECT '1.6.2', decision_id, rule, source_acc, mrdb_acc, table_name || '.' || field, old_value, new_value,
                   'APPROVE', decided_by, decided_at FROM ({revisions['162']})
            UNION ALL
            SELECT '1.7.0', decision_id, rule, NULL, NULL, table_name || '.' || field || ' [' || object_id || ']',
                   old_value, new_value, 'APPROVE', decided_by, decided_at FROM ({revisions['170']})
        """


def sort_query(sql, length):
    order = ", ".join(f"{i} COLLATE BINARY" for i in range(1, length + 1))
    return f"SELECT * FROM ({sql}) ORDER BY {order}"


def compare_objects(base, con):
    rebuild = Reconstruction(con)
    published = [name for (name,) in base.execute("""
        SELECT name FROM sqlite_schema WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY name
    """)]
    if published != sorted(rebuild.objects):
        raise ValueError("Audit inventory differs from the v1.7.0 schema")

    for name in published:
        columns = [row[1] for row in base.execute(f"PRAGMA table_info({ident(name)})")]
        original = base.execute(sort_query(f"SELECT * FROM {ident(name)}", len(columns)))
        rebuilt = con.execute(sort_query(rebuild.query(name), len(columns)))
        equal = columns == [column[0] for column in rebuilt.description]
        old_count, new_count = 0, 0
        for x, y in zip_longest(original, rebuilt):
            old_count += x is not None
            new_count += y is not None
            # Python's tuple equality preserves NULL, text and blobs and permits
            # exact numeric equality across INTEGER and REAL storage classes.
            equal = equal and x == y
        yield name, old_count, new_count, "yes" if equal else "no"


def write_report(base_path, core_path, audit_path, out):
    if sha256(base_path) != BASE_SHA256:
        raise ValueError("The comparison input does not match the frozen v1.7.0 SHA-256")
    out.parent.mkdir(parents=True, exist_ok=True)
    with (closing(sqlite3.connect(readonly_uri(base_path), uri=True)) as base,
          closing(sqlite3.connect(readonly_uri(core_path), uri=True)) as con,
          out.open("w", encoding="utf-8", newline="") as stream):
        con.execute("ATTACH DATABASE ? AS audit", (readonly_uri(audit_path),))
        report = csv.writer(stream, delimiter="\t", lineterminator="\n")
        report.writerow(("object", "v1_rows", "rebuilt_rows", "equal"))
        results = list(compare_objects(base, con))
        report.writerows(results)
    failures = [name for name, _, _, equal in results if equal == "no"]
    print(f"Lossless reconstruction: {len(results) - len(failures)}/{len(results)} objects equal")
    if failures:
        print(f"Differing objects: {', '.join(failures)}")
    return not failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--core", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if any(args.out.resolve() == path.resolve() or (args.out.exists() and args.out.samefile(path))
           for path in (args.base, args.core, args.audit)):
        parser.error("The report must be a different file from the inputs")
    return 0 if write_report(args.base, args.core, args.audit, args.out) else 1


if __name__ == "__main__":
    raise SystemExit(main())
