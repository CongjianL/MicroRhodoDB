"""Optional predictor discovery and parsing without real model weights."""
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "identify" / "src"))
from mrdb_identify import tm  # noqa: E402


def test_tmbed_counts_only_runs_of_alpha_helix_and_handles_missing_queries(tmp_path, monkeypatch):
    model = tmp_path / "mounted"
    monkeypatch.setenv("HF_HOME", "upstream-cache")
    monkeypatch.delenv("_MRDB_TM_DEADLINE", raising=False)

    def run(args, *, env, **kwargs):
        assert args[:4] == [sys.executable, "-m", "tmbed", "predict"]
        assert args[args.index("--threads") + 1] == "4"
        assert "--no-use-gpu" in args
        assert args[args.index("--model-dir") + 1] == str(model)
        assert "HF_HOME" not in env
        assert Path(args[args.index("-f") + 1]).read_text().startswith(">query000000\n")
        Path(args[args.index("-p") + 1]).write_text(
            ">query000000\nAAAAAAAAAAAA\n.HHhBbShhSS.\n>query000001\nAA\nSS\n"
        )
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(tm.subprocess, "run", run)
    predictor = tm.Predictor("tmbed", "TMbed 1.0.2", (sys.executable, "-m", "tmbed"), model)
    counts, note = tm.predict(predictor, {"a|example": "A" * 12, "b": "AA", "missing": "AA"}, 4, tmp_path)
    assert counts == {"a|example": 2, "b": 0}
    assert "no prediction" in note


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
    tm_predictor: str | None = None
    tm_note: str | None = None


def test_annotate_predicts_the_first_max_queries_with_a_domain_in_input_order(tmp_path, monkeypatch):
    verdicts = [_V("a", "type_I_rhodopsin"), _V("u", "not_a_rhodopsin"), _V("b", "heliorhodopsin"),
                _V("c", "type_I_rhodopsin")]
    seqs = {"a": "MA", "u": "MU", "b": "MB", "c": "MC"}
    asked = []
    predictor = tm.Predictor("tmbed", "TMbed 1.0.2", ("tmbed",))
    monkeypatch.setattr(tm, "select", lambda mode, tmhmm: (predictor, None))
    monkeypatch.setattr(tm, "predict", lambda p, batch, threads, wd: (asked.append(list(batch)) or {q: 7 for q in batch}, ""))
    out = tm.annotate(verdicts, seqs, 2, tmp_path, max_queries=2)
    assert asked == [["a", "b"]]
    assert [(v.query, v.tm_status, v.tm_helices) for v in out] == [
        ("a", "predicted", 7), ("u", None, None), ("b", "predicted", 7), ("c", "not_run", None)]
    assert out[3].tm_note == tm.capped_note(2) and out[1] == verdicts[1]
    assert [replace(v, tm_status=None, tm_helices=None, tm_predictor=None, tm_note=None) for v in out] == verdicts
    assert [v.tm_status for v in tm.annotate(verdicts, seqs, 2, tmp_path)] == ["predicted", None, "predicted", "predicted"]


def test_annotate_without_a_predictor_reports_why_not_the_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(tm, "select", lambda mode, tmhmm: (None, "TMbed is not installed."))
    out = tm.annotate([_V("a", "type_I_rhodopsin"), _V("b", "type_I_rhodopsin")], {"a": "M", "b": "M"}, 1, tmp_path,
                      max_queries=1)
    assert [(v.tm_status, v.tm_note) for v in out] == [("not_run", "TMbed is not installed.")] * 2
