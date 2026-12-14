"""Optional predictor discovery and parsing without real model weights."""
import os
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "identify" / "src"))
from mrdb_identify import tm  # noqa: E402


@pytest.mark.parametrize("server_job", [False, True])
def test_tmbed_segments_follow_runs_of_alpha_helix_and_handle_missing_queries(tmp_path, monkeypatch, server_job):
    model = tmp_path / "mounted"
    monkeypatch.setenv("HF_HOME", "upstream-cache")
    monkeypatch.delenv("_MRDB_TM_DEADLINE", raising=False)
    monkeypatch.setenv("_MRDB_TM_IN_JOB_GROUP", "1" if server_job else "")

    def run(args, *, env, cwd, start_new_session, **kwargs):
        assert start_new_session is not server_job and Path(cwd).is_dir()
        assert args[:4] == [sys.executable, "-m", "tmbed", "predict"]
        assert args[args.index("--threads") + 1] == "4"
        assert "--no-use-gpu" in args
        assert args[args.index("--model-dir") + 1] == str(model)
        assert "HF_HOME" not in env
        assert Path(args[args.index("-f") + 1]).read_text().startswith(">mrdb_query_000000\n")
        Path(args[args.index("-p") + 1]).write_text(
            ">mrdb_query_000000\nAAAAAAAAAAAA\n.HHhBbShhSS.\n>mrdb_query_000001\nAA\nSS\n"
        )
        return SimpleNamespace(returncode=0, pid=0, wait=lambda timeout=None: 0)

    monkeypatch.setattr(tm.subprocess, "Popen", run)
    predictor = tm.Predictor("tmbed", "TMbed 1.0.2", (sys.executable, "-m", "tmbed"), model)
    segments, note = tm.predict(predictor, {"mrdb_query_000000": "A" * 12, "mrdb_query_000001": "AA",
                                            "mrdb_query_000002": "AA"}, 4, tmp_path)
    assert segments == {"mrdb_query_000000": ((2, 4), (8, 9)), "mrdb_query_000001": ()}
    assert "no prediction" in note


def test_tmhmm_segments_read_short_topology_and_check_the_helix_count():
    output = ("a len=35 ExpAA=20.00 First60=20.00 PredHel=2 Topology=o2-12i20-35o\n"
              "b len=4 ExpAA=0.00 First60=0.00 PredHel=0 Topology=i\n"
              "bad len=4 PredHel=1 Topology=o\n"
              "out_of_range len=4 PredHel=1 Topology=i2-5o\n")
    sequences = {"a": "A" * 35, "b": "A" * 4, "bad": "A" * 4, "out_of_range": "A" * 4}
    assert tm._tmhmm_segments(output, sequences) == {"a": ((2, 12), (20, 35)), "b": ()}


def test_auto_selection_and_tmhmm_overrides(tmp_path, monkeypatch):
    package = tmp_path / "tmbed"
    weights = package / "models" / "cnn"
    weights.mkdir(parents=True)
    (weights / "cv_0.pt").touch()
    monkeypatch.setattr(tm, "find_spec", lambda _: SimpleNamespace(origin=str(package / "__init__.py")))
    monkeypatch.setattr(tm, "version", lambda _: "1.0.2")
    monkeypatch.setenv("MRDB_TM", "auto")
    monkeypatch.delenv("MRDB_TMBED_MODEL", raising=False)
    monkeypatch.delenv("MRDB_TMHMM", raising=False)
    monkeypatch.setattr(tm.shutil, "which", lambda exe: str(tmp_path / f"tmhmm-2.0d/{exe}"))
    assert tm.select()[0].name == "TMbed 1.0.2"

    monkeypatch.setenv("MRDB_TMBED_MODEL", str(tmp_path / "missing"))
    assert tm.select("tmbed")[0] is None
    assert tm.select()[0].command[0].endswith("/tmhmm")
    monkeypatch.setenv("MRDB_TMHMM", "env-tmhmm")
    assert tm.select()[0].command[0].endswith("/env-tmhmm")
    assert tm.select(tmhmm="cli-tmhmm")[0].command[0].endswith("/cli-tmhmm")

    monkeypatch.setattr(tm, "find_spec", lambda _: None)
    monkeypatch.setattr(tm.shutil, "which", lambda exe: None)
    predictor, note = tm.select()
    assert predictor is None
    assert "TMbed is not installed" in note and "TMHMM 2.0 executable was not found" in note
    assert tm.select("none") == (None, tm.DISABLED)
    with pytest.raises(ValueError, match="invalid MRDB_TM"):
        tm.select("invalid")


def test_predictor_timeout_is_reported_without_raising(tmp_path, monkeypatch):
    monkeypatch.setenv("_MRDB_TM_DEADLINE", str(tm.time.monotonic() - 1))
    predictor = tm.Predictor("tmbed", "TMbed 1.0.2", (sys.executable, "-m", "tmbed"))
    assert tm.predict(predictor, {"q": "AAA"}, 2, tmp_path) == (
        {}, "TM-helix prediction exceeded the time available for this job.")


@dataclass(frozen=True)
class _V:
    query: str
    detection: str
    tm_status: str | None = None
    tm_helices: int | None = None
    tm_segments: tuple | None = None
    tm_predictor: str | None = None
    tm_note: str | None = None


def test_annotate_predicts_the_first_max_queries_with_a_domain_in_input_order(tmp_path, monkeypatch):
    verdicts = [_V("a", "type_I_rhodopsin"), _V("u", "not_a_rhodopsin"), _V("b", "heliorhodopsin"),
                _V("c", "type_I_rhodopsin")]
    seqs = {"a": "MA", "u": "MU", "b": "MB", "c": "MC"}
    asked = []
    predictor = tm.Predictor("tmbed", "TMbed 1.0.2", ("tmbed",))
    monkeypatch.setattr(tm, "select", lambda mode, tmhmm: (predictor, None))
    monkeypatch.setattr(tm, "predict", lambda p, batch, threads, wd: (asked.append(list(batch)) or {q: ((1, 2),) for q in batch}, ""))
    out = tm.annotate(verdicts, seqs, 2, tmp_path, max_queries=2)
    assert asked == [["a", "b"]]
    assert [(v.query, v.tm_status, v.tm_helices) for v in out] == [
        ("a", "predicted", 1), ("u", None, None), ("b", "predicted", 1), ("c", "not_run", None)]
    assert [v.tm_segments for v in out] == [((1, 2),), None, ((1, 2),), None]
    assert out[3].tm_note == tm.capped_note(2) and out[1] == verdicts[1]
    assert [replace(v, tm_status=None, tm_helices=None, tm_segments=None, tm_predictor=None, tm_note=None)
            for v in out] == verdicts
    assert [v.tm_status for v in tm.annotate(verdicts, seqs, 2, tmp_path)] == ["predicted", None, "predicted", "predicted"]


def test_annotate_without_a_predictor_reports_why_not_the_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(tm, "select", lambda mode, tmhmm: (None, "TMbed is not installed."))
    out = tm.annotate([_V("a", "type_I_rhodopsin"), _V("b", "type_I_rhodopsin")], {"a": "M", "b": "M"}, 1, tmp_path,
                      max_queries=1)
    assert [(v.tm_status, v.tm_note) for v in out] == [("not_run", "TMbed is not installed.")] * 2


def test_a_predictor_over_its_deadline_is_stopped_with_its_children(tmp_path, monkeypatch):
    pidfile = tmp_path / "child.pid"
    script = tmp_path / "tmhmm"
    script.write_text(f"#!/bin/sh\nsleep 60 &\necho $! > {pidfile}\nwait\n")
    script.chmod(0o755)
    monkeypatch.setenv("_MRDB_TM_DEADLINE", str(tm.time.monotonic() + 1.5))
    start = tm.time.monotonic()
    counts, note = tm.predict(tm.Predictor("tmhmm", "TMHMM 2.0d", (str(script),)), {"q": "AAA"}, 1, tmp_path)
    assert (counts, note) == ({}, "TM-helix prediction exceeded the time available for this job.")
    assert tm.time.monotonic() - start < 10
    child = int(pidfile.read_text())
    for _ in range(50):   # the killed child is reaped by init shortly after
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        tm.time.sleep(0.1)
    else:
        raise AssertionError("the predictor's child process survived the timeout")


def test_annotate_skips_sequences_over_the_length_limit_before_the_cap(tmp_path, monkeypatch):
    verdicts = [_V("long", "type_I_rhodopsin"), _V("a", "type_I_rhodopsin"), _V("b", "type_I_rhodopsin")]
    seqs = {"long": "M" * 11, "a": "M" * 10, "b": "M" * 5}
    asked = []
    monkeypatch.setattr(tm, "select", lambda mode, tmhmm: (tm.Predictor("tmbed", "TMbed 1.0.2", ("tmbed",)), None))
    monkeypatch.setattr(tm, "predict", lambda p, batch, threads, wd: (asked.append(list(batch)) or {q: () for q in batch}, ""))
    out = tm.annotate(verdicts, seqs, 1, tmp_path, max_queries=1, max_length=10)
    assert asked == [["a"]]
    assert [(v.tm_status, v.tm_note) for v in out] == [
        ("not_run", tm.too_long_note(10)), ("predicted", None), ("not_run", tm.capped_note(1))]
