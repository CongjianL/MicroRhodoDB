"""The identification report: values shown next to a verdict."""
import json
import os
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace as N

import pytest

REPO = Path(__file__).resolve().parents[1]
QUERIES = REPO / "tests/data/identify/queries.faa"
DB = Path(os.getenv("MRDB_DB", REPO / "releases/v1.7.0/db/microrhododb_v1.7.0.sqlite"))
sys.path.insert(0, str(REPO / "identify" / "src"))
from mrdb_identify import cli, tm  # noqa: E402
from mrdb_identify.run import motif_report, read_queries, reported_clade_lwr  # noqa: E402

requires_identification = pytest.mark.skipif(
    not DB.is_file() or any(shutil.which(tool) is None for tool in ("hmmalign", "hmmsearch", "diamond", "mafft", "epa-ng")),
    reason="requires the release database and pinned tools",
)


def test_reported_clade_lwr_is_the_weight_behind_the_reported_clade():
    p = N(clade_id="MR_CLD3_009", clade_lwr=0.95, subclade_id="MR_CLD3_B01", subclade_lwr=1.0000001)
    assert reported_clade_lwr(N(clade_id="MR_CLD3_009"), p) == 0.95
    backbone = N(clade_id="no_clade", clade_lwr=0.0, subclade_id="MR_CLD3_B01", subclade_lwr=0.93)
    assert reported_clade_lwr(N(clade_id="MR_CLD3_B01"), backbone) == 0.93   # level-2 group promoted to clade
    assert reported_clade_lwr(N(clade_id="MR_CLD3_B01"), p) == 1.0
    assert reported_clade_lwr(N(clade_id=None), p) is None                  # unassigned, e.g. heliorhodopsin outgroup
    assert reported_clade_lwr(N(clade_id="MR_CLD3_009"), None) is None       # identical reference tip, not placed


def test_motif_positions_count_insertions_and_report_query_gaps(monkeypatch, tmp_path):
    import features_v140 as fx
    import helixc_motif as hc

    br = read_queries(QUERIES)[1]["q_P02945"]
    row = "mn" + br[:97] + "-" + br[98:]
    monkeypatch.setattr(hc, "br_sequence", lambda _: br)
    monkeypatch.setattr(fx, "run_hmmalign", lambda *args: ({hc.BR_ROW: ".." + br, "q|one": row}, None))
    motif, positions = motif_report({"q|one": row.replace("-", "")}, "pfam.hmm", DB, tmp_path)
    assert motif.iloc[0].helixC_motif == "-TD"
    assert positions == {"q|one": (None, 103, 110)}


@requires_identification
@pytest.mark.parametrize(("query", "options", "expected"), [
    ("q_P02945", ["--tm", "tmhmm"], ["scoring", "placement", "nearest", "tm", "writing"]),
    ("q_P02945", ["--tm", "none", "--no-nearest"], ["scoring", "placement", "writing"]),
    ("q_P02945", ["--tm", "tmhmm", "--tm-max-length", "40"], ["scoring", "placement", "nearest", "writing"]),
    ("q_ubiquitin", ["--tm", "tmhmm"], ["scoring", "placement", "nearest", "writing"]),
])
def test_cli_positions_provenance_and_progress(tmp_path, monkeypatch, query, options, expected):
    import jsonschema
    from mrdb_identify import reference_sets

    sequence = read_queries(QUERIES)[1][query]
    fasta_path = tmp_path / "query.faa"
    fasta_path.write_text(f">{query}\n{sequence}\n")
    predictor = tmp_path / "tmhmm-2.0"
    predictor.write_text("#!/bin/sh\nprintf 'query000000 len=262 PredHel=2 Topology=o22-44i54-75o\\n'\n")
    predictor.chmod(0o755)
    if "--no-nearest" in options:
        def forbid_nearest(*args):
            pytest.fail("the reference-set search ran with --no-nearest")
        monkeypatch.setattr(reference_sets, "nearest", forbid_nearest)
    progress_path = tmp_path / "progress.json"
    json_path = tmp_path / "verdicts.json"
    observed = []
    replace = os.replace

    def capture(source, target):
        if target == progress_path:
            assert source != target and source.parent == target.parent
            assert not target.exists() or json.loads(target.read_text()) == observed[-1]
            observed.append(json.loads(source.read_text()))
        replace(source, target)

    monkeypatch.setattr(os, "replace", capture)
    assert cli.main([str(fasta_path), "--db", str(DB), "-o", str(tmp_path / "verdicts.tsv"), "--json", str(json_path),
                     "--progress", str(progress_path), "--tmhmm", str(predictor), *options]) == 0
    labels = {"scoring": "Detecting rhodopsin domains", "placement": "Placing on the reference tree",
              "nearest": "Searching nearest records", "tm": "Predicting TM helices", "writing": "Writing results"}
    assert observed == [{"step": n, "of": len(expected), "stage": key, "label": labels[key]}
                        for n, key in enumerate(expected, 1)]
    assert json.loads(progress_path.read_text()) == observed[-1]
    assert not list(tmp_path.glob(".progress.json.*"))
    doc = json.loads(json_path.read_text())
    schema = json.loads((REPO / "web/src/data/schemas/identify-verdict.schema.json").read_text())
    jsonschema.validate(doc, schema)
    for version in ("1.0.0", "1.1.0"):
        old = REPO / f"web/tests/fixtures/identify/verdicts_v1.7.0.schema-{version}.json"
        jsonschema.validate(json.loads(old.read_text()), schema)
    assert doc["schema_version"] == "1.2.0"
    assert doc["tools"] == cli.check_tools()[0]
    assert (doc["detection_threshold"], doc["member_threshold"]) == (0.70, 0.86)
    mode = options[1]
    assert doc["tm_prediction"] == {"mode": mode, "predictor": "TMHMM 2.0" if mode == "tmhmm" else None,
                                    "max_queries": None, "max_length": 40 if "--tm-max-length" in options else None}
    verdict, = doc["verdicts"]
    assert verdict["sequence_length"] == len(sequence)
    if query == "q_P02945":
        assert (verdict["domain_model"], verdict["domain_start"], verdict["domain_end"]) == ("PF01036", 20, 243)
        assert (verdict["helixC_motif"], verdict["motif_positions"]) == ("DTD", [98, 102, 109])
    else:
        assert all(verdict[key] is None for key in ("domain_start", "domain_end", "motif_positions"))
    if "tm" in expected:
        assert (verdict["tm_status"], verdict["tm_helices"], verdict["tm_segments"]) == ("predicted", 2, [[22, 44], [54, 75]])
    else:
        assert verdict["tm_segments"] is None
    if "--no-nearest" in options:
        assert doc["nearest_search"] is verdict["nearest_records"] is None
        assert not (tmp_path / "verdicts_nearest.tsv").exists()
