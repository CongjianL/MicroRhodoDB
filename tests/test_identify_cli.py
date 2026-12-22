"""Seam 2: the command lines. `mrdb-identify` (python -m mrdb_identify) writes one verdict row per query;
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
    env = {**os.environ, "MRDB_DB": DB, "MRDB_TM": "none", "PYTHONPATH": os.path.join(REPO, "identify", "src")}
    subprocess.run([sys.executable, *args], cwd=cwd, env=env, check=True, capture_output=True)


def test_mrdb_identify_writes_one_verdict_row_per_query(tmp_path):
    out = tmp_path / "verdicts.tsv"
    run(["-m", "mrdb_identify", QUERIES, "-o", str(out), "--workdir", str(tmp_path / "w")], tmp_path)
    header, rows = read_tsv(out)
    nearest_header, nearest_rows = read_tsv(tmp_path / "verdicts_nearest.tsv")
    hits = [dict(zip(nearest_header, row)) for row in nearest_rows]
    assert any(h["query"] == "q_P02945" and h["rank"] == "1" and h["mrdb_acc"] == "MRDB000001" for h in hits)
    assert header[0] == "query" and set(VERDICT_COLUMNS) <= set(header)
    got = {r[0]: dict(zip(header, r)) for r in rows}
    assert {q: r["detection"] for q, r in got.items()} == {
        "q_A0A0G4E9A8": "rhodopsin_like_not_type_I", "q_A0A143YUX7": "heliorhodopsin",
        "q_A0ABR6K4I3": "type_I_rhodopsin", "q_P02945": "type_I_rhodopsin", "q_ubiquitin": "not_a_rhodopsin"}
    assert (got["q_P02945"]["clade_id"], got["q_P02945"]["function_hint"]) == ("MR_CLD3_B01", "proton_pump")
    assert got["q_P02945"]["identical_records"] == "MRDB000001:B0R5N9;MRDB000001:P02945"
    assert got["q_P02945"]["retinal_lysine_position"] == "229"
    assert got["q_P02945"]["tm_status"] == "not_run"
    assert got["q_ubiquitin"]["tm_status"] == "not_applicable"


def test_mrdb_search_keeps_its_columns_and_values_and_adds_the_verdict(tmp_path):
    out = tmp_path / "hits.tsv"
    run([os.path.join(REPO, "tools", "mrdb_search.py"), QUERIES, "-o", str(out), "--workdir", str(tmp_path / "w")],
        tmp_path)
    before_header, before = read_tsv(os.path.join(DATA, "mrdb_search_before.tsv"))
    header, rows = read_tsv(out)
    assert header[:len(before_header)] == before_header
    assert [r[:len(before_header)] for r in rows] == before
    assert header[len(before_header):] == VERDICT_COLUMNS


def test_mrdb_search_preserves_numeric_ids_in_its_nearest_report(tmp_path):
    from mrdb_identify.run import read_queries, write_fasta

    path = tmp_path / "queries.faa"
    write_fasta(path, {"123456": read_queries(QUERIES)[1]["q_P02945"]})
    out = tmp_path / "hits.tsv"
    run([os.path.join(REPO, "tools", "mrdb_search.py"), str(path), "-o", str(out), "--workdir", str(tmp_path / "w")],
        tmp_path)
    with out.open() as file:
        row, = csv.DictReader(file, delimiter="\t")
    assert (row["query"], row["membership_score"], row["nn_mrdb_acc"]) == ("123456", "0.9918", "MRDB000001")


SCHEMA = os.path.join(REPO, "web", "src", "data", "schemas", "identify-verdict.schema.json")


def test_mrdb_identify_json_validates_against_the_verdict_schema_and_names_its_provenance(tmp_path):
    import hashlib
    import json
    import sqlite3
    import jsonschema
    out = tmp_path / "verdicts.json"
    run(["-m", "mrdb_identify", QUERIES, "-o", str(tmp_path / "v.tsv"), "--json", str(out),
         "--workdir", str(tmp_path / "w")], tmp_path)
    doc = json.loads(out.read_text())
    jsonschema.validate(doc, json.load(open(SCHEMA)))
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    # the database's own release: the newest of the 'version' rows its release lineage carries
    versions = [r[0] for r in con.execute("select value from release_metadata where key = 'version'")]
    release = max(versions, key=lambda v: tuple(int(x) for x in v.split(".")))
    con.close()
    with open(DB, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    assert (doc["format"], doc["schema_version"]) == ("microrhododb-identify-verdicts", "1.2.0")
    assert (doc["dataset_release"], doc["database_sha256"]) == (release, sha)
    assert doc["bundle"] is None     # a checkout's release directory, not an identification bundle
    assert doc["tool"]["package"] == "mrdb-identify"
    assert doc["tool"]["package_version"] == "2.2.0"
    assert doc["tool"]["git_commit"] is None or len(doc["tool"]["git_commit"]) == 40
    assert [v["query"] for v in doc["verdicts"]] == ["q_A0A0G4E9A8", "q_A0A143YUX7", "q_A0ABR6K4I3", "q_P02945",
                                                      "q_ubiquitin"]
    br = doc["verdicts"][3]
    assert (br["detection"], br["clade_id"], br["function_hint"]) == ("type_I_rhodopsin", "MR_CLD3_B01", "proton_pump")
    assert [r["source_acc"] for r in br["identical_records"]] == ["B0R5N9", "P02945"]
    # Keep every existing field in the cross-language fixture identical to today's writer.
    fixture = json.load(open(os.path.join(REPO, "web", "tests", "fixtures", "identify", "verdicts_v1.7.0.json")))
    if release == "1.7.0":
        for k in ("format", "schema_version", "dataset_release", "database_sha256"):
            assert fixture[k] == doc[k]
        for verdict, earlier in zip(doc["verdicts"], fixture["verdicts"], strict=True):
            assert {k: verdict[k] for k in earlier} == earlier
        old = json.load(open(os.path.join(REPO, "web/tests/fixtures/identify/verdicts_v1.7.0.schema-1.1.0.json")))
        for verdict, earlier in zip(doc["verdicts"], old["verdicts"], strict=True):
            assert {k: verdict[k] for k in earlier} == earlier


def test_predicting_tm_helices_changes_only_tm_fields(tmp_path):
    import json

    executable = tmp_path / "tmhmm-2.0d"
    executable.write_text(
        '#!/bin/sh\n'
        '[ "$1" = "-short" ] || exit 1\n'
        "awk '/^>/ { print substr($0, 2), \"len=200 PredHel=7 Topology=o1-9i10-19o20-29i30-39o40-49i50-59o60-69i\" }' \"$2\"\n"
    )
    executable.chmod(0o755)
    for mode in ("none", "tmhmm"):
        run(["-m", "mrdb_identify", QUERIES, "-o", str(tmp_path / f"{mode}.tsv"),
             "--json", str(tmp_path / f"{mode}.json"), "--tm", mode, "--tmhmm", str(executable)], tmp_path)
    disabled, predicted = (json.loads((tmp_path / f"{mode}.json").read_text()) for mode in ("none", "tmhmm"))
    assert (tmp_path / "none_nearest.tsv").read_bytes() == (tmp_path / "tmhmm_nearest.tsv").read_bytes()
    for before, after in zip(disabled["verdicts"], predicted["verdicts"], strict=True):
        if after["query"] == "q_ubiquitin":
            assert after == before
            assert after["tm_status"] == "not_applicable"
        else:
            assert before["tm_status"] == "not_run"
            assert (after["tm_status"], after["tm_helices"], after["tm_predictor"], after["tm_note"]) == (
                "predicted", 7, "TMHMM 2.0d", None)
            assert {k: val for k, val in before.items() if not k.startswith("tm_")} == {
                k: val for k, val in after.items() if not k.startswith("tm_")}
