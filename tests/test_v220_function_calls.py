"""The rules rerun after signed decisions (pipeline/v220/function_calls_v220.py)."""

import sys
from pathlib import Path

import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "pipeline" / "v220"))
import function_calls_v220 as fc  # noqa: E402

V210 = fc.v210


def record(**kw):
    row = dict(func_class="unresolved", evidence_level="E5", basis="insufficient", helixc_motif="TSD", motif_class="unassigned",
               exp_class=None, e2_ref=None, e2_identity=None, clade_function="anion_pump", override_rule=None, call_conflict=0,
               call_conflict_exact=0, call_conflict_detail=None, is_engineered=0, representative_source_acc=None, is_member=1,
               func_class_v14=None)
    return row | kw


def e1(acc, **kw):
    return record(func_class="anion_pump", evidence_level="E1", basis="experimental:this_protein", exp_class="anion_pump",
                  representative_source_acc=acc) | kw


LEGACY = dict(func_class="proton_pump", evidence_level="E4", basis="legacy_v14_motif_untestable:TSD",
              func_class_v14="proton_pump")
BEFORE = {"P1": e1("A1"), "P2": e1("A2"), "N1": record(**LEGACY), "R1": record(**LEGACY), "W1": record(**LEGACY),
          "O1": record(**LEGACY)}
AFTER = BEFORE | {
    "N1": BEFORE["N1"] | dict(func_class="anion_pump", evidence_level="E1", basis="experimental:this_protein",
                              exp_class="anion_pump", representative_source_acc="A3"),
    "R1": BEFORE["R1"] | dict(func_class="anion_pump", basis=f"curated_rule:{fc.GROUP_RULE}:TSD", override_rule=fc.GROUP_RULE),
    "W1": BEFORE["W1"] | dict(func_class="unresolved", evidence_level="E5", basis="insufficient")}
CLADES = ({a: "B" for a in BEFORE}, {})
SIGNED = {"N1", "R1", "W1"}
ENTRIES = {"A1": "P1", "A2": "P2", "A3": "N1"}


def hits(*rows):
    return pd.DataFrame(rows, columns=V210.HIT_FIELDS)


def run(after=AFTER, new_hits=hits(), signed=SIGNED):
    changed, consensus = fc.follow_up(BEFORE, after, ENTRIES, hits(), new_hits, CLADES, signed)
    return {(a, f): new for a, f, _, new in changed}, consensus


def test_signed_calls_stay_and_the_new_e1_record_votes():
    got, consensus = run()
    assert got == {}
    (row,) = [r for r in consensus.itertuples() if r.group_id == "B"]
    assert (row.n_E1, row.clade_function) == (3, "anion_pump")


def test_the_rules_alone_would_undo_the_signed_calls():
    """Why the calls need the exemption: the clade's own class raises the group rule to E3, and the v1.4 label returns."""
    got, _ = run(signed={"N1"})
    assert got["R1", "evidence_level"] == "E3"
    assert (got["W1", "func_class"], got["W1", "evidence_level"]) == ("proton_pump", "E4")


def test_a_new_e1_record_transfers_to_its_close_relatives():
    got, _ = run(new_hits=hits(("O1", "N1", 0.95, 1.0, 1.0, 400.0)))
    assert (got["O1", "func_class"], got["O1", "evidence_level"], got["O1", "e2_ref"]) == ("anion_pump", "E2", "A3")


def test_a_new_transfer_to_a_signed_call_stops_the_build():
    with pytest.raises(ValueError, match="W1: the E1 records that can transfer"):
        run(new_hits=hits(("W1", "N1", 0.95, 1.0, 1.0, 400.0)))


OLD_HIT, NEW_HIT = ("W1", "P1", 0.92, 1.0, 1.0, 400.0), ("W1", "N1", 0.95, 1.0, 1.0, 420.0)
WITH_E2 = dict(func_class="anion_pump", evidence_level="E2", e2_ref="A1", e2_identity=0.92,
               basis="experimental_ortholog:A1@0.92:same_clade")


def run_withdrawn(new_hits, new_class="anion_pump"):
    """W1 had a transfer from P1 and a signed decision withdrew its call; N1 is the new E1 record."""
    pump = {"anion_pump": "anion_pump", "proton_pump_outward": "proton_pump"}[new_class]
    before = BEFORE | {"W1": BEFORE["W1"] | WITH_E2}
    after = AFTER | {"N1": AFTER["N1"] | dict(exp_class=new_class, func_class=pump),
                     "W1": before["W1"] | dict(func_class="unresolved", evidence_level="E5", basis="insufficient", e2_ref=None,
                                               e2_identity=None)}
    return fc.follow_up(before, after, ENTRIES, hits(OLD_HIT), new_hits, CLADES, SIGNED)[0]


def test_a_signed_call_stays_while_its_e1_relatives_do():
    assert run_withdrawn(hits(OLD_HIT)) == []


@pytest.mark.parametrize("new_hits, new_class", [
    (hits(OLD_HIT, NEW_HIT), "anion_pump"),            # a closer E1 record
    (hits(OLD_HIT, NEW_HIT), "proton_pump_outward"),   # a contradicting one: the rules then give no transfer at all
    (hits(), "anion_pump"),                            # the E1 record is gone
])
def test_other_e1_relatives_of_a_signed_call_stop_the_build(new_hits, new_class):
    with pytest.raises(ValueError, match="W1: the E1 records that can transfer"):
        run_withdrawn(new_hits, new_class)


def test_a_signed_e2_call_that_the_rules_confirm_passes():
    signed_e2 = AFTER | {"W1": BEFORE["W1"] | WITH_E2 | dict(e2_ref="A3", e2_identity=0.95)}
    assert run(after=signed_e2, new_hits=hits(NEW_HIT))[0] == {}


def test_an_engineered_e1_record_does_not_vote():
    _, consensus = run(AFTER | {"N1": AFTER["N1"] | {"is_engineered": 1, "exp_class": "proton_pump_outward",
                                                     "func_class": "proton_pump"}})
    assert [r.n_E1 for r in consensus.itertuples() if r.group_id == "B"] == [2]


def test_the_published_calls_must_follow_the_rules():
    with pytest.raises(ValueError, match="published calls: \\['O1'\\]"):
        fc.follow_up(BEFORE | {"O1": BEFORE["O1"] | {"func_class": "sensory"}}, AFTER, {}, hits(), hits(), CLADES, SIGNED)


def test_a_signed_motif_mismatch_ruling_declines_the_named_e1_record():
    """V220-C4: a decision gives W1 the motif-mismatch ruling against N1 (source entry A3), the new E1 record the rules would
    transfer from; the call stays, and the ruling holds only against the record it names."""
    ruled = AFTER | {"W1": BEFORE["W1"] | dict(func_class="unresolved", evidence_level="E5", basis="e2_motif_mismatch:A3:--DvsTSD",
                                               override_rule="e2_motif_mismatch_v162")}
    transfer = hits(("W1", "N1", 0.95, 1.0, 1.0, 400.0))
    assert run(after=ruled, new_hits=transfer, signed={"N1", "R1"})[0] == {}
    other = ruled | {"W1": ruled["W1"] | {"basis": "e2_motif_mismatch:A1:--DvsTSD"}}
    with pytest.raises(ValueError, match="W1: the E1 records that can transfer"):
        run(after=other, new_hits=transfer, signed={"N1", "R1"})


@pytest.mark.parametrize("change, new_hits", [
    ({"override_rule": "audit_rule_X"}, None),                      # another signed rule with a mismatch basis
    ({"basis": "e2_motif_mismatch:A3:"}, None),                     # malformed basis
    ({"func_class": "anion_pump", "evidence_level": "E4"}, None),   # a ruling keeps an unresolved E5 call
    ({}, (("W1", "N1", 0.95, 1.0, 1.0, 400.0), ("W1", "P1", 0.93, 1.0, 1.0, 390.0))),   # a second E1 record
])
def test_a_motif_mismatch_ruling_holds_only_in_its_exact_form(change, new_hits):
    ruled = AFTER | {"W1": BEFORE["W1"] | dict(func_class="unresolved", evidence_level="E5", basis="e2_motif_mismatch:A3:--DvsTSD",
                                               override_rule="e2_motif_mismatch_v162") | change}
    with pytest.raises(ValueError, match="W1: the E1 records that can transfer"):
        run(after=ruled, new_hits=hits(*(new_hits or (("W1", "N1", 0.95, 1.0, 1.0, 400.0),))), signed={"N1", "R1"})


def test_an_inherited_motif_mismatch_ruling_needs_a_new_decision_when_its_e1_record_changes():
    """MRDB003411 (v1.6.2): the ruling names P1, which could transfer before the decisions. It holds while P1 is unchanged,
    and stops the build when P1 is gone or changes class."""
    ruling = dict(func_class="unresolved", evidence_level="E5", basis="e2_motif_mismatch:A1:DTEvsTSD",
                  override_rule="e2_motif_mismatch_v162")
    before = BEFORE | {"W1": BEFORE["W1"] | ruling}
    after = AFTER | {"W1": before["W1"]}
    hit = hits(("W1", "P1", 0.95, 1.0, 1.0, 400.0))

    def follow(after, new_hits):
        return fc.follow_up(before, after, ENTRIES, hit, new_hits, CLADES, {"N1", "R1"})[0]

    assert follow(after, hit) == []
    for changed_after, new_hits in [(after, hits()),   # P1 is gone
                                    (after | {"P1": after["P1"] | dict(exp_class="proton_pump_outward", func_class="proton_pump")},
                                     hit)]:            # P1 changes class
        with pytest.raises(ValueError, match="W1: the E1 records that can transfer"):
            follow(changed_after, new_hits)
