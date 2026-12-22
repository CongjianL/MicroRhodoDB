"""Seam 4: the verdict rules of identification, without external tools.

decide(Evidence) -> Verdict applies the agreed rules (GLOSSARY.md, docs/adr/0001):
  detection      gated 0.70 threshold (PF01036 domain, not heliorhodopsin-primary, positive Type-I margin)
  classification only Type-I queries; MR_RT_003 record rule (primary model, clade LWR >= 0.9, pendant <= 1.0)
  function hint  nearest E1 record in the query's clade, given only to a Type-I member and only if the helix-C motifs
                 are equal
Expected values are written from those rules, not computed by the code under test.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "identify", "src"))

from mrdb_identify import OUTGROUP, E1Neighbour, Evidence, IdenticalRecord, Placement, decide  # noqa: E402


def evidence(**kw):
    base = dict(query="q1", membership_score=0.95, has_domain=True, heliorhodopsin_primary=False,
                positive_typeI_margin=True, meets_member_criteria=True)
    base.update(kw)
    return Evidence(**base)


def test_detection_type_I_rhodopsin_at_the_gated_070_threshold():
    assert decide(evidence(membership_score=0.70)).detection == "type_I_rhodopsin"


def test_detection_below_070_with_a_domain_is_rhodopsin_like_not_type_I():
    assert decide(evidence(membership_score=0.6999)).detection == "rhodopsin_like_not_type_I"


def test_detection_fails_the_type_I_margin_gate_even_with_a_high_score():
    assert decide(evidence(positive_typeI_margin=False)).detection == "rhodopsin_like_not_type_I"


def test_detection_heliorhodopsin_primary_is_heliorhodopsin_whatever_the_score():
    assert decide(evidence(heliorhodopsin_primary=True, positive_typeI_margin=False)).detection == "heliorhodopsin"


def test_detection_heliorhodopsin_needs_a_retinal_lysine_only_where_the_release_says_so():
    """heliorhodopsin_lysine is None against releases before v2.1.0, which call every PF18761-primary record a
    heliorhodopsin; from v2.1.0 a heliorhodopsin without the lysine is rhodopsin-like, like a Type-I query."""
    helio = dict(heliorhodopsin_primary=True, positive_typeI_margin=False)
    assert decide(evidence(**helio)).detection == "heliorhodopsin"
    assert decide(evidence(**helio, heliorhodopsin_lysine=True)).detection == "heliorhodopsin"
    assert decide(evidence(**helio, heliorhodopsin_lysine=False)).detection == "rhodopsin_like_not_type_I"
    assert decide(evidence(**helio, heliorhodopsin_lysine=False)).classification == "not_classified"


def test_detection_without_a_rhodopsin_domain_is_not_a_rhodopsin():
    assert decide(evidence(has_domain=False, membership_score=0.0)).detection == "not_a_rhodopsin"


def test_verdict_notes_whether_the_score_meets_the_086_member_threshold():
    assert decide(evidence(membership_score=0.86)).meets_member_score is True
    assert decide(evidence(membership_score=0.8599)).meets_member_score is False
    # non-Type-I queries fail the gates, so meets_member_score is False even when membership_score >= 0.86
    assert decide(evidence(membership_score=0.95, heliorhodopsin_primary=True, positive_typeI_margin=False)).meets_member_score is False
    assert decide(evidence(membership_score=0.95, positive_typeI_margin=False)).meets_member_score is False


def placed(clade_id="MR_CLD3_017", clade_lwr=0.95, subclade_id="MR_CLD3_017.06", subclade_lwr=0.95, pendant=0.3):
    return Placement(clade_id=clade_id, clade_lwr=clade_lwr, subclade_id=subclade_id, subclade_lwr=subclade_lwr,
                     lwr_weighted_pendant=pendant)


def test_classification_assigns_clade_and_subclade_at_lwr_09_and_pendant_10():
    v = decide(evidence(placement=placed(clade_lwr=0.90, subclade_lwr=0.90, pendant=1.0)))
    assert (v.classification, v.clade_id, v.subclade_id, v.placement_flag) == \
        ("assigned", "MR_CLD3_017", "MR_CLD3_017.06", None)


def test_classification_below_lwr_09_is_unassigned():
    v = decide(evidence(placement=placed(clade_lwr=0.89, subclade_lwr=0.89)))
    assert (v.classification, v.clade_id, v.subclade_id) == ("unassigned", None, None)


def test_classification_keeps_the_clade_when_only_the_subclade_is_below_lwr_09():
    v = decide(evidence(placement=placed(subclade_lwr=0.85)))
    assert (v.classification, v.clade_id, v.subclade_id) == ("assigned", "MR_CLD3_017", None)


def test_classification_with_a_long_pendant_is_unassigned_and_flagged():
    v = decide(evidence(placement=placed(pendant=1.01)))
    assert (v.classification, v.clade_id, v.placement_flag) == ("unassigned", None, "long_pendant")


def test_type_I_query_placed_in_the_heliorhodopsin_outgroup_is_unassigned_and_flagged():
    v = decide(evidence(placement=placed(clade_id=OUTGROUP, clade_lwr=0.6, subclade_id="", subclade_lwr=0.0)))
    assert (v.classification, v.clade_id, v.placement_flag) == ("unassigned", None, "heliorhodopsin_outgroup")


def test_backbone_group_counts_as_the_clade():
    for group in ("MR_CLD3_B01", "MR_CLD5_B02"):
        v = decide(evidence(placement=placed(clade_id="", clade_lwr=0.0, subclade_id=group, subclade_lwr=0.97)))
        assert (v.classification, v.clade_id, v.subclade_id) == ("assigned", group, None)


def test_only_type_I_queries_are_classified():
    for kw in (dict(membership_score=0.5), dict(heliorhodopsin_primary=True), dict(has_domain=False)):
        v = decide(evidence(placement=placed(), **kw))
        assert (v.classification, v.clade_id) == ("not_classified", None), kw


def test_type_I_query_without_a_placement_is_unassigned_and_flagged():
    v = decide(evidence(placement=None))
    assert (v.classification, v.clade_id, v.placement_flag) == ("unassigned", None, "not_placed")


def record(is_reference_tip=False, clade_id="MR_CLD3_006", subclade_id="MR_CLD3_006.01", **kw):
    base = dict(mrdb_acc="MRDB000001", source_acc="P02945", membership_status="typeI_candidate",
                func_class="proton_pump", evidence_level="E5", clade_id=clade_id, subclade_id=subclade_id,
                is_reference_tip=is_reference_tip)
    base.update(kw)
    return IdenticalRecord(**base)


def test_identical_record_is_shown_beside_the_query_and_never_replaces_its_result():
    r = record()
    v = decide(evidence(identical_records=(r,), placement=placed()))
    assert v.identical_records == (r,)
    assert (v.detection, v.clade_id) == ("type_I_rhodopsin", "MR_CLD3_017")   # the query's own result


def test_type_I_query_identical_to_a_reference_tip_takes_the_tip_clade():
    v = decide(evidence(identical_records=(record(is_reference_tip=True),), placement=placed()))
    assert (v.classification, v.clade_id, v.subclade_id) == ("assigned", "MR_CLD3_006", "MR_CLD3_006.01")


def test_reference_tip_without_a_clade_leaves_the_query_unassigned():
    v = decide(evidence(identical_records=(record(is_reference_tip=True, clade_id=None, subclade_id=None),),
                        placement=placed()))
    assert (v.classification, v.clade_id, v.subclade_id) == ("unassigned", None, None)


def test_identical_reference_tip_does_not_classify_a_query_that_is_not_type_I():
    v = decide(evidence(membership_score=0.5, identical_records=(record(is_reference_tip=True),)))
    assert (v.classification, v.clade_id) == ("not_classified", None)


def e1(mrdb_acc, clade_id, motif, func_class, identity, bits):
    return E1Neighbour(mrdb_acc=mrdb_acc, clade_id=clade_id, helixC_motif=motif, func_class=func_class,
                       identity=identity, bits=bits)


def hinted(neighbours, motif="DTD", **kw):
    return decide(evidence(placement=placed(), helixC_motif=motif, motif_class="proton_pump",
                           e1_neighbours=tuple(neighbours), **kw))


def test_function_hint_is_the_nearest_E1_record_in_the_clade_when_motifs_are_equal():
    v = hinted([e1("MRDB000010", "MR_CLD3_017", "DTE", "proton_pump", 0.80, 300.0),
                e1("MRDB000011", "MR_CLD3_017", "DTD", "proton_pump", 0.55, 410.0)])
    assert (v.function_hint, v.hint_reference, v.hint_identity, v.hint_note) == \
        ("proton_pump", "MRDB000011", 0.55, None)


def test_function_hint_ignores_nearer_E1_records_in_other_clades():
    v = hinted([e1("MRDB000020", "MR_CLD3_006", "DTD", "anion_pump", 0.99, 900.0),
                e1("MRDB000011", "MR_CLD3_017", "DTD", "proton_pump", 0.55, 410.0)])
    assert (v.function_hint, v.hint_reference) == ("proton_pump", "MRDB000011")


def test_no_function_hint_when_the_motif_differs_from_the_nearest_E1_record_but_the_motif_is_shown():
    v = hinted([e1("MRDB000011", "MR_CLD3_017", "DTE", "proton_pump", 0.55, 410.0)])
    assert (v.function_hint, v.hint_reference, v.hint_note) == (None, "MRDB000011", "motif_differs")
    assert (v.helixC_motif, v.motif_class) == ("DTD", "proton_pump")


def test_no_function_hint_when_the_motif_contains_gaps():
    v = hinted([e1("MRDB000011", "MR_CLD3_017", "---", "proton_pump", 0.55, 410.0)], motif="---")
    assert (v.function_hint, v.hint_reference, v.hint_note) == (None, "MRDB000011", "motif_differs")


def test_no_function_hint_when_the_clade_has_no_E1_record():
    v = hinted([e1("MRDB000020", "MR_CLD3_006", "DTD", "anion_pump", 0.99, 900.0)])
    assert (v.function_hint, v.hint_reference, v.hint_note) == (None, None, "no_E1_in_clade")


def test_no_function_hint_without_a_clade():
    v = hinted([e1("MRDB000011", "MR_CLD3_017", "DTD", "proton_pump", 0.55, 410.0)],
               membership_score=0.5)
    assert (v.function_hint, v.hint_note) == (None, "not_classified")


def same_as(status, score):
    return IdenticalRecord(mrdb_acc="MRDB000099", source_acc="A0A000", membership_status=status,
                           func_class="unresolved", evidence_level="E5", clade_id="MR_CLD3_017", subclade_id=None,
                           is_reference_tip=False)


CLADE_E1 = [e1("MRDB000011", "MR_CLD3_017", "DTD", "proton_pump", 0.55, 410.0)]


def test_no_function_hint_for_a_novel_query_outside_the_member_criteria_above_or_below_086():
    """The release's E2 rule gives a call only to Type-I members; a detected candidate gets placement, no hint."""
    for score in (0.75, 0.8599, 0.88):
        v = hinted(CLADE_E1, membership_score=score, meets_member_criteria=False)
        assert (v.detection, v.classification, v.clade_id) == ("type_I_rhodopsin", "assigned", "MR_CLD3_017")
        assert (v.function_hint, v.hint_reference, v.hint_identity, v.hint_note) == (None, None, None, "not_a_member")


def test_function_hint_for_a_novel_query_that_meets_the_member_criteria():
    v = hinted(CLADE_E1, membership_score=0.86, meets_member_criteria=True)
    assert (v.function_hint, v.hint_reference, v.hint_note) == ("proton_pump", "MRDB000011", None)


def test_a_query_identical_to_a_candidate_record_gets_no_hint_whatever_its_score():
    """Identical records carry the curated status, which outranks the scorer: a candidate stays a candidate even at
    0.88 (truncated core) or with a signed E1/E2 call of its own."""
    for score in (0.83, 0.88):
        v = hinted(CLADE_E1, membership_score=score, meets_member_criteria=True,
                   identical_records=(same_as("typeI_candidate", score),))
        assert (v.function_hint, v.hint_note) == (None, "not_a_member")


def test_a_query_identical_to_a_curated_member_gets_a_hint_below_086():
    v = hinted(CLADE_E1, membership_score=0.79, meets_member_criteria=False,
               identical_records=(same_as("typeI_member_curated", 0.79),))
    assert (v.function_hint, v.hint_reference, v.hint_note) == ("proton_pump", "MRDB000011", None)


def test_rhodopsin_like_verdict_carries_the_novel_family_flag():
    v = decide(evidence(membership_score=0.41, novel_family_hit="bestrhodopsin"))
    assert (v.detection, v.novel_family_hit) == ("rhodopsin_like_not_type_I", "bestrhodopsin")
