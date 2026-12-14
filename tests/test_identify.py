"""Seam 1: identify(fasta) -> one verdict per query, end to end with the pinned tools (HMMER 3.4, DIAMOND 2.1.10,
MAFFT 7.526, EPA-ng 0.3.8; workflow/envs) against the v1.7.0 release (v_master and record_clade identical to v1.6.2).

Environment:
    MRDB_DB    release database (default releases/v1.7.0/db/microrhododb_v1.7.0.sqlite)

The queries are release proteins under new IDs plus ubiquitin. Expected values are the curated release values
(v_master, record_clade) or follow from the agreed rules, not from the code under test.
"""
import os
import shutil
import sys

import pytest

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(REPO, "identify", "src"))
DB = os.environ.get("MRDB_DB", os.path.join(REPO, "releases/v1.7.0/db/microrhododb_v1.7.0.sqlite"))
TOOLS = ("hmmalign", "hmmsearch", "diamond", "mafft", "epa-ng")

pytestmark = [
    pytest.mark.skipif(not os.path.exists(DB), reason=f"release database not found: {DB} (set MRDB_DB)"),
    pytest.mark.skipif(any(shutil.which(t) is None for t in TOOLS), reason="pinned tools not on PATH"),
]

UBIQUITIN = "MQIFVKTLTGKTITLEVEPSDTIENVKAKIQDKEGIPPDQQRLIFAGKQLEDGRTLSDYNIQKESTLHLVLRLRGG"
QUERIES = {   # query ID -> release record whose sequence it carries
    "q_bacteriorhodopsin": "P02945",    # E1, reference tip in MR_CLD3_B01
    "q_e2_member": "A0ABR6K4I3",        # E2 member, placed in MR_CLD3_009 / 009.02 (clade LWR 1.0)
    "q_heliorhodopsin": "A0A143YUX7",
    "q_bestrhodopsin": "A0A0G4E9A8",    # family-HMM flag bestrhodopsin, score 0.6586
}


@pytest.fixture(scope="module")
def verdicts(tmp_path_factory):
    import sqlite3
    from mrdb_identify import identify
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    seq = dict(con.execute(f"select source_acc, sequence from protein where source_acc in "
                           f"({','.join('?' * len(QUERIES))})", list(QUERIES.values())))
    con.close()
    d = tmp_path_factory.mktemp("identify")
    fa = d / "queries.faa"
    fa.write_text("".join(f">{q} new ID\n{seq[acc]}\n" for q, acc in QUERIES.items()) + f">q_ubiquitin\n{UBIQUITIN}\n")
    return {v.query: v for v in identify(str(fa), db_path=DB, workdir=str(d / "work"))}


def test_one_verdict_per_query(verdicts):
    assert sorted(verdicts) == sorted([*QUERIES, "q_ubiquitin"])


def test_detection_outcomes(verdicts):
    assert {q: v.detection for q, v in verdicts.items()} == {
        "q_bacteriorhodopsin": "type_I_rhodopsin",
        "q_e2_member": "type_I_rhodopsin",
        "q_heliorhodopsin": "heliorhodopsin",
        "q_bestrhodopsin": "rhodopsin_like_not_type_I",
        "q_ubiquitin": "not_a_rhodopsin",
    }


def test_bestrhodopsin_carries_the_novel_family_flag(verdicts):
    assert verdicts["q_bestrhodopsin"].novel_family_hit == "bestrhodopsin"


def test_reference_tip_query_takes_the_tip_clade(verdicts):
    v = verdicts["q_bacteriorhodopsin"]
    assert (v.classification, v.clade_id, v.subclade_id) == ("assigned", "MR_CLD3_B01", None)


def test_placed_query_gets_the_record_clade(verdicts):
    v = verdicts["q_e2_member"]
    assert (v.classification, v.clade_id, v.subclade_id, v.placement_flag) == \
        ("assigned", "MR_CLD3_009", "MR_CLD3_009.02", None)


def test_queries_that_are_not_type_I_are_not_classified(verdicts):
    for q in ("q_heliorhodopsin", "q_bestrhodopsin", "q_ubiquitin"):
        assert verdicts[q].classification == "not_classified", q
    # heliorhodopsin (PF18761) forced against PF01036 is not homologous, so no helix-C motif is emitted
    assert verdicts["q_heliorhodopsin"].helixC_motif is None
    assert verdicts["q_heliorhodopsin"].motif_class is None


def test_function_hint_reproduces_the_release_calls(verdicts):
    br, e2 = verdicts["q_bacteriorhodopsin"], verdicts["q_e2_member"]
    assert (br.function_hint, br.hint_reference, br.hint_identity) == ("proton_pump", "MRDB000001", 1.0)
    # v1.6.2/v1.7.0: E2 proton_pump, experimental_ortholog:A0A411LJN5@0.93:same_clade (A0A411LJN5 = MRDB001838)
    assert (e2.function_hint, e2.hint_reference, e2.helixC_motif) == ("proton_pump", "MRDB001838", "DTS")
    assert e2.hint_identity == pytest.approx(0.93, abs=0.01)


def test_identical_records_are_reported_with_their_curated_values(verdicts):
    ids = {q: sorted(r.source_acc for r in v.identical_records) for q, v in verdicts.items()}
    assert ids == {"q_bacteriorhodopsin": ["B0R5N9", "P02945"], "q_e2_member": ["A0ABR6K4I3", "A0ABU5LT17"],
                   "q_heliorhodopsin": ["A0A143YUX7"], "q_bestrhodopsin": ["A0A0G4E9A8"], "q_ubiquitin": []}
    e2 = {r.source_acc: r for r in verdicts["q_e2_member"].identical_records}["A0ABR6K4I3"]
    assert (e2.mrdb_acc, e2.membership_status, e2.evidence_level, e2.func_class, e2.clade_id) == \
        ("MRDB003783", "typeI_member_core", "E2", "proton_pump", "MR_CLD3_009")


def test_disabling_nearest_preserves_every_verdict_field(tmp_path):
    import json
    from pathlib import Path
    from mrdb_identify import run_identification
    from mrdb_identify.table import verdict_document

    repo = Path(REPO)
    result = run_identification(repo / "tests/data/identify/queries.faa", db_path=DB, workdir=tmp_path, nearest=None)
    doc = verdict_document(result.verdicts, result.db, result.bundle, result.nearest_search)
    assert doc["nearest_search"] is None
    assert all(v.pop("nearest_records") is None for v in doc["verdicts"])
    fixture = repo / "web/tests/fixtures/identify/verdicts_v1.7.0.schema-1.1.0.json"
    for verdict, old in zip(doc["verdicts"], json.loads(fixture.read_bytes())["verdicts"], strict=True):
        assert {k: verdict[k] for k in old} == old

