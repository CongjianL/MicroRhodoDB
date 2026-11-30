"""Seam 2: the command lines. `mrdb-identify` (python -m microrhododb.identify) writes one verdict row per query;
tools/mrdb_search.py keeps every column it wrote before identification existed, with identical values, and adds the
verdict columns.

Environment:
    MRDB_DB    release database (default releases/v1.7.0/db/microrhododb_v1.7.0.sqlite)

tests/data/identify/mrdb_search_before.tsv is the output of tools/mrdb_search.py at commit d59da1b (before
identification) on tests/data/identify/queries.faa against v1.6.2, whose v_master v1.7.0 keeps unchanged.
"""
import csv
import os
import shutil
import subprocess
import sys

import pytest

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(REPO, "tests", "data", "identify")
QUERIES = os.path.join(DATA, "queries.faa")
DB = os.environ.get("MRDB_DB", os.path.join(REPO, "releases/v1.7.0/db/microrhododb_v1.7.0.sqlite"))
TOOLS = ("hmmalign", "hmmsearch", "diamond", "mafft", "epa-ng")
VERDICT_COLUMNS = ["detection", "meets_member_score", "classification", "clade_id", "subclade_id", "placement_flag",
                   "function_hint", "hint_reference", "hint_identity", "hint_note", "identical_records"]

pytestmark = [
    pytest.mark.skipif(not os.path.exists(DB), reason=f"release database not found: {DB} (set MRDB_DB)"),
    pytest.mark.skipif(any(shutil.which(t) is None for t in TOOLS), reason="pinned tools not on PATH"),
]


def read_tsv(path):
    with open(path, newline="") as f:
        rows = list(csv.reader(f, delimiter="\t"))
    return rows[0], rows[1:]


def run(args, cwd):
    env = {**os.environ, "MRDB_DB": DB, "PYTHONPATH": os.path.join(REPO, "src")}
    subprocess.run([sys.executable, *args], cwd=cwd, env=env, check=True, capture_output=True)


def test_mrdb_identify_writes_one_verdict_row_per_query(tmp_path):
    out = tmp_path / "verdicts.tsv"
    run(["-m", "microrhododb.identify", QUERIES, "-o", str(out), "--workdir", str(tmp_path / "w")], tmp_path)
    header, rows = read_tsv(out)
    assert header[0] == "query" and set(VERDICT_COLUMNS) <= set(header)
    got = {r[0]: dict(zip(header, r)) for r in rows}
    assert {q: r["detection"] for q, r in got.items()} == {
        "q_A0A0G4E9A8": "rhodopsin_like_not_type_I", "q_A0A143YUX7": "heliorhodopsin",
        "q_A0ABR6K4I3": "type_I_rhodopsin", "q_P02945": "type_I_rhodopsin", "q_ubiquitin": "not_a_rhodopsin"}
    assert (got["q_P02945"]["clade_id"], got["q_P02945"]["function_hint"]) == ("MR_CLD3_B01", "proton_pump")
    assert got["q_P02945"]["identical_records"] == "MRDB000001:B0R5N9;MRDB000001:P02945"


def test_mrdb_search_keeps_its_columns_and_values_and_adds_the_verdict(tmp_path):
    out = tmp_path / "hits.tsv"
    run([os.path.join(REPO, "tools", "mrdb_search.py"), QUERIES, "-o", str(out), "--workdir", str(tmp_path / "w")],
        tmp_path)
    before_header, before = read_tsv(os.path.join(DATA, "mrdb_search_before.tsv"))
    header, rows = read_tsv(out)
    assert header[:len(before_header)] == before_header
    assert [r[:len(before_header)] for r in rows] == before
    assert header[len(before_header):] == VERDICT_COLUMNS
