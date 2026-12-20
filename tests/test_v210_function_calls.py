"""The function-call rerun on new clades (pipeline/v210/function_calls_v210.py) and the placement rows of MR_RT_005."""

import sys
from pathlib import Path

import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "pipeline" / "v210"))
import function_calls_v210 as fc  # noqa: E402
import reference_tree_v210 as rt  # noqa: E402


def record(**kw):
    row = dict(func_class="unresolved", evidence_level="E5", basis="insufficient", helixc_motif="DTD",
               motif_class="proton_pump", exp_class=None, e2_ref=None, e2_identity=None, clade_function=None,
               override_rule=None, call_conflict=0, call_conflict_exact=0, call_conflict_detail=None, is_engineered=0,
               representative_source_acc=None, is_member=1, func_class_v14=None)
    return row | kw


def e1(acc):
    return record(func_class="proton_pump", evidence_level="E1", basis="experimental:this_protein",
                  exp_class="proton_pump_outward", clade_function="proton_pump",
                  representative_source_acc=acc)


ROWS = {
    "P1": e1("E1A"), "P2": e1("E1B"),
    "M1": record(func_class="proton_pump", evidence_level="E4", basis="legacy_v14_concordant_motif:DTD",
                 func_class_v14="proton_pump"),
    "C1": record(func_class="proton_pump", evidence_level="E4", basis="curated_rule:DTK_EsR_group:DTK", helixc_motif="DTK",
                 motif_class="sensory_like", override_rule="DTK_EsR_group", func_class_v14="sensory", call_conflict=1),
    "S1": record(override_rule="audit_rule_x", basis="audit_rule_x:DSE", func_class_v14="proton_pump"),
    "H1": record(func_class="proton_pump", evidence_level="E4", basis="legacy_v14_concordant_motif:DTD",
                 func_class_v14="proton_pump"),
}
HITS = pd.DataFrame([("H1", "P1", 0.95, 1.0, 1.0, 400.0)], columns=fc.HIT_FIELDS)
OLD = ({a: ("A" if a in ("P1", "P2") else None) for a in ROWS}, {})
NEW = ({a: "B" for a in ROWS} | {"S1": "C"}, {})


def run(rows, new=NEW):
    changed, consensus = fc.changes(rows, {}, HITS, OLD, new)
    return {(a, f): new for a, f, _, new in changed}, consensus


def test_calls_follow_the_new_clade():
    got, consensus = run(ROWS)
    assert dict(zip(consensus.group_id, consensus.clade_function))["B"] == "proton_pump"
    assert got["M1", "evidence_level"] == "E3" and got["M1", "basis"] == "motif+phylogeny:B"
    assert got["H1", "evidence_level"] == "E2" and got["H1", "e2_ref"] == "E1A" and got["H1", "e2_identity"] == 0.95
    assert not any(f == "func_class" for _, f in got)


def test_a_record_takes_its_clades_function_if_its_subclade_has_none():
    """The step v1.6.0 to v2.0.1 missed: the old clades repeat that, the new ones follow the rule, under any pandas."""
    rows = {"P1": e1("E1A"), "P2": e1("E1B"),
            "M1": record(func_class="proton_pump", evidence_level="E4", basis="legacy_v14_concordant_motif:DTD",
                         func_class_v14="proton_pump"),
            "M2": record(is_member=0)}
    clades = ({a: "A" for a in rows}, {"M1": "A.1", "M2": "A.1"})
    changed, _ = fc.changes(rows, {}, HITS, clades, clades)
    assert {(a, f): new for a, f, _, new in changed} == {
        ("M1", "evidence_level"): "E3", ("M1", "basis"): "motif+phylogeny:A", ("M1", "clade_function"): "proton_pump",
        ("M2", "clade_function"): "proton_pump"}
    assert fc.clade_function({"A": "x", "A.1": "y"}, "A", "A.1") == "y"
    assert fc.clade_function({"A": "x", "A.1": None}, "A", "A.1", fall_back=False) is None
    assert fc.clade_function({}, None, None) is None


def test_a_curated_rule_goes_where_e2_replaces_it():
    hits = pd.DataFrame([("C1", "P1", 0.97, 1.0, 1.0, 400.0)], columns=fc.HIT_FIELDS)
    changed, _ = fc.changes(ROWS, {}, hits, OLD, NEW)
    got = {(a, f): new for a, f, _, new in changed}
    assert got["C1", "evidence_level"] == "E2" and got["C1", "override_rule"] is None
    assert got["C1", "call_conflict_detail"].endswith("action=flag_only_E2")


def test_signed_calls_stay():
    got, _ = run(ROWS)
    # the clade confirms the curated class, the motif does not: the call is neither raised nor withdrawn
    assert {f for a, f in got if a == "C1"} == {"clade_function"}
    assert not any(a == "S1" for a, _ in got)
    with pytest.raises(ValueError, match="S1: the new clades would change a call set by a signed decision"):
        run(ROWS, ({a: "B" for a in ROWS}, {}))


def test_published_calls_must_follow_the_rules():
    with pytest.raises(ValueError, match="published calls on the old clades: \\['M1'\\]"):
        run(ROWS | {"M1": ROWS["M1"] | {"func_class": "sensory"}})


def placement(**kw):
    return dict(source_acc="Q", model_tag="LG_G4", best_edge="7", best_lwr="0.95", best_pendant="0.2",
                clade_id="MR_CLD5_007", clade_lwr="0.95", subclade_id="MR_CLD5_007.01", subclade_lwr="0.92",
                n_credible95="1", lwr_weighted_pendant="0.2", clade_call="assigned", subclade_call="assigned",
                placement_qc="ok") | kw


def test_placement_rows():
    row = rt.placement_row(placement())
    assert (row["clade_id"], row["subclade_id"], row["best_edge"]) == ("MR_CLD5_007", "MR_CLD5_007.01", "E0007")
    far = rt.placement_row(placement(placement_qc="long_pendant"))
    assert (far["clade_id"], far["placement_clade_id"], far["clade_call_qc"]) == (None, "MR_CLD5_007", "distant_assigned")
    backbone = rt.placement_row(placement(clade_id="", clade_lwr="0.0", clade_call="unassigned", subclade_id="MR_CLD5_B02"))
    assert (backbone["clade_id"], backbone["subclade_id"], backbone["clade_lwr"]) == ("MR_CLD5_B02", None, 0.92)
    out = rt.placement_row(placement(clade_id=rt.OUTGROUP, subclade_id="", clade_call=rt.OUTGROUP, subclade_call=rt.OUTGROUP))
    assert (out["clade_id"], out["placement_clade_id"], out["placement_clade_label"]) == (None, None, rt.OUTGROUP)


def test_the_reference_package_is_intact():
    rt.verify_package()
