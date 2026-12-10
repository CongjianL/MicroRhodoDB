"""Seam 3: release gate for identification. Every release record (v1.7.0; v_master, record_clade and the MR_RT_003
placements are those of v1.6.2) is identified as if it were a query, and the result
must reproduce the curated release:

  scores          membership_score within 1e-3 of v_master.membership_score (the tolerance of the release's own CLI
                  tests, tests/test_v160_release.py), and no difference crosses the 0.70 or 0.86 threshold
  detection       every typeI_member_core record is detected as a Type-I rhodopsin; every heliorhodopsin record
                  as a heliorhodopsin
  classification  every non-tip record detected as Type-I gets its record_clade clade and subclade. The only
                  allowed differences are records whose release LWR (clade or subclade) is within 0.02 of 0.9 or
                  whose LWR-weighted pendant is within 0.05 of 1.0 (the release placements were computed on another
                  platform); they are listed
  function hint   every E2 record whose call came from the same-clade motif rule gets its E2 function as the hint.
                  Not compared, but listed: E2 calls from the v1.6.1 identical-sequence rule (basis
                  ':identical_sequence') and engineered constructs (excluded from rule E2M1 by the release)
Differences are written to MRDB_IDENTIFY_GATE_OUT (default: the test's tmp dir) and are never tuned away.

Opt-in (about 10 minutes): MRDB_IDENTIFY_GATE=1 MRDB_DB=... pytest tests/test_identify_release_gate.py
"""
import os
import shutil
import sqlite3
import sys

import pytest

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(REPO, "identify", "src"))
DB = os.environ.get("MRDB_DB", os.path.join(REPO, "releases/v1.7.0/db/microrhododb_v1.7.0.sqlite"))
TOOLS = ("hmmalign", "hmmsearch", "diamond", "mafft", "epa-ng")
LWR_BAND, PENDANT_BAND = 0.02, 0.05

pytestmark = [
    pytest.mark.skipif(os.environ.get("MRDB_IDENTIFY_GATE") != "1", reason="opt-in: set MRDB_IDENTIFY_GATE=1"),
    pytest.mark.skipif(not os.path.exists(DB), reason=f"release database not found: {DB} (set MRDB_DB)"),
    pytest.mark.skipif(any(shutil.which(t) is None for t in TOOLS), reason="pinned tools not on PATH"),
]


@pytest.fixture(scope="module")
def gate(tmp_path_factory):
    import pandas as pd
    from mrdb_identify import identify
    d = tmp_path_factory.mktemp("gate")
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rec = pd.read_sql("select v.source_acc, v.membership_status, v.membership_score, v.evidence_level, v.func_class, "
                      "v.function_basis, v.is_engineered, r.source as clade_source, r.clade_id, r.subclade_id, "
                      "p.sequence from v_master v join protein p using(source_acc) "
                      "left join record_clade r using(source_acc)", con).fillna("")
    pl = pd.read_sql("select source_acc, clade_lwr, subclade_lwr, lwr_weighted_pendant from placement "
                     "where tree_id = 'MR_RT_003' and model_tag = 'Q_pfam_F_R9'", con)
    con.close()
    fa = d / "records.faa"
    fa.write_text("".join(f">{a}\n{s}\n" for a, s in zip(rec.source_acc, rec.sequence)))
    vs = identify(str(fa), db_path=DB, workdir=str(d / "work"), threads=int(os.environ.get("MRDB_THREADS", "8")))
    V = pd.DataFrame([dict(source_acc=v.query, score=v.membership_score, detection=v.detection,
                           v_clade=v.clade_id or "", v_subclade=v.subclade_id or "", flag=v.placement_flag or "",
                           hint=v.function_hint or "", hint_note=v.hint_note or "") for v in vs])
    G = rec.drop(columns="sequence").merge(V, on="source_acc").merge(pl, on="source_acc", how="left")
    out = os.environ.get("MRDB_IDENTIFY_GATE_OUT", str(d / "identify_gate_differences.tsv"))
    return G, out


def report(G, out):
    rows = []
    add = lambda kind, d: rows.extend({"check": kind, **r} for r in d.to_dict("records"))
    dev = (G.score - G.membership_score).abs()
    crosses = ((G.score >= 0.70) != (G.membership_score >= 0.70)) | ((G.score >= 0.86) != (G.membership_score >= 0.86))
    add("score", G[(dev > 1e-3) | ((dev > 0) & crosses)])
    add("score_within_1e-3", G[(dev > 0) & (dev <= 1e-3) & ~crosses])
    add("detection_member_core", G[(G.membership_status == "typeI_member_core") & (G.detection != "type_I_rhodopsin")])
    add("detection_heliorhodopsin", G[(G.membership_status == "heliorhodopsin") & (G.detection != "heliorhodopsin")])
    P = G[(G.clade_source == "placement") & (G.detection == "type_I_rhodopsin")]
    diff = P[(P.v_clade != P.clade_id) | (P.v_subclade != P.subclade_id)]
    near = ((diff.clade_lwr - 0.9).abs() <= LWR_BAND) | ((diff.subclade_lwr - 0.9).abs() <= LWR_BAND) | \
           ((diff.lwr_weighted_pendant - 1.0).abs() <= PENDANT_BAND)
    add("classification_in_band", diff[near])
    add("classification", diff[~near])
    E2 = G[(G.evidence_level == "E2") & (G.hint != G.func_class)]
    other_rule = E2.function_basis.str.endswith(":identical_sequence") | (E2.is_engineered.astype(str) == "1")
    add("function_hint_E2", E2[~other_rule])
    add("function_hint_E2_not_motif_rule", E2[other_rule])
    import pandas as pd
    pd.DataFrame(rows).to_csv(out, sep="\t", index=False)
    return pd.DataFrame(rows), len(P)


def test_release_gate(gate):
    G, out = gate
    R, n_compared = report(G, out)
    counts = R.check.value_counts().to_dict() if len(R) else {}
    print(f"\n{len(G)} records identified; {n_compared} placed records detected as Type-I compared for clade; "
          f"differences by check: {counts}; written to {out}")
    assert len(G) == 5466
    for check in ("score", "detection_member_core", "detection_heliorhodopsin", "classification", "function_hint_E2"):
        assert counts.get(check, 0) == 0, f"{check}: {counts.get(check)} differences, see {out}"
