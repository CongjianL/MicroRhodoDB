"""Proteome CLI output and streaming input limits."""
import gzip
import json

import pytest

from mrdb_identify import cli
from mrdb_identify.run import read_queries
from test_identify_report import DB, QUERIES, requires_identification


@requires_identification
def test_gzipped_proteome_counts_and_standalone_verdicts(tmp_path, monkeypatch):
    from mrdb_identify import proteome

    monkeypatch.setattr(proteome, "BATCH_SIZE", 3)
    path = tmp_path / "proteins.faa.gz"
    path.write_bytes(gzip.compress(QUERIES.read_bytes() + b">short\nMK\n>long\n" + b"K" * 5001 + b"\n"))
    out = tmp_path / "scan.tsv"
    flags = ["--tm", "none", "--db", str(DB), "--threads", "2"]
    progress = tmp_path / "progress.json"
    assert cli.main(["proteome", str(path), "-o", str(out), "--progress", str(progress), *flags]) == 0
    assert json.loads((tmp_path / "scan_summary.json").read_text()) == {
        "total_proteins": 7, "with_domain": 4, "without_domain": 1, "too_short": 1, "too_long": 1,
        "novel_family_hits": [{"query": "q_A0A0G4E9A8", "novel_family_hit": "bestrhodopsin"}],
    }
    assert json.loads(progress.read_text())["proteins_scanned"] == 7
    assert (tmp_path / "scan_nearest.tsv").is_file()
    assert (tmp_path / "scan_alignment.faa").is_file()

    verdicts = json.loads(out.with_suffix(".json").read_text())["verdicts"]
    seqs = read_queries(QUERIES)[1]
    assert [v["query"] for v in verdicts] == [q for q in seqs if q != "q_ubiquitin"]
    for verdict in verdicts:
        query = verdict["query"]
        target = tmp_path / f"{query}.faa"
        target.write_text(f">{query}\n{seqs[query]}\n")
        single = tmp_path / f"{query}.json"
        assert cli.main([str(target), "-o", str(single.with_suffix(".tsv")), "--json", str(single), *flags]) == 0
        assert json.loads(single.read_text())["verdicts"] == [verdict]


@requires_identification
@pytest.mark.parametrize(("flags", "message"), [
    (["--max-proteins", "2"], "at most 2 proteins"),
    (["--max-bytes", "100"], "the decompressed FASTA exceeds 100 bytes"),
])
def test_proteome_cli_caps(tmp_path, flags, message):
    path = tmp_path / "proteins.faa.gz"
    path.write_bytes(gzip.compress(QUERIES.read_bytes()))
    out = tmp_path / "scan.tsv"
    with pytest.raises(SystemExit, match=message):
        cli.main(["proteome", str(path), "-o", str(out), "--db", str(DB), *flags])
    assert not out.exists()


@requires_identification
def test_proteome_without_eligible_proteins_writes_empty_verdicts(tmp_path):
    path = tmp_path / "short.faa"
    path.write_text(">short\nMKW\n")
    out = tmp_path / "empty.tsv"
    assert cli.main(["proteome", str(path), "-o", str(out), "--db", str(DB), "--tm", "none", "--no-nearest"]) == 0
    assert json.loads(out.with_suffix(".json").read_text())["verdicts"] == []
    assert json.loads((tmp_path / "empty_summary.json").read_text())["too_short"] == 1
