"""SQLite helpers for the deterministic v2.0.0 build."""

import csv
import hashlib
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

# Only the dictionary builders import the v1.6 module and its pandas dependency.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v160"))

DICTIONARY_DDL = """
    object_name TEXT, object_type TEXT NOT NULL, object_group TEXT, object_description TEXT,
    n_rows INTEGER NOT NULL, ordinal INTEGER NOT NULL, column_name TEXT, declared_type TEXT,
    is_primary_key INTEGER NOT NULL CHECK (is_primary_key IN (0, 1)), definition TEXT NOT NULL,
    units_or_values TEXT, definition_scope TEXT, release TEXT, PRIMARY KEY (object_name, column_name)
"""


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def readonly_uri(path):
    return path.resolve().as_uri() + "?mode=ro"


def ident(name):
    return '"' + name.replace('"', '""') + '"'


def read_definitions(path, keys):
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    records = {tuple(row[key] for key in keys): row for row in rows}
    if len(records) != len(rows):
        raise ValueError(f"Duplicate definitions in {path}")
    return records


class Build:
    def __init__(self, con, log):
        self.con = con
        self.log = log
        self.provenance = {}

    def create(self, name, schema, sources, method="Copy the specified v1.7.0 fields"):
        self.con.execute(f"CREATE TABLE {name} ({schema}) STRICT")
        self.provenance[name] = (sources, method)

    def add(self, name, schema, query, sources, method="Copy the specified v1.7.0 fields"):
        import data_dictionary_v160 as ddict

        self.create(name, schema, sources, method)
        columns = ddict.columns(self.con, name)
        key = sorted((pk, pos) for pos, (_, _, pk) in enumerate(columns, 1) if pk)
        order = ", ".join(str(pos) for _, pos in key)
        result = self.con.execute(f"INSERT INTO {name} SELECT * FROM ({query}) ORDER BY {order}")
        self.log(f"{name}: {result.rowcount:,} rows")


def build_dictionary(con, tdefs, cdefs, release, *, extra_tables=None, extra_columns=None):
    """Use the v1.6 introspection and definition lookup with the v2 STRICT schema."""
    import data_dictionary_v160 as ddict

    tables = read_definitions(tdefs, ("table_name",)) if tdefs else {}
    columns = read_definitions(cdefs, ("table_name", "column_name")) if cdefs else {}
    tables.update(extra_tables or {})
    columns.update(extra_columns or {})
    objects = sorted([*ddict.objects(con), ("data_dictionary", "table")])
    dictionary_size = sum(len(ddict.columns(con, name)) for name, _ in objects)
    rows = []
    for name, kind in objects:
        table = tables.get((name,), {})
        if not table.get("description"):
            raise ValueError(f"Missing description for {name}")
        n = dictionary_size if name == "data_dictionary" else con.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
        for ordinal, (column, dtype, pk) in enumerate(ddict.columns(con, name), 1):
            exact = columns.get((name, column))
            definition = exact or columns.get(("*", column), {})
            if not definition.get("definition"):
                raise ValueError(f"Missing definition for {name}.{column}")
            rows.append((name, kind, table["group"], table["description"], n, ordinal, column,
                         dtype, int(bool(pk)), definition["definition"], definition["units_or_values"],
                         "table" if exact else "shared", release))
    con.executemany("INSERT INTO data_dictionary VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    sorted(rows, key=lambda row: (row[0], row[6])))
    return len(rows), len(objects)


def export_dictionary(db, out):
    with (closing(sqlite3.connect(readonly_uri(db), uri=True)) as con,
          out.open("w", encoding="utf-8", newline="") as stream):
        query = con.execute("SELECT * FROM data_dictionary ORDER BY object_type, object_name, ordinal")
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow([column[0] for column in query.description])
        writer.writerows(query)
