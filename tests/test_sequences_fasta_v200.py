"""Release checks for the v2.0.1 sequences FASTA, rebuilt from MRDB_DB200 by tools/export_sequences_fasta.py."""

import hashlib
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "tools/export_sequences_fasta.py"
ASSET = "releases/v2.0.1/microrhododb_v2.0.1_sequences.fasta"
HEADER = re.compile(r"^>(MRDB\d{6}) rep=(\S+) sources=(\S+) status=(\S+) evidence=(E[1-5]) func=(\S+) "
                    r"clade=(\S+) engineered=([01])$")

pytestmark = pytest.mark.skipif(not os.getenv("MRDB_DB200"), reason="Set MRDB_DB200 to the v2.0.1 core file")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("fasta")
    paths = []
    for name in ("a.fasta", "b.fasta"):
        path = out / name
        subprocess.run([sys.executable, str(SCRIPT), "--core", os.environ["MRDB_DB200"], "--out", str(path)],
                       check=True, capture_output=True, text=True)
        paths.append(path)
    return paths


def parse(path):
    entries, header, lines = [], None, []
    for line in path.read_text(encoding="ascii").split("\n")[:-1]:
        if line.startswith(">"):
            if header:
                entries.append((header, lines))
            header, lines = line, []
        else:
            lines.append(line)
    entries.append((header, lines))
    return entries


def test_rebuild_is_byte_identical_and_matches_binaries(built):
    a, b = (p.read_bytes() for p in built)
    assert a == b
    assert a.endswith(b"\n") and b"\r" not in a
    row = f"| `{ASSET}` | {len(a)} | `{hashlib.sha256(a).hexdigest()}` |"
    assert row in (REPO / "BINARIES.md").read_text()


def test_one_entry_per_record_with_its_sequence_and_source_entries(built):
    entries = parse(built[0])
    con = sqlite3.connect(f"file:{Path(os.environ['MRDB_DB200']).resolve()}?mode=ro", uri=True)
    records = {acc: (seq, sha, rep, eng) for acc, seq, sha, rep, eng in con.execute(
        "SELECT mrdb_acc, sequence, sequence_sha256, representative_source_acc, is_engineered FROM record")}
    calls = {acc: (st, ev, fc) for acc, st, ev, fc in con.execute(
        "SELECT mrdb_acc, membership_status, evidence_level, func_class FROM membership JOIN function_call USING (mrdb_acc)")}
    source_of = dict(con.execute("SELECT source_acc, mrdb_acc FROM source_entry"))
    con.close()

    assert len(entries) == len(records) == 5299
    accs = [HEADER.match(h).group(1) for h, _ in entries]
    assert accs == sorted(records)
    seen = []
    for header, lines in entries:
        acc, rep, sources, status, evidence, func, clade, engineered = HEADER.match(header).groups()
        seq, sha, want_rep, want_eng = records[acc]
        assert all(len(line) == 60 for line in lines[:-1]) and 0 < len(lines[-1]) <= 60, acc
        joined = "".join(lines)
        assert joined == seq and hashlib.sha256(joined.encode()).hexdigest() == sha, acc
        listed = sources.split(",")
        assert rep == want_rep == listed[0] and listed[1:] == sorted(listed[1:]), acc
        assert all(source_of[s] == acc for s in listed), acc
        assert (status, evidence, func) == calls[acc] and int(engineered) == want_eng, acc
        seen += listed
    assert len(seen) == len(set(seen)) == len(source_of) == 5466


def clade_tokens_v200(con):
    """clade token per record from the current MR_RT_003 assignment (written here, not imported from the tool):
    a confident clade (clade_id, else clade_label, outgroup tips excluded), TENTATIVE:<placement clade> for a
    distant assignment, none otherwise."""
    out = {}
    for acc, basis, cid, label, call, qc, pcid in con.execute(
            "SELECT r.mrdb_acc, a.basis, a.clade_id, a.clade_label, a.clade_call, a.clade_call_qc, a.placement_clade_id "
            "FROM record r LEFT JOIN clade_assignment a ON a.mrdb_acc = r.mrdb_acc AND a.tree_id = 'MR_RT_003' "
            "AND a.is_current = 1"):
        confident = (cid or label) if basis != "outgroup_tip" else None
        if confident:
            out[acc] = confident
        elif call == "assigned" and qc == "distant_assigned" and pcid:
            out[acc] = f"TENTATIVE:{pcid}"
        else:
            out[acc] = "none"
    return out


def test_clade_tokens_equal_independent_sql_and_v170(built):
    got = {HEADER.match(h).group(1): HEADER.match(h).group(7) for h, _ in parse(built[0])}
    con = sqlite3.connect(f"file:{Path(os.environ['MRDB_DB200']).resolve()}?mode=ro", uri=True)
    reps = dict(con.execute("SELECT mrdb_acc, representative_source_acc FROM record"))
    want = clade_tokens_v200(con)
    con.close()
    assert got == want
    assert sum(v == "none" for v in got.values()) == 597
    assert sum(v.startswith("TENTATIVE:") for v in got.values()) == 682
    # The v1.7.0 sequences FASTA carries the same token on the line of each record's representative source entry.
    v170 = REPO / "releases/v1.7.0/tables/sequences_v170.fasta"
    if v170.is_file():
        old = {}
        for line in v170.read_text().splitlines():
            if line.startswith(">"):
                fields = line[1:].split()
                old[fields[1]] = dict(f.split("=", 1) for f in fields[2:])["clade"]
        assert {acc: old[rep] for acc, rep in reps.items()} == got
