"""Identification with merged rhodopsin domains (tools/rhodopsin_domains.py).

Against every release, the reported domain is the merged domain, and nearest records and TM helices read it. Verdicts
change only against releases built with the v2.1 domain rules (run.domain_rules): the merged trim for placement,
motif and E1 neighbours from the domain, and a heliorhodopsin needs its retinal lysine. No such release exists yet, so
those tests switch the rules on for the v1.7.0 release.

Queries (tests/data/domains/queries.faa, v1.7.0 proteins):
  MRDB001248  Type-I candidate, score 0.8598, domain split by HMMER at 26-116 / 130-272, not a tree tip
  MRDB004909  heliorhodopsin, MR_RT_003 outgroup tip, domain split at 8-169 / 207-313, lysine
  MRDB005035  heliorhodopsin without a lysine at the retinal site
  MRDB005070  heliorhodopsin whose lysine is in a second, overlapping hit (235-344), not in the best one
"""
import sqlite3
from pathlib import Path

import pytest

from test_identify import DB, pytestmark  # noqa: F401
from mrdb_identify import run
from mrdb_identify.run import domain_rules, resolve, run_identification

QUERIES = Path(__file__).resolve().parent / "data" / "domains" / "queries.faa"


def verdicts(**opts):
    result = run_identification(QUERIES, db_path=DB, threads=2, tm_mode="none", **opts)
    return {v.query.split()[0]: v for v in result.verdicts}


@pytest.fixture(scope="module")
def release_rules():
    return verdicts()


@pytest.fixture(scope="module")
def v21_rules(tmp_path_factory):
    workdir = tmp_path_factory.mktemp("v21")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(run, "domain_rules", lambda bundle: True)
        return verdicts(workdir=str(workdir)), workdir


def test_releases_before_v21_keep_their_rules(tmp_path):
    assert domain_rules(resolve(db_path=DB)) is False
    db = tmp_path / "v210.sqlite"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE release_metadata (release TEXT, key TEXT, value TEXT)")
        con.execute("INSERT INTO release_metadata VALUES ('2.1.0', 'version', '2.1.0')")
    assert domain_rules(run.Bundle(scorer_root=tmp_path, refpkg=tmp_path, db=db)) is True


def test_the_report_shows_the_merged_domain(release_rules):
    assert (release_rules["MRDB004909"].domain_start, release_rules["MRDB004909"].domain_end) == (8, 313)
    assert (release_rules["MRDB001248"].domain_start, release_rules["MRDB001248"].domain_end) == (26, 272)


def test_release_verdicts_are_the_records_calls(release_rules):
    """v1.7.0: every PF18761-primary query is a heliorhodopsin, as the records are."""
    assert {q: v.detection for q, v in release_rules.items()} == {
        "MRDB001248": "type_I_rhodopsin", "MRDB004909": "heliorhodopsin", "MRDB005035": "heliorhodopsin",
        "MRDB005070": "heliorhodopsin"}
    assert release_rules["MRDB001248"].helixC_motif == "DTD"


def test_v21_heliorhodopsin_needs_a_retinal_lysine_in_some_domain(v21_rules):
    found, _ = v21_rules
    assert found["MRDB005035"].detection == "rhodopsin_like_not_type_I"
    assert found["MRDB005070"].detection == "heliorhodopsin"   # the lysine is in its second hit
    assert found["MRDB004909"].detection == "heliorhodopsin"


def test_v21_places_and_reads_the_motif_from_the_merged_domain(v21_rules, release_rules):
    found, workdir = v21_rules
    coords = (workdir / "place" / "q.dom_coords.tsv").read_text().splitlines()
    assert len(coords) == 2   # the one Type-I query
    assert coords[1].split("\t")[-2:] == ["11", "287"]   # 26-272 +/- 15; the v1.5 trim keeps 115-287
    assert found["MRDB001248"].detection == "type_I_rhodopsin"
    assert found["MRDB001248"].helixC_motif == release_rules["MRDB001248"].helixC_motif == "DTD"
    assert found["MRDB001248"].motif_positions == release_rules["MRDB001248"].motif_positions
