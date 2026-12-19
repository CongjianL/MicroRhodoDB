"""Identification with merged rhodopsin domains (tools/rhodopsin_domains.py, docs/adr/0006).

Every step that reads a domain reads one selected domain: the report (bounds, score, coverage, retinal site), the
query alignment, nearest records and TM helices against every release, and from the v2.1 domain rules on
(run.domain_rules) also placement, the helix-C motif and E1 neighbours. Before v2.1 the selected domain is the one
holding the frozen best hit, so verdicts against v1.7.0 do not change; from v2.1 it is the best merged domain, and a
heliorhodopsin needs a lysine at the retinal site of one of its domains. No v2.1 release exists yet, so those tests
switch the rules on for the v1.7.0 release.

Release proteins (tests/data/domains/queries.faa, v1.7.0):
  MRDB001248  Type-I candidate, score 0.8598, domain split by HMMER at 26-116 / 130-272, not a tree tip
  MRDB004909  heliorhodopsin, MR_RT_003 outgroup tip, domain split at 8-169 / 207-313, lysine
  MRDB005035  heliorhodopsin without a lysine at the retinal site
  MRDB005070  heliorhodopsin whose lysine is in a second, overlapping hit (235-344), not in the best one
Constructed queries (tests/data/domains/constructed.faa, from the PR #43 review):
  tandem  MRDB000009 + MRDB001248: two Type-I domains; the first has the best single hit (112.1 bits), the second
          the best merged domain (258-504)
  mixed   MRDB000002 + MRDB004909: a Type-I domain (one 147.4-bit hit) and a heliorhodopsin domain in two pieces that
          sum to more
  tail    the last 30 residues of MRDB005070: one weak PF18761 hit and no domain
  helio_lysine_in_piece_MRDB005068  a heliorhodopsin domain in two pieces whose lysine (K339) is in the second piece,
          which hmmalign does not reach when the merged domain is aligned whole
  mixed_MRDB004996_MRDB000009  a lysine-less heliorhodopsin (the best single hit) fused to a Type-I domain with K426
Alignment (tests/data/domains/alignment.faa, v1.7.0), each its own nearest record: MRDB001392, whose hmmalign path
differs between the whole protein and its domain segment, and the repeated proteins MRDB003333 (PF01036, domain
594-789) and MRDB005071 (PF18761, 14-235), which are aligned as their selected domain.
"""
import sqlite3
from pathlib import Path

import pytest

from test_identify import DB, pytestmark  # noqa: F401
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline" / "v210"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from mrdb_identify import run
from mrdb_identify.bundle import dataset_release
from mrdb_identify.run import domain_rules, release_version, resolve, run_identification

DATA = Path(__file__).resolve().parent / "data" / "domains"
TANDEM, MIXED, TAIL = "tandem_MRDB000009_MRDB001248", "mixed_MRDB000002_MRDB004909", "MRDB005070_last30"
PIECE, HELIO_TYPEI = "helio_lysine_in_piece_MRDB005068", "mixed_MRDB004996_MRDB000009"


def identify(fasta, workdir, **opts):
    return run_identification(fasta, db_path=DB, threads=2, tm_mode="none", workdir=str(workdir), **opts)


def by_query(result):
    return {v.query.split()[0]: v for v in result.verdicts}


def alignment_rows(result, query, *, text=False):
    """{label: (start, aligned residues)} of one query's alignment block, or (start, row) with `text`."""
    rows = {}
    for block in result.alignment_fasta.split(">")[1:]:
        head, sequence = block.split("\n", 1)
        name, rest = head.split("|", 1)
        if name == query:
            label, start = rest.split(" start=")
            sequence = sequence.replace("\n", "")
            rows[label] = (int(start), sequence if text else sum(c.isupper() for c in sequence))
    return rows


def trimmed(workdir):
    lines = (Path(workdir) / "place" / "q.dom_coords.tsv").read_text().splitlines()
    return [tuple(map(int, line.split("\t")[-2:])) for line in lines[1:]]


@pytest.fixture(scope="module")
def release_rules(tmp_path_factory):
    return by_query(identify(DATA / "queries.faa", tmp_path_factory.mktemp("release")))


@pytest.fixture(scope="module")
def v21_rules(tmp_path_factory):
    workdir = tmp_path_factory.mktemp("v21")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(run, "domain_rules", lambda bundle: True)
        return by_query(identify(DATA / "queries.faa", workdir)), workdir


@pytest.fixture(scope="module")
def constructed(tmp_path_factory):
    out = {}
    for rules in ("release", "v21"):
        workdir = tmp_path_factory.mktemp(f"constructed_{rules}")
        with pytest.MonkeyPatch.context() as mp:
            if rules == "v21":
                mp.setattr(run, "domain_rules", lambda bundle: True)
            out[rules] = identify(DATA / "constructed.faa", workdir, include_alignment=True), workdir
    return out


@pytest.fixture(scope="module")
def aligned(tmp_path_factory):
    out = {}
    for rules in ("release", "v21"):
        with pytest.MonkeyPatch.context() as mp:
            if rules == "v21":
                mp.setattr(run, "domain_rules", lambda bundle: True)
            out[rules] = identify(DATA / "alignment.faa", tmp_path_factory.mktemp(f"aligned_{rules}"),
                                  include_alignment=True)
    return out


# ---------------------------------------------------------------------------------------------- release detection

def metadata_db(path, script):
    with sqlite3.connect(path) as con:
        con.executescript(script)
    return run.Bundle(scorer_root=path.parent, refpkg=path.parent, db=path)


def test_releases_before_v21_keep_their_rules(tmp_path):
    assert release_version(DB) == (1, 7, 0)          # its release_metadata also keeps the 1.6.0 row
    assert domain_rules(resolve(db_path=DB)) is False
    slim = metadata_db(tmp_path / "slim.sqlite", "CREATE TABLE release_metadata (release TEXT, key TEXT, value TEXT);"
                       "INSERT INTO release_metadata VALUES ('2.0.1', 'version', '2.0.1'),"
                       " ('2.1.0', 'version', '2.1.0')")
    core = metadata_db(tmp_path / "core.sqlite", "CREATE TABLE release_metadata (key TEXT PRIMARY KEY, value TEXT);"
                       "INSERT INTO release_metadata VALUES ('version', '2.1.0')")
    assert domain_rules(slim) is domain_rules(core) is True


def test_provenance_names_the_newest_release_in_either_layout(tmp_path):
    slim = metadata_db(tmp_path / "slim.sqlite", "CREATE TABLE release_metadata (release TEXT, key TEXT, value TEXT);"
                       "INSERT INTO release_metadata VALUES ('1.9.0', 'version', '1.9.0'),"
                       " ('1.10.0', 'version', '1.10.0')")
    core = metadata_db(tmp_path / "core.sqlite", "CREATE TABLE release_metadata (key TEXT PRIMARY KEY, value TEXT);"
                       "INSERT INTO release_metadata VALUES ('version', '2.1.0')")
    assert (dataset_release(slim.db), release_version(slim.db)) == ("1.10.0", (1, 10, 0))
    assert dataset_release(core.db) == "2.1.0"
    assert dataset_release(DB) == "1.7.0"


@pytest.mark.parametrize("script", [
    "CREATE TABLE release_metadata (key TEXT PRIMARY KEY, value TEXT)",
    "CREATE TABLE release_metadata (key TEXT PRIMARY KEY, value TEXT); INSERT INTO release_metadata VALUES "
    "('version', NULL)",
    "CREATE TABLE release_metadata (key TEXT PRIMARY KEY, value TEXT); INSERT INTO release_metadata VALUES "
    "('version', '2.1')",
    "CREATE TABLE other (x)",
])
def test_a_release_that_cannot_be_read_is_refused(tmp_path, script):
    with pytest.raises(ValueError):
        domain_rules(metadata_db(tmp_path / "bad.sqlite", script))


# ------------------------------------------------------------------------------------------------ release proteins

def test_the_report_shows_the_merged_domain(release_rules):
    v = release_rules["MRDB004909"]
    assert (v.domain_start, v.domain_end, v.domain_score) == (8, 313, 205.5)   # both pieces, as record_domain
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


def test_v21_reports_the_heliorhodopsin_lysine_it_checks(release_rules, v21_rules):
    """Before v2.1 a heliorhodopsin's lysine is not part of identification and not reported; from v2.1 the report
    shows it: the selected domain's (MRDB004909), the one a second domain carries (MRDB005070), or none."""
    found, _ = v21_rules
    lysine = {q: (v.retinal_lysine, v.retinal_lysine_position) for q, v in found.items() if q != "MRDB001248"}
    assert lysine == {"MRDB004909": (True, 301), "MRDB005035": (False, None), "MRDB005070": (True, 333)}
    assert all(release_rules[q].retinal_lysine is None for q in lysine)


def test_v21_places_the_merged_domain(v21_rules):
    found, workdir = v21_rules
    assert trimmed(workdir) == [(11, 287)]   # 26-272 +/- 15; the v1.5 trim keeps 115-287
    assert found["MRDB001248"].detection == "type_I_rhodopsin"


# --------------------------------------------------------------------------------------------- constructed queries

def test_release_rules_read_the_domain_of_the_frozen_best_hit(constructed):
    """Against v1.7.0 a tandem query keeps the domain its verdict was made from, and its alignment is not empty."""
    result, _ = constructed["release"]
    v = by_query(result)[TANDEM]
    assert (v.domain_start, v.domain_end, v.retinal_lysine_position) == (2, 218, 205)
    assert v.helixC_motif == "DSY" and all(2 <= p <= 218 for p in v.motif_positions)
    rows = alignment_rows(result, TANDEM)
    assert rows["query"] == (2, 209) and rows["bacteriorhodopsin"][1] > 200


def test_v21_reads_one_selected_domain_everywhere(constructed):
    """From v2.1 the tandem query's best merged domain is the second repeat: the report, retinal site, alignment,
    nearest records, motif and placement all read it (the whole-protein motif is DSY, from the first repeat)."""
    result, workdir = constructed["v21"]
    v = by_query(result)[TANDEM]
    assert (v.domain_start, v.domain_end, v.domain_score, v.retinal_lysine_position) == (258, 504, 116.8, 490)
    assert (v.helixC_motif, v.motif_positions) == ("DTD", (343, 365, 372))
    assert v.nearest_records[0].mrdb_acc == "MRDB001248"
    rows = alignment_rows(result, TANDEM)
    assert rows["query"][0] == 258 and rows["query"][1] > 200
    assert trimmed(workdir) == [(243, 519), (13, 261)]


def test_v21_places_the_domain_of_the_detected_family(constructed):
    """A Type-I query with a stronger (summed) heliorhodopsin domain is placed and motif-read on its PF01036 domain."""
    result, workdir = constructed["v21"]
    v = by_query(result)[MIXED]
    assert (v.detection, v.domain_model, v.domain_start, v.domain_end, v.helixC_motif) == (
        "type_I_rhodopsin", "PF01036", 28, 246, "DTE")
    assert trimmed(workdir)[1] == (13, 261)


def test_v21_heliorhodopsin_without_any_domain_is_not_one(constructed):
    """The fragment's whole-protein alignment puts a lysine at the site, but it has no domain to carry it."""
    assert by_query(constructed["release"][0])[TAIL].detection == "heliorhodopsin"
    assert by_query(constructed["v21"][0])[TAIL].detection == "rhodopsin_like_not_type_I"


# ------------------------------------------------------------------------------------------------------ alignment

@pytest.mark.parametrize("rules", ["release", "v21"])
def test_a_query_aligns_as_its_identical_record_does(aligned, rules):
    """A query and its identical record get the same row. A protein with one domain is aligned whole, as its
    nearest records are (cutting MRDB001392 to its domain moves its D96 column, and its motif agrees with the
    record's); a repeated protein is aligned as its selected domain, and so is its identical record."""
    result = aligned[rules]
    found = by_query(result)
    starts = {"MRDB001392": 50, "MRDB003333": 594, "MRDB005071": 14}
    for query, v in found.items():
        assert v.nearest_records[0].mrdb_acc == query and v.nearest_records[0].identity == 1.0
        rows = alignment_rows(result, query, text=True)
        assert rows["query"] == rows[query] and rows["query"][0] == starts[query] == v.domain_start, query
    assert found["MRDB001392"].helixC_motif == "LL-"


def test_v21_reads_a_heliorhodopsin_lysine_from_the_piece_that_covers_the_site(constructed):
    assert by_query(constructed["release"][0])[PIECE].detection == "heliorhodopsin"
    v = by_query(constructed["v21"][0])[PIECE]
    assert (v.detection, v.retinal_lysine, v.retinal_lysine_position) == ("heliorhodopsin", True, 339)


def test_v21_a_type_i_lysine_does_not_make_a_heliorhodopsin(constructed):
    assert by_query(constructed["release"][0])[HELIO_TYPEI].detection == "heliorhodopsin"
    v = by_query(constructed["v21"][0])[HELIO_TYPEI]
    assert (v.detection, v.domain_model, v.retinal_lysine) == ("rhodopsin_like_not_type_I", "PF18761", False)


def test_v21_e1_neighbours_read_the_selected_domain(constructed):
    """The E1 search reads the selected domain +/- 15 from v2.1 (the second repeat of the tandem query), and the
    whole protein before."""
    seq = next(line for line in (DATA / "constructed.faa").read_text().split(">") if line.startswith(TANDEM))
    seq = "".join(seq.splitlines()[1:])
    for rules, expected in (("release", seq), ("v21", seq[242:519])):
        _, workdir = constructed[rules]
        e1 = (Path(workdir) / "e1_queries.faa").read_text().split(">")[1].splitlines()
        assert e1[1] == expected, rules


# ------------------------------------------------------------------------------- v2.1 parity with curated records

def signed(field, table="membership"):
    """{mrdb_acc: new value} of one field in the signed v2.1.0 decisions."""
    import csv
    path = Path(__file__).resolve().parents[1] / "curation" / "v210" / "curation_v210_signed.tsv"
    with path.open(newline="") as f:
        return {r["mrdb_acc"]: r["new_value"] for r in csv.DictReader(f, delimiter="\t")
                if (r["table_name"], r["field"]) == (table, field)}


@pytest.fixture(scope="module")
def parity(tmp_path_factory):
    """v2.1 rules on records whose calls the signed decisions correct; the curated sites come from the decisions'
    exception file, as a v2.1.0 release's record_domain carries them."""
    import record_domain
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(run, "domain_rules", lambda bundle: True)
        mp.setattr(run, "curated_sites", lambda db: record_domain.read_exceptions())
        return by_query(identify(DATA / "parity.faa", tmp_path_factory.mktemp("parity"), nearest=None))


def test_v21_queries_score_as_their_corrected_records(parity):
    """A query identical to a corrected record gets the record's new score: its lysine is read from the domains of its
    primary model (MRDB000146 K232 and MRDB000425 K167 in a later piece; decisions V210-D1), from its call domain
    (MRDB001935 domain 2, K603; V210-D3), or from a curated site (MRDB005113 K329; V210-D2)."""
    score = signed("membership_score")
    assert {q: v.membership_score for q, v in parity.items()} == {q: float(score[q]) for q in parity}
    v = parity["MRDB001935"]
    assert (v.detection, v.domain_start, v.domain_end, v.retinal_lysine_position) == ("type_I_rhodopsin", 385, 615, 603)
    assert v.helixC_motif == signed("helixc_motif", "function_call")["MRDB001935"] == "DVQ"
    assert (parity["MRDB005113"].detection, parity["MRDB005113"].retinal_lysine_position) == ("heliorhodopsin", 329)


def test_curated_sites_come_from_a_v21_record_domain(tmp_path):
    from mrdb_identify.run import curated_sites
    assert curated_sites(DB) == {}                      # v1.7.0 has no record_domain
    db = tmp_path / "v210.sqlite"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE record_domain (mrdb_acc TEXT, model TEXT, retinal_site_residue TEXT, "
                    "retinal_site_position INTEGER, site_source TEXT)")
        con.executemany("INSERT INTO record_domain VALUES (?, ?, ?, ?, ?)", [
            ("MRDB005113", "PF18761", "K", 329, "curated"), ("MRDB000001", "PF01036", "K", 229, "alignment")])
    assert curated_sites(db) == {"MRDB005113": ("PF18761", "K", 329)}
