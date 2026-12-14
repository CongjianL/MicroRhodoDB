"""Proteome CLI output and streaming input limits."""
import gzip
import json
import tracemalloc

import pytest

from mrdb_identify import cli
from mrdb_identify.run import read_queries
from test_identify_report import DB, QUERIES, requires_identification


@requires_identification
def test_gzipped_proteome_counts_and_standalone_verdicts(tmp_path, monkeypatch):
    from mrdb_identify import proteome

    monkeypatch.setattr(proteome, "BATCH_SIZE", 3)
    scanned = []
    search = proteome.scoring.scan_domains

    def record_queries(sequences, *args, **kwargs):
        scanned.extend(sequences.values())
        return search(sequences, *args, **kwargs)

    monkeypatch.setattr(proteome.scoring, "scan_domains", record_queries)
    path = tmp_path / "proteins.faa.gz"
    path.write_bytes(gzip.compress(QUERIES.read_bytes() + b">short\nMK\n>long\n" + b"K" * 5001
                                   + b"\n>ala_gly\n" + b"AG" * 40 + b"\n"))
    out = tmp_path / "scan.tsv"
    flags = ["--tm", "none", "--db", str(DB), "--threads", "2"]
    progress = tmp_path / "progress.json"
    assert cli.main(["proteome", str(path), "-o", str(out), "--progress", str(progress), *flags]) == 0
    assert json.loads((tmp_path / "scan_summary.json").read_text()) == {
        "total_proteins": 8, "with_domain": 4, "without_domain": 2, "too_short": 1, "too_long": 1,
        "nucleotide_like": 1,
        "novel_family_hits": [{"query": "q_A0A0G4E9A8", "novel_family_hit": "bestrhodopsin"}],
    }
    assert json.loads(progress.read_text())["proteins_scanned"] == 8
    assert "AG" * 40 in scanned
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


@requires_identification
def test_proteome_cli_rejects_a_nucleotide_fasta_before_detection(tmp_path, monkeypatch):
    from mrdb_identify import proteome

    monkeypatch.setattr(proteome, "BATCH_SIZE", 1)
    monkeypatch.setattr(proteome.scoring, "scan_domains", lambda *args: pytest.fail("detection ran before validation"))
    path = tmp_path / "genome.fna"
    path.write_text("".join(f">chromosome{i}\n" + "AGCT" * 1500 + "\n" for i in range(3)))
    with pytest.raises(SystemExit, match=r"genome or nucleotide FASTA.*protein FASTA"):
        cli.main(["proteome", str(path), "-o", str(tmp_path / "scan.tsv"), "--db", str(DB), "--tm", "none"])
    assert not (tmp_path / "scan.tsv").exists()


def test_long_single_line_validation_bounds_memory(tmp_path):
    from mrdb_identify.proteome import Limits, validate_fasta

    path = tmp_path / "long.faa.gz"
    with gzip.open(path, "wb") as stream:
        stream.write(b">protein\n")
        stream.write(b"MKW" * 2_000_000)
    tracemalloc.start()
    try:
        assert validate_fasta(path, Limits()) == 1
        _, peak = tracemalloc.get_traced_memory()
        assert peak < 2_000_000
    finally:
        tracemalloc.stop()


@requires_identification
def test_proteome_restores_reserved_ids_in_verdicts_and_family_pointers(tmp_path):
    sequence = read_queries(QUERIES)[1]["q_A0A0G4E9A8"]
    path = tmp_path / "proteome.faa"
    path.write_text("".join(f">{query} description\n{sequence}\n" for query in ("normal", "#hash", "//")))
    out = tmp_path / "verdicts.tsv"
    assert cli.main(["proteome", str(path), "-o", str(out), "--db", str(DB), "--tm", "none", "--threads", "2"]) == 0
    verdicts = json.loads(out.with_suffix(".json").read_text())["verdicts"]
    summary = json.loads((tmp_path / "verdicts_summary.json").read_text())
    assert [v["query"] for v in verdicts] == ["normal", "#hash", "//"]
    assert all(v == {**verdicts[0], "query": v["query"]} for v in verdicts)
    assert summary["novel_family_hits"] == [{"query": v["query"], "novel_family_hit": "bestrhodopsin"}
                                            for v in verdicts]


@requires_identification
def test_optional_domain_cap_stops_before_identification(tmp_path, monkeypatch, capsys):
    from mrdb_identify import proteome

    def unexpected(*args, **kwargs):
        pytest.fail("the domain cap must stop the scan before downstream identification")

    monkeypatch.setattr(proteome, "_run_identification", unexpected)
    out = tmp_path / "scan.tsv"
    assert cli.main(["proteome", str(QUERIES), "-o", str(out), "--db", str(DB), "--tm", "none",
                     "--max-domain", "2"]) == proteome.DOMAIN_LIMIT_EXIT
    err = capsys.readouterr().err
    assert "Found 4 proteins with a rhodopsin domain. The limit is 2." in err
    assert "mrdb-identify proteome INPUT.faa -o verdicts.tsv" in err
    assert not out.exists()


@pytest.mark.parametrize("mode", [[], ["proteome"]])
@pytest.mark.parametrize("problem", ["missing", "unwritable"])
def test_cli_checks_output_directories_before_tools(tmp_path, monkeypatch, capsys, mode, problem):
    output = tmp_path / "outputs"
    if problem == "unwritable":
        output.mkdir()
        temporary = cli.NamedTemporaryFile

        def deny(**kwargs):
            if kwargs["dir"] == output:
                raise PermissionError
            return temporary(**kwargs)

        monkeypatch.setattr(cli, "NamedTemporaryFile", deny)
    monkeypatch.setattr(cli, "check_tools", lambda: pytest.fail("tools ran before checking outputs"))
    with pytest.raises(SystemExit) as exc:
        cli.main([*mode, str(QUERIES), "-o", str(tmp_path / "scan.tsv"), "--json", str(output / "scan.json")])
    assert exc.value.code == 2
    assert f"output directory must exist and be writable: {output}" in capsys.readouterr().err
