"""Rhodopsin domains from PF01036 / PF18761 hits (tools/rhodopsin_domains.py) and the v2.1 build steps that use them
(pipeline/v210/). The hit coordinates in the pure tests are the real HMMER hits of the records named, at the fixed
search space; the tool-based tests run HMMER on tests/data/domains/records.faa (those records, from v2.0.1)."""
import csv
import json
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "pipeline" / "v210"))
sys.path.insert(0, str(REPO / "pipeline" / "v140"))
import rhodopsin_domains as rd  # noqa: E402

HMM_DIR = REPO / "refpkg" / "MR_RT_003" / "hmm"
RECORDS = REPO / "tests" / "data" / "domains" / "records.faa"
needs_hmmer = pytest.mark.skipif(any(shutil.which(t) is None for t in ("hmmsearch", "hmmalign")),
                                 reason="HMMER not on PATH")


def hit(model, env, hmm, bits, i_evalue=1e-10):
    return rd.Hit(model, env[0], env[1], hmm[0], hmm[1], bits, i_evalue)


def spans(domains):
    return [(d.model, d.env_from, d.env_to, d.n_pieces) for d in domains]


# ------------------------------------------------------------------------------------------------ logical domains

def test_one_hit_is_one_domain():
    (d,) = rd.logical_domains([hit("PF01036", (20, 243), (3, 222), 250.1)])
    assert (d.env_from, d.env_to, d.n_pieces, d.hmm_cov) == (20, 243, 1, round(220 / 224, 4))


def test_pieces_of_one_domain_are_merged():
    """MRDB004909, an MR_RT_003 outgroup tip that the v1.5 trim cut to 8-169: HMMER splits its domain at TM5."""
    hits = [hit("PF18761", (8, 169), (1, 143), 117.4, 1.9e-34), hit("PF18761", (207, 313), (145, 241), 88.1, 1.6e-25)]
    (d,) = rd.logical_domains(hits)
    assert (d.env_from, d.env_to, d.n_pieces, d.hmm_cov, d.bits) == (8, 313, 2, round(240 / 242, 4), 205.5)


def test_tandem_domains_stay_separate():
    """MRDB001935: two complete PF01036 domains; the lysine is in the second."""
    hits = [hit("PF01036", (13, 241), (4, 218), 96.2), hit("PF01036", (385, 615), (4, 218), 92.7)]
    ds = rd.logical_domains(hits)
    assert spans(ds) == [("PF01036", 13, 241, 1), ("PF01036", 385, 615, 1)]
    assert rd.primary(ds) is ds[0]


def test_hits_that_cover_the_model_again_start_a_new_domain():
    """MRDB002741 (Channelopsin 1): an exact internal repeat; the second hit re-covers states 139-223."""
    hits = [hit("PF01036", (25, 175), (93, 223), 96.7), hit("PF01036", (190, 279), (139, 223), 61.1)]
    assert len(rd.logical_domains(hits)) == 2


def test_a_pf18761_piece_reaching_the_site_may_overlap_more():
    """MRDB005070: the second piece re-covers states 151-204 (54 shared states) but is the part with the retinal site
    (230) after a piece that ends before it, within 380 residues; it continues the domain (curation decision V210-D4).
    The exception does not apply to PF01036, beyond 64 shared states or 380 residues, to a weak second piece, or when
    the first piece already reaches the site."""
    first, second = hit("PF18761", (7, 228), (6, 204), 60.4), hit("PF18761", (235, 344), (151, 240), 34.1, 4.9e-9)
    assert spans(rd.logical_domains([first, second])) == [("PF18761", 7, 344, 2)]
    for variant in ([hit("PF01036", (7, 228), (6, 204), 60.4), hit("PF01036", (235, 344), (151, 224), 34.1)],
                    [first, hit("PF18761", (235, 344), (140, 240), 34.1)],              # 65 shared states
                    [first, hit("PF18761", (300, 420), (151, 240), 34.1)],              # spans 414 residues
                    [first, hit("PF18761", (235, 344), (151, 240), 9.0, 0.02)],         # weak second piece
                    [hit("PF18761", (7, 300), (6, 232), 80.0), hit("PF18761", (305, 400), (190, 240), 30.0)]):
        assert all(d.n_pieces == 1 for d in rd.logical_domains(variant)), variant


def test_a_weak_piece_extends_a_domain_but_is_never_one_alone():
    """MRDB005189 (3,449 aa): the 10.4-bit piece continues the 48.9-bit hit along the model."""
    strong = hit("PF18761", (1190, 1308), (48, 144), 48.9, 1.5e-13)
    weak = hit("PF18761", (1368, 1499), (127, 236), 10.4, 0.084)
    (d,) = rd.logical_domains([strong, weak])
    assert (d.env_from, d.env_to, d.n_pieces) == (1190, 1499, 2)
    assert rd.logical_domains([weak]) == []


def test_pieces_far_apart_are_not_merged():
    """MRDB002213 (HERC1, a decoy): two weak hits 293 residues apart are not one domain."""
    hits = [hit("PF01036", (12, 104), (75, 167), 28.2, 3.4e-7), hit("PF01036", (397, 467), (165, 219), 16.6, 1.2e-3)]
    assert spans(rd.logical_domains(hits)) == [("PF01036", 12, 104, 1)]


def test_at_most_max_gap_residues_may_lie_between_two_pieces():
    def pieces(gap):   # `gap` residues between the pieces
        return [hit("PF01036", (1, 100), (3, 110), 60.0), hit("PF01036", (101 + gap, 200 + gap), (111, 222), 50.0)]
    assert [len(rd.logical_domains(pieces(g))) for g in (rd.MAX_GAP - 1, rd.MAX_GAP, rd.MAX_GAP + 1)] == [1, 1, 2]


def test_pieces_must_move_forward_in_sequence_and_model():
    """A hit starting earlier in the model, or ending inside the previous hit, does not continue it."""
    earlier_in_model = [hit("PF01036", (10, 50), (100, 110), 10.0, 1e-2), hit("PF01036", (60, 260), (95, 220), 150.0)]
    nested = [hit("PF01036", (10, 200), (3, 120), 90.0), hit("PF01036", (50, 180), (110, 200), 20.0)]
    assert spans(rd.logical_domains(earlier_in_model)) == [("PF01036", 60, 260, 1)]
    assert spans(rd.logical_domains(nested)) == [("PF01036", 10, 200, 1)]


def test_the_retinal_site_is_read_from_the_piece_that_covers_it():
    """MRDB005068: the second piece (model 139-240) covers match state 230; a one-piece domain is its own piece."""
    (d,) = rd.logical_domains([hit("PF18761", (12, 231), (6, 140), 47.8), hit("PF18761", (213, 350), (139, 240), 28.4)])
    assert (rd.site_piece(d).env_from, rd.site_piece(d).env_to) == (213, 350)
    (short,) = rd.logical_domains([hit("PF01036", (20, 200), (3, 180), 80.0)])   # does not reach 210: nearest piece
    assert rd.site_piece(short) is short.pieces[0]


def test_hits_below_the_piece_score_are_ignored():
    hits = [hit("PF01036", (20, 150), (3, 120), 80.0), hit("PF01036", (160, 240), (121, 222), 1.5)]
    assert spans(rd.logical_domains(hits)) == [("PF01036", 20, 150, 1)]


def test_the_better_model_keeps_a_region_both_models_cover():
    hits = [hit("PF01036", (10, 230), (3, 220), 40.0), hit("PF18761", (12, 240), (2, 240), 90.0),
            hit("PF01036", (400, 620), (3, 220), 120.0)]
    assert spans(rd.logical_domains(hits)) == [("PF18761", 12, 240, 1), ("PF01036", 400, 620, 1)]


def test_the_primary_domain_is_of_the_model_with_the_best_single_hit():
    """A Type-I domain (one 147.4-bit hit) and a heliorhodopsin domain in two pieces (202.2 bits summed) in one protein
    (MRDB000002 followed by MRDB004909): the frozen scorer detects it by its best single hit, PF01036, so the primary
    domain, which placement and the motif read, is the PF01036 one."""
    hits = [hit("PF01036", (28, 246), (3, 223), 147.4, 1.2e-43), hit("PF18761", (258, 419), (1, 143), 115.6, 6.7e-34),
            hit("PF18761", (457, 563), (145, 241), 86.6, 4.6e-25)]
    ds = rd.logical_domains(hits)
    assert spans(ds) == [("PF01036", 28, 246, 1), ("PF18761", 258, 563, 2)]
    assert rd.primary_model(ds) == "PF01036"
    assert rd.primary(ds) is ds[0]


def test_a_region_two_models_cover_goes_to_the_better_single_hit():
    """The pieces of a PF18761 domain sum to more than the single PF01036 hit over the same residues, but the PF01036
    hit is the better single hit, as the frozen scorer's model choice."""
    hits = [hit("PF01036", (10, 240), (3, 220), 100.0), hit("PF18761", (12, 120), (2, 120), 70.0),
            hit("PF18761", (125, 240), (125, 240), 60.0)]
    assert spans(rd.logical_domains(hits)) == [("PF01036", 10, 240, 1)]


def test_the_call_domain_is_the_best_domain_with_a_retinal_lysine():
    """MRDB001935: domain 1 scores higher but has R229; the call is made from domain 2 (K603, curation decision
    V210-D3). Without a lysine anywhere, the call domain is the primary domain; another model's lysine does not
    count."""
    ds = rd.logical_domains([hit("PF01036", (13, 241), (4, 218), 96.2), hit("PF01036", (385, 615), (4, 218), 92.7)])
    assert rd.call_domain(ds, ["R", "K"]) is ds[1]
    assert rd.call_domain(ds, ["R", "R"]) is rd.primary(ds) is ds[0]
    mixed = rd.logical_domains([hit("PF01036", (28, 246), (3, 223), 147.4), hit("PF18761", (300, 560), (1, 241), 90.0)])
    assert rd.call_domain(mixed, [None, "K"]) is mixed[0]


def test_primary_prefers_the_earlier_domain_on_a_tie():
    a, b = hit("PF01036", (10, 230), (3, 220), 50.0), hit("PF01036", (400, 620), (3, 220), 50.0)
    ds = rd.logical_domains([b, a])
    assert rd.primary(ds).env_from == 10
    assert rd.primary([]) is None


def test_segment_adds_the_flank_within_the_sequence():
    d = rd.logical_domains([hit("PF01036", (5, 20), (3, 222), 50.0)])[0]
    assert rd.segment("A" * 30, d, 15) == ("A" * 30, 1)
    assert rd.segment("ABCDEFGHIJKLMNOPQRSTUVWXYZ", d, 2) == ("CDEFGHIJKLMNOPQRSTUV", 3)


def test_read_domtblout(tmp_path):
    line = ("MRDB000001 - 262 Bac_rhodopsin PF01036.25 224 1.2e-74 250.4 21.1 1 1 4.7e-75 4.7e-75 250.1 21.1 "
            "3 222 20 243 20 243 0.98 -\n")
    path = tmp_path / "d.tbl"
    path.write_text("# header\n" + line)
    assert rd.read_domtblout(path) == {"MRDB000001": [rd.Hit("PF01036", 20, 243, 3, 222, 250.1, 4.7e-75)]}


def test_from_scan_reads_pyhmmer_domains_at_domtblout_precision():
    """pyhmmer's exact values are rounded as domtblout prints them, so the last 92 residues of MRDB004912 (raw
    i-Evalue 0.00100288529, printed 0.001) have the same domain in identification as in the release build."""
    doms = [{"score": 30.04, "ali_hmm": (5, 100), "env": (2, 110), "i_evalue": 0.00100288529}]
    assert rd.from_scan(doms, "PF01036") == [rd.Hit("PF01036", 2, 110, 5, 100, 30.0, 0.001)]
    assert len(rd.logical_domains(rd.from_scan(doms, "PF01036"))) == 1


# ------------------------------------------------------------------------------------- with HMMER (v2.1 build steps)

def read_fasta(path):
    seqs, key = {}, None
    for line in open(path):
        if line.startswith(">"):
            key = line[1:].split()[0]
            seqs[key] = ""
        else:
            seqs[key] += line.strip()
    return seqs


@pytest.fixture(scope="module")
def domain_rows():
    if any(shutil.which(t) is None for t in ("hmmsearch", "hmmalign")):
        pytest.skip("HMMER not on PATH")
    import record_domain
    return record_domain.domain_rows(read_fasta(RECORDS), HMM_DIR, threads=2)


def by_acc(rows):
    out = {}
    for r in rows:
        out.setdefault(r["mrdb_acc"], []).append(
            (r["env_from"], r["env_to"], r["n_pieces"], r["is_primary"], r["retinal_site_residue"],
             r["retinal_site_position"]))
    return out


def test_record_domains_and_their_retinal_sites(domain_rows):
    """The same rows as the full v2.0.1 corpus gives for these records: the search space is fixed."""
    assert by_acc(domain_rows) == {
        "MRDB000001": [(20, 243, 1, 1, "K", 229)],                          # bacteriorhodopsin, K216
        "MRDB001738": [(28, 304, 2, 1, "K", 290)],                          # MR_RT_003 tip, merged
        "MRDB001935": [(13, 241, 1, 1, "R", 229), (385, 615, 1, 0, "K", 603)],
        "MRDB002213": [(12, 104, 1, 1, None, None)],
        "MRDB003333": [(82, 253, 1, 0, "K", 241), (594, 789, 1, 1, "K", 776)],
        "MRDB004909": [(8, 313, 2, 1, "K", 301)],
        "MRDB005035": [(14, 219, 1, 1, None, None)],
        "MRDB005070": [(7, 344, 2, 1, "K", 333)],                         # one domain (PF18761 exception)
        "MRDB005189": [(1190, 1499, 2, 1, "K", 1488)],                      # the lysine is in the second piece
    }


def test_record_domain_table(domain_rows, tmp_path):
    import record_domain
    db = tmp_path / "build.sqlite"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE record (mrdb_acc TEXT PRIMARY KEY)")
        con.executemany("INSERT INTO record VALUES (?)", [(a,) for a in by_acc(domain_rows)])
        record_domain.add_table(con, domain_rows)
        con.execute("PRAGMA foreign_keys = ON")
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        assert con.execute("SELECT count(*), sum(is_primary), sum(is_call_domain) FROM record_domain"
                           ).fetchone() == (11, 9, 9)
        assert con.execute("SELECT mrdb_acc, domain_index FROM record_domain WHERE is_call_domain AND NOT is_primary"
                           ).fetchall() == [("MRDB001935", 2)]
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("INSERT INTO record_domain VALUES ('MRDB000001', 2, 'PF00001', 1, 2, 1, 2, 0.1, 1.0, 1.0, "
                        "1, 0, NULL, NULL, NULL, 0)")


def test_record_domain_writes_only_to_a_release_after_the_last_published_one():
    import record_domain
    assert record_domain.writable(["2.1.0"]) and record_domain.writable(["v2.1.0"])
    for releases in ([], ["2.0.1"], ["v2.0.1"], ["1.6.2"], ["1.6.0", "1.7.0"], ["2.1.0", "2.0.1"], [None], [""],
                     ["abc"], ["2.1"]):
        assert not record_domain.writable(releases), releases


@pytest.mark.parametrize("metadata", [
    "CREATE TABLE release_metadata (key TEXT PRIMARY KEY, value TEXT); INSERT INTO release_metadata VALUES "
    "('version', '2.0.1')",                                              # v2 core
    "CREATE TABLE release_metadata (key TEXT PRIMARY KEY, value TEXT); INSERT INTO release_metadata VALUES "
    "('version', 'v2.0.1')",
    "CREATE TABLE release_metadata (key TEXT PRIMARY KEY, value TEXT); INSERT INTO release_metadata VALUES "
    "('version', NULL)",
    "CREATE TABLE release_metadata (release TEXT, key TEXT, value TEXT); INSERT INTO release_metadata VALUES "
    "('1.6.0', 'version', '1.6.0'), ('1.7.0', 'version', '1.7.0')",     # v1.7.0, which keeps the 1.6.0 row first
    "CREATE TABLE release_metadata (key TEXT PRIMARY KEY, value TEXT)",  # no version: cannot tell
    "",                                                                  # no release_metadata
])
def test_record_domain_refuses_a_published_or_unknown_release(tmp_path, metadata):
    import record_domain
    db = tmp_path / "published.sqlite"
    with sqlite3.connect(db) as con:
        con.executescript(metadata + "; CREATE TABLE record (mrdb_acc TEXT PRIMARY KEY, sequence TEXT)")
    with pytest.raises(SystemExit, match="not only versions after the last published release 2.0.1"):
        record_domain.main(["--db", str(db), "--hmm-dir", str(HMM_DIR)])
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT name FROM sqlite_master WHERE name = 'record_domain'").fetchone() is None


@needs_hmmer
def test_v21_trim_keeps_every_piece_and_can_emit_every_domain(tmp_path):
    import domain_trim_v210 as trim
    hmms = (HMM_DIR / "PF01036.25.hmm", HMM_DIR / "PF18761.8.hmm")
    rows = trim.trim(RECORDS, hmms, tmp_path / "p.faa", tmp_path / "p.tsv", 15, threads=2)
    primary = {r["acc"]: (r["trim_start"], r["trim_end"]) for r in rows}
    assert primary["MRDB004909"] == (1, 317)          # 8-313 +/- 15, within the 317-aa protein (v1.5: 1-184)
    assert primary["MRDB001935"] == (1, 256)          # the primary (best-scoring) domain only
    assert len(rows) == 9
    rows = trim.trim(RECORDS, hmms, tmp_path / "a.faa", tmp_path / "a.tsv", 15, all_domains=True, threads=2)
    ids = [line[1:].strip() for line in open(tmp_path / "a.faa") if line.startswith(">")]
    assert [i for i in ids if i.startswith("MRDB001935")] == ["MRDB001935#d1", "MRDB001935#d2"]
    assert "MRDB000001" in ids and len(ids) == 11


# ------------------------------------------------------------------------------------------- heliorhodopsin rule

def test_heliorhodopsin_rule_proposes_unsigned_decisions(tmp_path):
    import heliorhodopsin_rule as rule
    con = sqlite3.connect(":memory:")
    con.executescript("""
        CREATE TABLE record (mrdb_acc TEXT PRIMARY KEY, length INTEGER);
        CREATE TABLE membership (mrdb_acc TEXT, membership_status TEXT, status_reason TEXT);
        CREATE TABLE record_qc (mrdb_acc TEXT, has_retinal_lysine INTEGER, hmm_cov REAL);
        CREATE TABLE source_entry (mrdb_acc TEXT, source_acc TEXT);
        CREATE TABLE tree_node (tip_accession TEXT);
        INSERT INTO record VALUES ('H1', 260), ('H2', 3449), ('H3', 357), ('T1', 250), ('H4', 257);
        INSERT INTO membership VALUES ('H1', 'heliorhodopsin', NULL), ('H2', 'heliorhodopsin',
            'possible_family_false_positive'), ('H3', 'heliorhodopsin', 'possible_family_false_positive'),
            ('T1', 'decoy_or_rejected', 'possible_fragment'), ('H4', 'heliorhodopsin', 'possible_fragment');
        INSERT INTO record_qc VALUES ('H1', 1, 0.99), ('H2', 0, 0.78), ('H3', 0, 0.82), ('T1', 0, 0.3), ('H4', 0, 0.8);
        INSERT INTO source_entry VALUES ('H4', 'P_H4');
        INSERT INTO tree_node VALUES ('P_H4');
    """)
    def row(acc, residue, model="PF18761"):
        return {"mrdb_acc": acc, "model": model, "retinal_site_residue": residue}
    domains = [row("H1", "K"), row("H2", ""), row("H2", "K", "PF01036"), row("H3", ""), row("H3", "K"), row("H4", "R")]
    rows = rule.proposals(con, rule.domain_lysine(domains))
    assert [(r["mrdb_acc"], r["old_value"], r["new_value"], r["decided_by"]) for r in rows] == [
        ("H2", "heliorhodopsin", "decoy_or_rejected", "UNSIGNED"),     # a Type-I domain's lysine does not count
        ("H4", "heliorhodopsin", "decoy_or_rejected", "UNSIGNED")]     # H3's lysine is in its second domain
    with pytest.raises(rule.MissingEvidence, match="H2, H4"):      # missing rows are missing evidence, not no lysine
        rule.proposals(con, rule.domain_lysine([r for r in domains if r["mrdb_acc"] not in ("H2", "H4")]))
    assert "a tip of a release tree" in rows[1]["rationale"]
    assert tuple(rows[0]) == rule.FIELDS
    out = tmp_path / "proposed.tsv"
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, rule.FIELDS, delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    assert out.read_text().splitlines()[0].split("\t") == list(rule.FIELDS)


def test_record_domain_has_a_definition_for_every_column():
    import record_domain
    defs = REPO / "curation" / "v210" / "column_definitions_v210_additions.tsv"
    with defs.open(newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    assert tuple(r["column_name"] for r in rows) == record_domain.COLUMNS
    assert all(r["table_name"] == "record_domain" and r["definition"] for r in rows)


def test_heliorhodopsin_rule_reads_only_a_complete_record_domain_table(domain_rows, tmp_path):
    """A table missing a row (here MRDB001935's second domain, which carries its lysine) would turn missing evidence
    into a wrong call; the manifest record_domain.py --report writes lets the rule refuse it."""
    import heliorhodopsin_rule as rule
    import record_domain
    con = sqlite3.connect(":memory:")
    con.executescript("""
        CREATE TABLE release_metadata (key TEXT PRIMARY KEY, value TEXT);
        INSERT INTO release_metadata VALUES ('version', '2.0.1');
        CREATE TABLE record (mrdb_acc TEXT PRIMARY KEY);""")
    con.executemany("INSERT INTO record VALUES (?)", [(a,) for a in by_acc(domain_rows)])
    record_domain.write_table(tmp_path, domain_rows, releases=["2.0.1"], records=len(by_acc(domain_rows)))
    tsv = tmp_path / "record_domain.tsv"
    rule.check_manifest(con, tsv)
    with pytest.raises(rule.MissingEvidence, match="describes 9 records"):   # another release's table
        con.execute("UPDATE release_metadata SET value = '2.1.0'")
        rule.check_manifest(con, tsv)
    con.execute("UPDATE release_metadata SET value = '2.0.1'")
    tsv.write_text("".join(line for line in tsv.read_text().splitlines(keepends=True)
                           if not line.startswith("MRDB001935\t2\t")))
    with pytest.raises(rule.MissingEvidence, match="differs"):
        rule.check_manifest(con, tsv)
    manifest = tmp_path / "record_domain.manifest.json"
    record_domain.write_table(tmp_path, domain_rows, releases=["2.0.1"], records=len(by_acc(domain_rows)))
    m = json.loads(manifest.read_text())
    manifest.write_text(json.dumps({**m, "domains": m["domains"] - 1}))      # the count is checked, not informational
    with pytest.raises(rule.MissingEvidence, match="names 10 domains"):
        rule.check_manifest(con, tsv)
    manifest.write_text(json.dumps({**m, "releases": []}))
    con.execute("DELETE FROM release_metadata")                               # no release on either side
    with pytest.raises(rule.MissingEvidence, match="no release version"):
        rule.check_manifest(con, tsv)
    con.execute("INSERT INTO release_metadata VALUES ('version', NULL)")
    with pytest.raises(rule.MissingEvidence, match="not major.minor.patch"):
        rule.check_manifest(con, tsv)
    for broken in ("{not json", "[]"):
        manifest.write_text(broken)
        with pytest.raises(rule.MissingEvidence, match="cannot be read|not a manifest"):
            rule.check_manifest(con, tsv)
    manifest.unlink()
    with pytest.raises(rule.MissingEvidence, match="no record_domain.manifest.json"):
        rule.check_manifest(con, tsv)


def test_a_curated_retinal_site_replaces_the_aligned_one(tmp_path):
    """MRDB005113's K329 lies beyond its PF18761 hit, so no alignment places it; a signed decision does
    (curation/v210/retinal_site_exceptions_v210.tsv), and record_domain says where the site came from."""
    import record_domain
    assert record_domain.read_exceptions()["MRDB005113"] == ("PF18761", "K", 329)
    if any(shutil.which(t) is None for t in ("hmmsearch", "hmmalign")):
        pytest.skip("HMMER not on PATH")
    seqs = {k: v for k, v in read_fasta(RECORDS).items() if k in ("MRDB005035", "MRDB000001")}
    rows = record_domain.domain_rows(seqs, HMM_DIR, threads=2, exceptions={"MRDB005035": ("PF18761", "K", 200)})
    by = {r["mrdb_acc"]: r for r in rows}
    assert (by["MRDB005035"]["retinal_site_residue"], by["MRDB005035"]["retinal_site_position"],
            by["MRDB005035"]["site_source"]) == ("K", 200, "curated")
    assert by["MRDB000001"]["site_source"] == "alignment"
    with pytest.raises(ValueError, match="no PF01036 domain"):
        record_domain.domain_rows(seqs, HMM_DIR, threads=2, exceptions={"MRDB005035": ("PF01036", "K", 200)})
