"""Tips of the v2.1.0 reference tree (pipeline/v210/assemble_tips_v210.py)."""
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "pipeline" / "v210"))
import assemble_tips_v210 as tips  # noqa: E402


@pytest.fixture
def core(tmp_path):
    """A core file in which every MR_RT_003 tip is fit for its role."""
    path = tmp_path / "core.sqlite"
    with closing(sqlite3.connect(path)) as con:
        con.executescript("""
            CREATE TABLE record (mrdb_acc TEXT, sequence TEXT); CREATE TABLE source_entry (source_acc TEXT, mrdb_acc TEXT);
            CREATE TABLE membership (mrdb_acc TEXT, membership_status TEXT);
            CREATE TABLE record_qc (mrdb_acc TEXT, has_retinal_lysine INTEGER);
            CREATE TABLE record_architecture_flag (mrdb_acc TEXT, flag TEXT);""")
        for i, tip in enumerate(tips.read_tsv(tips.OLD / "tips.tsv")):
            status = "heliorhodopsin" if tip["tip_role"] == tips.OUTGROUP else "typeI_member_core"
            con.execute("INSERT INTO record VALUES (?, 'MKAA')", (f"R{i}",))
            con.execute("INSERT INTO source_entry VALUES (?, ?)", (tip["source_acc"], f"R{i}"))
            con.execute("INSERT INTO membership VALUES (?, ?)", (f"R{i}", status))
            con.execute("INSERT INTO record_qc VALUES (?, 1)", (f"R{i}",))
        con.commit()
    return path


def test_the_tip_set_is_that_of_mr_rt_003_without_the_exclusions(core, tmp_path):
    tips.main(["--core", str(core), "--out", str(tmp_path / "tree")])
    old = [t["source_acc"] for t in tips.read_tsv(tips.OLD / "tips.tsv")]
    new = [t["source_acc"] for t in tips.read_tsv(tmp_path / "tree" / "tips.tsv")]
    assert set(old) - set(new) == {"A0A9E8S8N4"} and len(new) == len(set(new)) == 471   # MRDB005035, no lysine
    seqs = tips.read_fasta(tmp_path / "tree" / "tips.faa")
    assert list(seqs) == new and all(seqs.values()) and "-" not in "".join(seqs.values())


@pytest.mark.parametrize("change, reason", [
    ("UPDATE membership SET membership_status = 'decoy_or_rejected' WHERE mrdb_acc = 'R0'", "status decoy_or_rejected"),
    ("UPDATE record_qc SET has_retinal_lysine = 0 WHERE mrdb_acc = 'R0'", "no retinal lysine"),
    ("INSERT INTO record_architecture_flag VALUES ('R0', 'gene_model_fusion')", "flag gene_model_fusion")])
def test_a_tip_unfit_at_its_current_call_stops_the_build(core, tmp_path, change, reason):
    with closing(sqlite3.connect(core)) as con:
        con.execute(change)
        con.commit()
    with pytest.raises(SystemExit, match=reason):
        tips.main(["--core", str(core), "--out", str(tmp_path / "tree")])
