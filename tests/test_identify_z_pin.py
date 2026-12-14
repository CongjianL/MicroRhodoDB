"""Verify fixed-space identification and the owner review report."""
import csv
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

from test_identify import DB, pytestmark  # noqa: F401
from mrdb_identify import domain_trim, scoring
from mrdb_identify.run import FROZEN, resolve, run_identification, write_fasta, read_queries
from mrdb_identify.table import verdict_document

ROOT = Path(__file__).resolve().parents[1]
FASTA = ROOT / "tests/data/identify/queries.faa"


def test_unpinned_scorer_and_trim_match_frozen(tmp_path):
    import score_v150

    bundle = resolve(db_path=DB)
    scorer = bundle.scorer
    hmms = (str(scorer / "PF01036.25.hmm"), str(scorer / "PF18761.8.hmm"))
    args = (FASTA, scorer / "seeds.faa", scorer / "seed_meta.tsv", *hmms)
    expected = score_v150.compute(*args, tmp_path / "old")
    actual = scoring.compute(*args, tmp_path / "new", search_space=None)
    pd.testing.assert_frame_equal(actual, expected)

    out, coords = tmp_path / "old.faa", tmp_path / "old.tsv"
    subprocess.run([sys.executable, str(FROZEN / "domain_trim.py"), str(FASTA), *hmms, str(out), str(coords)],
                   check=True)
    new, new_coords = tmp_path / "new.faa", tmp_path / "new.tsv"
    domain_trim.trim(FASTA, hmms, new, new_coords, 15, 2, search_space=None)
    assert new.read_bytes() == out.read_bytes()
    assert new_coords.read_bytes() == coords.read_bytes()


def test_fixed_space_verdict_json_is_batch_independent(tmp_path):
    from helixc_motif import BR_ROW

    _, seqs = read_queries(FASTA)
    single = tmp_path / "single.faa"
    batch = tmp_path / "batch.faa"
    query = "q_A0ABR6K4I3"  # exercises domain trim and tree placement
    write_fasta(single, {query: seqs[query]})
    write_fasta(batch, {**seqs, "P02945|seed": seqs["q_P02945"], BR_ROW: seqs["q_A0A0G4E9A8"]})

    def verdicts(path):
        result = run_identification(path, db_path=DB, threads=2, tm_mode="none")
        doc = verdict_document(result.verdicts, result.db, result.bundle, result.nearest_search)
        return {row["query"]: row for row in doc["verdicts"]}

    multiple = verdicts(batch)
    assert json.dumps(verdicts(single)[query], sort_keys=True) == json.dumps(multiple[query], sort_keys=True)
    assert multiple["P02945|seed"]["retinal_lysine"] is True


def test_profile_evalues_use_the_same_search_space_for_one_or_many_targets():
    import features_v140 as fx

    bundle = resolve(db_path=DB)
    hmms = fx.load_hmms([bundle.scorer / "PF01036.25.hmm"])
    _, seqs = read_queries(FASTA)
    query = "q_P02945"
    single = {query: seqs[query]}

    def evalue(proteins, **options):
        return scoring.scan_domains(proteins, hmms, **options)["PF01036"][query]["evalue"]

    assert evalue(single) == evalue(seqs)
    assert evalue(single, search_space=None) != evalue(seqs, search_space=None)


def test_gate_report_on_two_release_records(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "identify/scripts/z_pin_gate.py"), "--db", DB,
                    "--out", str(tmp_path), "--threads", "2", "--accession", "P02945", "--accession", "A0ACD9JUT0"],
                   check=True)
    report = (tmp_path / "z-pin-gate.md").read_text()
    assert "Rescored 2 records" in report
    for batch in ("UniProtKB_2026_02", "UniProtKB_2026_03"):
        assert f"Pinned vs unpinned batch ({batch}) | 1 |" in report
        assert f"Pinned vs unpinned singletons ({batch}) | 1 |" in report
    columns = (tmp_path / "z-pin-gate.tsv").read_text().splitlines()[0].split("\t")
    assert {"release_detection", "pinned_verdict", "unpinned_score_class", "single_score",
            "pinned_minus_release", "unpinned_minus_release"} <= set(columns)


def test_gate_includes_numeric_differences_without_a_class_change(tmp_path):
    from identify.scripts.z_pin_gate import CORE, Call, compare, write_report

    record = dict(source_acc="q1", source_release=CORE, membership_status="typeI_member_core",
                  membership_score=0.8750, score_category_v14="high_confidence_type_I", hmm_cov=0.9)

    def calls(score):
        return {"q1": Call("type_I_rhodopsin", score, "high_confidence_type_I")}

    rows = list(compare([record], calls(0.8751), calls(0.8748), calls(0.87506)))
    write_report(rows, tmp_path)
    with (tmp_path / "z-pin-gate.tsv").open() as stream:
        row, = csv.DictReader(stream, delimiter="\t")
    assert row["changes"] == "batch_score,pinned_release_score,unpinned_release_score"
    assert row["pinned_minus_single"] == "0.0000"
    assert row["pinned_minus_release"] == "0.0001"
    assert row["unpinned_minus_release"] == "-0.0002"
    report = (tmp_path / "z-pin-gate.md").read_text()
    assert "| Pinned vs release DB | 1 | 0 | — | 0 | 1 | 0.0001 |" in report
    assert "| Unpinned release batches vs release DB | 1 | 0 | — | 0 | 1 | 0.0002 |" in report


def test_detection_first_matches_the_full_run(monkeypatch):
    from mrdb_identify import run

    _, seqs = read_queries(FASTA)
    nearest, neighbours, motif = run.reference_sets.nearest, run.e1_neighbours, run.motif_report

    def domain_nearest(bundle, fasta, *args):
        assert "q_ubiquitin" not in read_queries(fasta)[0]
        return nearest(bundle, fasta, *args)

    monkeypatch.setattr(run.reference_sets, "nearest", domain_nearest)
    opts = dict(db_path=DB, threads=2, tm_mode="none", include_alignment=True)
    filtered = run_identification(FASTA, **opts)

    monkeypatch.setattr(run.reference_sets, "nearest", lambda b, _, *args: nearest(b, FASTA, *args))
    monkeypatch.setattr(run, "e1_neighbours", lambda db, _, *args: neighbours(db, FASTA, *args))
    monkeypatch.setattr(run, "motif_report", lambda _, *args: motif(seqs, *args))
    full = run_identification(FASTA, **opts)
    assert filtered.verdicts == full.verdicts
    assert filtered.alignment_fasta == full.alignment_fasta
