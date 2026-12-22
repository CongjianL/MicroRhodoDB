"""PR-5 / Gate G5 scientific regression tests for the Statistics, Evidence, Watchlist, Search and Downloads pages.

Run from the repository root:
    pytest -q tests/test_web_pr5.py

Every statistic the website charts is read from web/public/data/v2.2.0 (the files the browser loads) and
re-derived here from the read-only v2.2.0 SQLite, with independent hand-written queries for the frozen G5
targets. Nothing is recomputed by the website itself: these tests guard the exporter and the committed copy.
"""
import collections
import csv
import hashlib
import re
import json
import os
import sqlite3
from pathlib import Path

import pytest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web/scripts"))
import summary_reconcile as R  # noqa: E402

REPO = Path(os.environ.get("MRDB_REPO", ".")).resolve()
DB = Path(os.environ.get("MRDB_DB200") or os.environ.get("MRDB_DB", REPO / "releases/v2.2.0/db/microrhododb_v2.2.0.sqlite"))
DATA = REPO / "web/public/data/v2.2.0"
DB_SHA = "c1f31709cdc6d0ac7d66963db01acc9064e781324fd623cef19e2b3bb54f4f24"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load(name):
    return json.loads((DATA / name).read_text())


@pytest.fixture(scope="module")
def con():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    yield c
    c.close()


@pytest.fixture(scope="module")
def summary():
    return load("summary.json")


def one(con, sql, *a):
    return con.execute(sql, a).fetchone()[0]


def test_database_is_the_frozen_release():
    assert sha(DB) == DB_SHA


def test_frozen_g5_targets(con, summary):
    m = {x["id"]: x["value"] for x in summary["metrics"]}
    # independent queries, not the stored SQL
    assert one(con, "SELECT COUNT(*) FROM record") == m["records_total"] == 5299
    assert one(con, "SELECT COUNT(*) FROM record WHERE is_engineered = 0") == m["records_counted"] == 5292
    assert one(con, "SELECT COUNT(*) FROM record WHERE is_engineered = 1") == m["records_engineered"] == 7
    assert one(con, "SELECT COUNT(DISTINCT mrdb_acc) FROM record") == m["mrdb_accessions"] == 5299
    assert one(con, "SELECT COUNT(*) FROM record JOIN function_call USING (mrdb_acc) WHERE evidence_level = 'E1' AND is_engineered = 0") == m["e1_counted"] == 117
    assert one(con, "SELECT COUNT(*) FROM record JOIN function_call USING (mrdb_acc) WHERE evidence_level = 'E1'") == m["e1_total"] == 120
    assert one(con, "SELECT COUNT(*) FROM watchlist_candidate") == m["watchlist"] == 181
    assert m["members_candidates"] == 4339 and m["clade_confident_members_candidates"] == 3727
    assert m["typeI_members"] + m["typeI_candidates"] == m["members_candidates"]


def test_every_stored_sql_reproduces_the_exported_value(con, summary):
    """The 'How this is counted' SQL shown on each chart reproduces the charted numbers exactly.

    PR-5a: keyed comparison (web/scripts/summary_reconcile.py) -- exact key sets including null categories,
    value per key, duplicate keys rejected; the former sorted-value comparison could not detect swapped
    category counts (see tests/test_web_pr5a.py for the mutation tests)."""
    res = R.reconcile(con, summary, REPO)
    bad = [(r["id"], r["problems"]) for r in res if not r["ok"]]
    assert bad == []
    assert R.counts(res) == (59, 1)


def test_distributions_sum_to_their_denominators(summary):
    dens = summary["denominators"]
    for d in summary["distributions"]:
        tot = sum(i["value"] for i in d["items"])
        assert tot == d["total"] == d["denominator"]["value"], d["id"]
        assert dens[d["denominator"]["id"]]["value"] == d["denominator"]["value"], d["id"]
    for x in summary["crosstabs"]:
        assert sum(c["value"] for c in x["cells"]) == x["denominator"]["value"] == 5292, x["id"]


# v2.2.0: signed experimental calls on counted records that are not Type-I members (10 candidates, 2 heliorhodopsins)
SIGNED_NON_MEMBERS = {"MRDB000043": "E2", "MRDB000354": "E1", "MRDB001719": "E1", "MRDB001870": "E1", "MRDB001871": "E1",
                      "MRDB001983": "E1", "MRDB001984": "E1", "MRDB001985": "E1", "MRDB004541": "E2", "MRDB004553": "E1",
                      "MRDB004910": "E1", "MRDB005087": "E1"}


def test_evidence_and_membership_are_separate_axes(con, summary):
    """Among counted records, members carry E1-E5; the rules give non-members E5, and only a signed decision gives one an
    experimental call (v2.2.0). Evidence never upgrades membership: the engineered E1 construct stays typeI_candidate."""
    x = next(c for c in summary["crosstabs"] if c["id"] == "evidence_by_membership_group_counted")
    by_row = collections.defaultdict(dict)
    for c in x["cells"]:
        by_row[c["row"]][c["col"]] = c["value"]
    assert by_row["member"]["E1"] == 107
    above = sum(v for row, cols in by_row.items() if row != "member" for col, v in cols.items() if col != "E5")
    assert above == len(SIGNED_NON_MEMBERS)
    found = dict(con.execute("""SELECT mrdb_acc, evidence_level FROM membership v JOIN function_call USING (mrdb_acc) JOIN record USING (mrdb_acc) JOIN status_definition s ON s.status = v.membership_status
                       WHERE s.status_group <> 'member' AND evidence_level <> 'E5' AND is_engineered = 0""").fetchall())
    assert found == SIGNED_NON_MEMBERS
    with open(REPO / "curation/v220/curation_v220_signed.tsv", newline="") as fh:
        signed = {(r["mrdb_acc"], r["new_value"]) for r in csv.DictReader(fh, delimiter="\t")
                  if r["table_name"] == "function_call" and r["field"] == "evidence_level"}
    assert set(found.items()) <= signed
    eng = con.execute("""SELECT representative_source_acc, v.membership_status FROM membership v JOIN function_call USING (mrdb_acc) JOIN record USING (mrdb_acc) JOIN status_definition s
                         ON s.status = v.membership_status WHERE s.status_group <> 'member' AND evidence_level = 'E1' AND is_engineered = 1
                         ORDER BY 1""").fetchall()
    # A0ABF7PQA2 (KCR1 C110A) is E5 since v2.2.0: the wild-type measurements it rested on belong to MRDB003606
    assert eng == [("A0ABF7PQ84", "typeI_candidate")]
    assert one(con, "SELECT SUM(is_engineered) FROM source_entry JOIN record USING (mrdb_acc) WHERE source_acc IN ('A0ABF7PQ84', 'A0ABF7PQA2')") == 2


def test_watchlist_is_isolated(con):
    w = load("watchlist.json")
    assert len(w["candidates"]) == 181
    forbidden = {"membership_status", "membership_score", "evidence_level", "mrdb_acc", "func_class", "clade_id"}
    for c in w["candidates"]:
        assert not (forbidden & set(c)), c["identifier"]
    corpus = {r[0] for r in con.execute("SELECT source_acc FROM source_entry")}
    resolved = {c["resolved_accession"] for c in w["candidates"] if c.get("resolved_accession")}
    assert not (resolved & corpus), sorted(resolved & corpus)[:5]
    # watchlist entries never appear in the records index the corpus pages use
    idx = load("records-index.json")
    cols = idx["columns"] if isinstance(idx, dict) and "columns" in idx else None
    rows = idx["rows"] if cols else idx
    accs = {r[cols.index("source_acc")] if cols else r["source_acc"] for r in rows}
    assert len(accs) == 5466 and not (resolved & accs)


def test_downloads_checksums_match_files_on_disk():
    d = load("downloads.json")
    assets = d["release_files"]
    assert len(assets) == len({f["path"] for f in assets}) == 7
    pins = (REPO / "BINARIES.md").read_text()
    audit = Path(os.getenv("MRDB_AUDIT200") or os.getenv("MRDB_AUDIT") or DB.with_name("microrhododb_v2.2.0_audit.sqlite"))
    for f in assets:
        assert not f["in_git_at_tag"]
        assert f"| `releases/v2.2.0/{f['path']}` | {f['bytes']} | `{f['sha256']}` |" in pins
        assert f["url"].endswith("/releases/download/v2.2.0/" + Path(f["path"]).name)
        path = DB.parent.parent / f["path"]
        if path.name == DB.name:
            path = DB
        elif path.name == audit.name:
            path = audit
        if path.exists() or path in (DB, audit):
            assert sha(path) == f["sha256"] and path.stat().st_size == f["bytes"]
    for f in d["refpkg_files"]:
        assert sha(REPO / "refpkg/MR_RT_005" / f["path"]) == f["sha256"], f["path"]
    for f in d["repository_documents"]:
        assert sha(REPO / f["path"]) == f["sha256"], f["path"]
    for f in d["website_derived"]:
        assert (DATA / f["path"]).exists(), f["path"]
    assert d["citation"].get("doi") in (None, "")


def test_sequence_search_golden_is_pinned_to_the_frozen_legacy_search():
    """The golden file was generated from the unmodified legacy site/app.js + site/data.js. Regenerating it
    (node web/scripts/legacy_seqsearch_golden.mjs --check, slow) is a manual validation step; the browser
    worker is compared case by case against this file in web/tests/unit/seqsearch.test.ts."""
    g = json.loads((REPO / "tests/data/web_seqsearch_golden_v160.json").read_text())
    assert g["site_app_js_sha256"] == sha(REPO / "site/app.js")
    assert g["site_data_js_sha256"] == sha(REPO / "site/data.js")
    assert len(g["cases"]) == 13
    top = next(c for c in g["cases"] if c["query_id"] == "P02945")["hits"][0]
    assert top["source_acc"] == "P02945" and top["identity"] == 1.0


def test_browser_never_claims_the_official_score():
    """Search/Methods/Help state that the browser search does not compute the membership score."""
    src = (REPO / "web/src/pages/SearchPage.tsx").read_text()
    assert "does not compute the official membership score" in src
    for p in (REPO / "web/src").rglob("*.tsx"):
        t = p.read_text().lower()
        # negated statements ("never computes", "does not compute") are allowed; affirmative claims are not
        assert not re.search(r"(?<!never )(?<!not )computes the official membership score", t), p
