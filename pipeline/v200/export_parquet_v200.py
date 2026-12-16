#!/usr/bin/env python3
"""Export the MicroRhodoDB v2.0.0 core tables to Parquet."""

import argparse
import csv
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa
import pyarrow.parquet as pq

from v200_lib import ident, readonly_uri, sha256

BATCH_ROWS = 65_536
ARROW_TYPES = {
    "INTEGER": pa.int64(),
    "REAL": pa.float64(),
    "TEXT": pa.string(),
    "BLOB": pa.binary(),
}


def write_table(con, name, path):
    columns = con.execute(f"PRAGMA table_info({ident(name)})").fetchall()
    primary_key = sorted((pk, column) for _, column, _, _, _, pk in columns if pk)
    if not primary_key:
        raise ValueError(f"{name} has no declared primary key for deterministic export")
    fields = []
    for _, column, declared_type, not_null, _, pk in columns:
        arrow_type = ARROW_TYPES.get(declared_type.upper())
        if arrow_type is None:
            raise ValueError(f"{name}.{column} has unsupported SQLite type {declared_type!r}")
        fields.append(pa.field(column, arrow_type, nullable=not (not_null or pk)))
    schema = pa.schema(fields)
    order = ", ".join(f"{ident(column)} COLLATE BINARY" for _, column in primary_key)
    cursor = con.execute(f"SELECT * FROM {ident(name)} ORDER BY {order}")

    count = 0
    with pq.ParquetWriter(path, schema, compression="zstd", compression_level=3,
                          version="2.6", data_page_version="1.0") as writer:
        while rows := cursor.fetchmany(BATCH_ROWS):
            arrays = [pa.array(values, type=field.type) for values, field in zip(zip(*rows), schema)]
            writer.write_batch(pa.RecordBatch.from_arrays(arrays, schema=schema))
            count += len(rows)
    return count


def export(core, out):
    out.parent.mkdir(parents=True, exist_ok=True)
    with (TemporaryDirectory(prefix=".parquet-v200-", dir=out.parent) as directory,
          closing(sqlite3.connect(readonly_uri(core), uri=True)) as con):
        stage = Path(directory)
        con.execute("BEGIN")
        tables = [name for (name,) in con.execute("""
            SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT GLOB 'sqlite_*' ORDER BY name
        """)]
        with (stage / "MANIFEST.tsv").open("w", encoding="utf-8", newline="") as stream:
            manifest = csv.writer(stream, delimiter="\t", lineterminator="\n")
            manifest.writerow(("file", "rows", "sha256"))
            for table in tables:
                path = stage / f"{table}.parquet"
                rows = write_table(con, table, path)
                manifest.writerow((path.name, rows, sha256(path)))
        out.mkdir(exist_ok=True)
        for table in tables:
            name = f"{table}.parquet"
            (stage / name).replace(out / name)
        (stage / "MANIFEST.tsv").replace(out / "MANIFEST.tsv")
    print(f"Exported {len(tables)} core tables to {out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    export(args.core, args.out_dir)


if __name__ == "__main__":
    main()
