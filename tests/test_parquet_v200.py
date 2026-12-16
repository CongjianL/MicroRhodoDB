"""Parquet release checks, run in the export environment with the standard library."""

import csv
import hashlib
import os
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from itertools import zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory

CORE = os.environ.get("MRDB_DB200")
PARQUET = os.environ.get("MRDB_PARQUET200")
PIPELINE = Path(__file__).resolve().parents[1] / "pipeline" / "v200"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@unittest.skipUnless(CORE and PARQUET, "Set MRDB_DB200 and MRDB_PARQUET200 to run Parquet release checks")
class TestParquetRelease(unittest.TestCase):
    def test_every_core_table(self):
        import pyarrow as pa
        import pyarrow.parquet as pq

        types = {"INTEGER": pa.int64(), "REAL": pa.float64(), "TEXT": pa.string(), "BLOB": pa.binary()}
        directory = Path(PARQUET)
        with (directory / "MANIFEST.tsv").open(encoding="utf-8", newline="") as stream:
            manifest = csv.DictReader(stream, delimiter="\t")
            self.assertEqual(manifest.fieldnames, ["file", "rows", "sha256"])
            entries = list(manifest)

        core_uri = Path(CORE).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(core_uri, uri=True)) as core:
            tables = [name for (name,) in core.execute("""
                SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT GLOB 'sqlite_*' ORDER BY name
            """)]
            expected_files = [f"{name}.parquet" for name in tables]
            self.assertEqual([row["file"] for row in entries], expected_files)
            self.assertEqual(sorted(path.name for path in directory.glob("*.parquet")), expected_files)
            for table, entry in zip(tables, entries, strict=True):
                with self.subTest(table=table):
                    path = directory / entry["file"]
                    self.assertEqual(digest(path), entry["sha256"])
                    parquet = pq.ParquetFile(path)
                    n_rows = core.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
                    self.assertEqual(parquet.metadata.num_rows, n_rows)
                    self.assertEqual(int(entry["rows"]), n_rows)
                    columns = core.execute(f'PRAGMA table_info("{table}")').fetchall()
                    expected_schema = pa.schema([
                        pa.field(name, types[dtype], nullable=not (required or pk))
                        for _, name, dtype, required, _, pk in columns
                    ])
                    self.assertEqual(parquet.schema_arrow, expected_schema)
                    self.assertIsNone(parquet.schema_arrow.metadata)
                    primary_key = sorted((pk, name) for _, name, _, _, _, pk in columns if pk)
                    order = ", ".join(f'"{column}" COLLATE BINARY' for _, column in primary_key)
                    sqlite_rows = core.execute(f'SELECT * FROM "{table}" ORDER BY {order}')
                    parquet_rows = (row for batch in parquet.iter_batches()
                                    for row in zip(*(col.to_pylist() for col in batch.columns), strict=True))
                    for row_number, (stored, exported) in enumerate(zip_longest(sqlite_rows, parquet_rows), 1):
                        self.assertEqual(stored, exported, f"{table} row {row_number}")

    def test_determinism(self):
        source = Path(PARQUET)
        filenames = {p.name for p in source.glob("*.parquet")} | {"MANIFEST.tsv"}
        expected = {name: digest(source / name) for name in filenames}
        with TemporaryDirectory() as directory:
            rebuilt = Path(directory) / "parquet"
            subprocess.run([sys.executable, str(PIPELINE / "export_parquet_v200.py"),
                            "--core", CORE, "--out-dir", str(rebuilt)], check=True)
            self.assertEqual({p.name: digest(p) for p in rebuilt.iterdir()}, expected)


if __name__ == "__main__":
    unittest.main()
