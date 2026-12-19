"""The identification report: values shown next to a verdict."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as N

import pytest

REPO = Path(__file__).resolve().parents[1]
QUERIES = REPO / "tests/data/identify/queries.faa"
DB = Path(os.getenv("MRDB_DB", REPO / "releases/v1.7.0/db/microrhododb_v1.7.0.sqlite"))
sys.path.insert(0, str(REPO / "identify" / "src"))
from mrdb_identify import cli, tm  # noqa: E402
from mrdb_identify.run import motif_report, placement_branches, read_queries, reported_clade_lwr  # noqa: E402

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


def test_placement_credible_set_orders_caps_and_preserves_weights():
    branches = placement_branches({
        "fields": ["edge_num", "distal_length", "like_weight_ratio", "pendant_length"],
        "placements": [
            {"nm": [["q", 1], ["q_alias", 2]], "p": [[5, 0.1, 0.05, 0.2], [8, 0.2, 0.15, 0.3], [6, 0.1, 0.8, 0.3]]},
            {"n": ["diffuse"], "p": [[i, 0.1, 0.125, 0.3] for i in reversed(range(8))]},
        ],
    })
    assert branches["q"] == branches["q_alias"]
    assert [(b.edge, b.lwr) for b in branches["q"]] == [("E0006", 0.8), ("E0008", 0.15)]
    assert (branches["q"][1].distal_length, branches["q"][1].pendant_length) == (0.2, 0.3)
    assert [b.edge for b in branches["diffuse"]] == [f"E{i:04d}" for i in range(5)]


@requires_identification
def test_cli_places_and_aligns_the_queries_in_one_batch_per_model(tmp_path, monkeypatch):
    import re
    import features_v140 as fx

    calls = []
    original = fx.run_hmmalign

    def record(*args):
        if Path(args[3]).name == "alignment":
            calls.append(Path(args[1]).name)
        return original(*args)

    monkeypatch.setattr(fx, "run_hmmalign", record)
    out = tmp_path / "verdicts.json"
    assert cli.main([str(QUERIES), "--db", str(DB), "-o", str(out.with_suffix(".tsv")),
                     "--json", str(out), "--tm", "none"]) == 0
    doc = json.loads(out.read_text())
    verdicts = {v["query"]: v for v in doc["verdicts"]}
    target = "q_A0ABR6K4I3"
    branch, = verdicts[target]["placement_branches"]
    assert (branch["edge"], branch["lwr"]) == ("E0517", 1.0)
    assert branch["pendant_length"] == pytest.approx(0.0572, abs=0.0001)
    # The website's reference-tree explorer (current release; MR_RT_003 and its edges are the same in v1.7.0 and
    # v2.0.1) must map the v1.7.0 verdict edge onto the tip it shows.
    current = json.loads((REPO / "web/public/data/current.json").read_text())
    explorer = json.loads((REPO / "web/public" / current["path"] / "phylogeny/explorer.json").read_text())
    tip = explorer["tips"]["A0A411LJN5"]
    assert explorer["edge_map"]["E0517"] == [tip["pre"]] and tip["mrdb_acc"] == "MRDB001838"
    assert all(v["placement_branches"] is None for key, v in verdicts.items() if key != target)
    assert sorted(calls) == ["PF01036.25.hmm", "PF18761.8.hmm"]

    assert doc["alignment_faa"] == "verdicts_alignment.faa"
    lines = (tmp_path / doc["alignment_faa"]).read_text().splitlines()
    blocks = {}
    order = []
    for header, row in zip(lines[::2], lines[1::2], strict=True):
        query, label, start = re.fullmatch(r">(.+)\|(query|bacteriorhodopsin|MRDB\d{6}) start=([1-9]\d*)", header).groups()
        if label == "query":
            order.append(query)
        assert order[-1] == query
        blocks.setdefault(query, {})[label] = (int(start), row)
    assert order == list(verdicts)[:-1]  # ubiquitin has no domain
    for query, rows in blocks.items():
        v = verdicts[query]
        labels = ["query"] + (["bacteriorhodopsin"] if v["domain_model"] == "PF01036" else [])
        assert list(rows) == labels + [r["mrdb_acc"] for r in v["nearest_records"][:5]]
        assert len({len(row) for _, row in rows.values()}) == 1

    def columns(row):
        start, seq = row
        return {n: (column, seq[column].upper()) for n, column in
                enumerate((i for i, residue in enumerate(seq) if residue.isalpha()), start)}

    rows = blocks[target]
    start, seq = rows["query"]
    assert start == 1 and "." in seq and any(c.islower() for c in seq)
    query, br = columns(rows["query"]), columns(rows["bacteriorhodopsin"])
    for query_pos, br_pos, query_aa, br_aa in ((73, 98, "D", "D"), (77, 102, "T", "T"),
                                               (84, 109, "S", "D"), (211, 229, "K", "K")):
        assert query[query_pos] == (br[br_pos][0], query_aa)
        assert br[br_pos][1] == br_aa


@requires_identification
def test_cli_keeps_verdicts_when_alignment_hmmalign_fails(tmp_path, monkeypatch, capsys):
    import features_v140 as fx
    import jsonschema

    original = fx.run_hmmalign

    def fail_alignment(*args):
        if Path(args[3]).name == "alignment" and Path(args[1]).name == "PF18761.8.hmm":
            raise subprocess.CalledProcessError(7, ["hmmalign"])
        return original(*args)

    monkeypatch.setattr(fx, "run_hmmalign", fail_alignment)
    out = tmp_path / "verdicts.json"
    tsv = out.with_suffix(".tsv")
    assert cli.main([str(QUERIES), "--db", str(DB), "-o", str(tsv), "--json", str(out), "--tm", "none"]) == 0
    doc = json.loads(out.read_text())
    schema = REPO / "web/src/data/schemas/identify-verdict.schema.json"
    jsonschema.validate(doc, json.loads(schema.read_text()))
    assert len(doc["verdicts"]) == 5 and tsv.is_file()
    assert doc["verdicts"][2]["placement_branches"][0]["edge"] == "E0517"
    assert doc["alignment_faa"] is None
    assert "hmmalign" in doc["alignment_note"] and "7" in doc["alignment_note"]
    assert doc["alignment_note"] in capsys.readouterr().err
    assert not (tmp_path / "verdicts_alignment.faa").exists()


def test_alignment_out_and_no_nearest_are_incompatible(tmp_path, capsys):
    out = tmp_path / "custom.faa"
    with pytest.raises(SystemExit) as exc:
        cli.main([str(QUERIES), "--alignment-out", str(out), "--no-nearest"])
    assert exc.value.code == 2
    assert "--alignment-out requires the nearest-record search" in capsys.readouterr().err
    assert not out.exists()


@requires_identification
def test_cli_alignment_protects_an_existing_file_and_resolves_the_custom_path(tmp_path, capsys):
    out = tmp_path / "tsv" / "verdicts.tsv"
    out.parent.mkdir()
    verdict = tmp_path / "json" / "verdicts.json"
    verdict.parent.mkdir()
    alignment = out.parent / "custom.faa"
    alignment.write_text("keep this")
    args = [str(QUERIES), "--db", str(DB), "-o", str(out), "--json", str(verdict), "--tm", "none",
            "--alignment-out", str(alignment)]
    out.write_text("an existing TSV")
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2
    assert "alignment output already exists" in capsys.readouterr().err
    assert alignment.read_text() == "keep this" and out.read_text() == "an existing TSV"
    assert not verdict.exists()
    verdict.write_text("{}")
    assert cli.main(args) == 0
    relative = json.loads(verdict.read_text())["alignment_faa"]
    assert relative == "../tsv/custom.faa"
    assert (verdict.parent / relative).read_text().startswith(">q_A0A0G4E9A8|query")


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
    predictor.write_text("#!/bin/sh\nprintf 'mrdb_query_000000 len=262 PredHel=2 Topology=o22-44i54-75o\\n'\n")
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
        # The predictor reads the domain (20-243 +/- 15, from residue 5), so its 22-44 and 54-75 are residues 26-48
        # and 58-79 of the protein.
        assert (verdict["tm_status"], verdict["tm_helices"], verdict["tm_segments"]) == ("predicted", 2, [[26, 48], [58, 79]])
    else:
        assert verdict["tm_segments"] is None
    if "--no-nearest" in options:
        assert doc["nearest_search"] is verdict["nearest_records"] is None
        assert not (tmp_path / "verdicts_nearest.tsv").exists()
        assert doc["alignment_faa"] is None
        assert not (tmp_path / "verdicts_alignment.faa").exists()
