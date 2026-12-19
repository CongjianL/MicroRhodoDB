"""Optional transmembrane alpha-helix predictions for the identification report."""
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, replace
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

MODES = ("auto", "tmbed", "tmhmm", "none")
DISABLED = "TM-helix prediction was disabled."
INSTALL = (
    'Install TMbed with pip install "transformers<5" git+https://github.com/BernhoferM/TMbed, or obtain TMHMM 2.0 '
    'under your own licence from https://services.healthtech.dtu.dk/services/TMHMM-2.0/.'
)


@dataclass(frozen=True)
class Predictor:
    kind: str
    name: str
    command: tuple[str, ...]
    model: Path | None = None


def _tmbed(model):
    # Discover without importing PyTorch or loading weights into the identification process.
    spec = find_spec("tmbed")
    if spec is None or not spec.origin:
        return None, "TMbed is not installed."
    try:
        release = version("tmbed")
    except PackageNotFoundError:
        return None, "TMbed package metadata is unavailable."
    cnn = Path(spec.origin).parent / "models" / "cnn"
    if not any(cnn.glob("*.pt")):
        return None, "TMbed classifier weights are unavailable."
    if model and not (
        (model / "config.json").is_file()
        and (model / "spiece.model").is_file()
        and any((model / name).is_file() for name in (
            "model.safetensors", "model.safetensors.index.json", "pytorch_model.bin", "pytorch_model.bin.index.json",
        ))
    ):
        return None, "TMbed model files are unavailable in MRDB_TMBED_MODEL."
    return Predictor("tmbed", f"TMbed {release}", (sys.executable, "-m", "tmbed"), model), None


def _tmhmm_version(executable):
    # DTU distributions normally include their version in the resolved installation path.
    pattern = r"(?i)tmhmm[-_\s]*(?:version\s*)?v?(2\.0[a-z]?)\b"
    match = re.search(pattern, str(Path(executable).resolve()))
    if match is None:
        try:
            proc = subprocess.run([executable, "--version"], stdin=subprocess.DEVNULL, capture_output=True,
                                  text=True, errors="replace", timeout=2)
            match = re.search(pattern, proc.stdout + proc.stderr)
        except (OSError, subprocess.TimeoutExpired):
            pass
    return match[1].lower() if match else "2.0"


def select(mode=None, tmhmm=None, model=None):
    """Return a predictor or a short reason it cannot run. Auto prefers an installed TMbed."""
    mode = mode or os.getenv("MRDB_TM") or "auto"
    if mode not in MODES:
        raise ValueError(f"invalid MRDB_TM value {mode!r}; choose {', '.join(MODES)}")
    if mode == "none":
        return None, DISABLED
    if mode in ("auto", "tmbed"):
        model = model or os.getenv("MRDB_TMBED_MODEL")
        predictor, reason = _tmbed(Path(model).expanduser() if model else None)
        if predictor or mode == "tmbed":
            return predictor, reason
    executable = shutil.which(tmhmm or os.getenv("MRDB_TMHMM") or "tmhmm")
    if executable is None:
        note = "TMHMM 2.0 executable was not found."
        return None, f"{reason} {note}" if mode == "auto" else note
    return Predictor("tmhmm", f"TMHMM {_tmhmm_version(executable)}", (executable,)), None


def _tmbed_segments(output, sequences):
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    segments = {}
    for header, sequence, labels in zip(lines[::3], lines[1::3], lines[2::3]):
        key = header[1:]
        if (header.startswith(">") and key in sequences and len(sequence) == len(labels) == len(sequences[key])
                and re.fullmatch(r"[HhBbS.]+", labels)):
            segments[key] = tuple((helix.start() + 1, helix.end()) for helix in re.finditer(r"[Hh]+", labels))
    return segments


def _tmhmm_segments(output, sequences):
    segments = {}
    for line in output.splitlines():
        match = re.match(r"^(\S+)\s+.*?\bPredHel=(\d+)\s+Topology=([io](?:\d+-\d+[io])*)\s*$", line)
        if match and match[1] in sequences:
            helices = tuple((int(start), int(end)) for start, end in re.findall(r"(\d+)-(\d+)", match[3]))
            if len(helices) == int(match[2]) and all(1 <= start <= end <= len(sequences[match[1]])
                                                      for start, end in helices):
                segments[match[1]] = helices
    return segments


def _kill_group(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    proc.wait()


def predict(predictor, seqs, threads, workdir):
    """Predict a batch using internal IDs. Missing results can be reported per query."""
    deadline = os.getenv("_MRDB_TM_DEADLINE")
    timeout = float(deadline) - time.monotonic() if deadline else None
    timeout_note = "TM-helix prediction exceeded the time available for this job."
    if timeout is not None and timeout <= 0:
        return {}, timeout_note
    with TemporaryDirectory(prefix="tm_", dir=workdir) as tmp:
        fasta = Path(tmp) / "queries.faa"
        fasta.write_text("".join(f">{key}\n{seq}\n" for key, seq in seqs.items()))
        args = list(predictor.command)
        output = Path(tmp) / "predictions"
        env = os.environ.copy()
        if predictor.kind == "tmbed":
            args += ["predict", "-f", str(fasta), "-p", str(output), "--out-format", "0",
                     "--threads", str(threads), "--no-use-gpu"]
            if predictor.model:
                args += ["--model-dir", str(predictor.model)]
                # Upstream gives HF_HOME precedence over --model-dir.
                env.pop("HF_HOME", None)
        else:
            args += ["-short", str(fasta)]
        stdout_path = output if predictor.kind == "tmhmm" else Path(os.devnull)
        # Server TMbed uses threads. Keep it in the job's process group so deleting the job also kills TMbed.
        own_group = predictor.kind != "tmbed" or not env.get("_MRDB_TM_IN_JOB_GROUP")
        try:
            with stdout_path.open("w") as stdout:
                proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=stdout, stderr=subprocess.DEVNULL,
                                        env=env, cwd=tmp, start_new_session=own_group)
                try:
                    proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    if own_group:
                        _kill_group(proc)
                    else:
                        proc.kill()
                        proc.wait()
                    return {}, timeout_note
            raw = output.read_text(errors="replace") if output.is_file() else ""
        except OSError:
            return {}, f"{predictor.name} could not be run."
        segments = _tmbed_segments(raw, seqs) if predictor.kind == "tmbed" else _tmhmm_segments(raw, seqs)
        note = (f"{predictor.name} exited with an error." if proc.returncode else
                f"{predictor.name} returned no prediction for this query.")
        return segments, note


def capped_note(max_queries):
    return (f"TM helices are predicted for the first {max_queries} queries with a rhodopsin domain in a run; "
            "run mrdb-identify locally to predict them all.")


def too_long_note(max_length):
    return (f"TM helices are predicted for rhodopsin domains (with 15-residue flanks) of up to {max_length:,} "
            "residues in a run; run mrdb-identify locally for longer ones.")


def annotate(verdicts, seqs, threads, workdir, *, mode=None, tmhmm=None, max_queries=None, max_length=None,
             selection=None, starts=None):
    """Add TM-helix fields to verdicts with a rhodopsin domain, in input order. Sequences longer than max_length are
    skipped (TMbed's memory grows with length); of the rest, the first max_queries are predicted.
    `seqs` may hold each query's domain segment rather than the whole protein, with `starts` giving the 1-based
    position of each segment in its protein; helix positions are reported in protein coordinates.
    Only the tm_* fields change, so an identification never depends on the predictor."""
    eligible = [v.query for v in verdicts if v.detection != "not_a_rhodopsin"]
    if not eligible:
        return list(verdicts)
    too_long = {q for q in eligible if max_length is not None and len(seqs[q]) > max_length}
    fitting = [q for q in eligible if q not in too_long]
    run = fitting if max_queries is None else fitting[:max_queries]
    predictor, note = selection if selection is not None else select(mode, tmhmm)
    segments, note = (predict(predictor, {q: seqs[q] for q in run}, threads, workdir) if predictor and run
                      else ({}, note))
    capped, out = set(fitting) - set(run), []
    for v in verdicts:
        if v.query in segments:
            shift = (starts or {}).get(v.query, 1) - 1
            helices = tuple((a + shift, b + shift) for a, b in segments[v.query])
            v = replace(v, tm_status="predicted", tm_helices=len(helices), tm_segments=helices,
                        tm_predictor=predictor.name)
        elif predictor and v.query in too_long:
            v = replace(v, tm_status="not_run", tm_note=too_long_note(max_length))
        elif predictor and v.query in capped:
            v = replace(v, tm_status="not_run", tm_note=capped_note(max_queries))
        elif v.query in eligible:
            v = replace(v, tm_status="not_run", tm_note=note)
        out.append(v)
    return out
