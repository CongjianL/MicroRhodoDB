"""Verdict rules of identification (GLOSSARY.md; docs/adr/0001-identification-reads-a-frozen-release.md).

Pure functions of the evidence gathered for one query; no external tools and no database access.
"""
from dataclasses import dataclass
import re
from typing import Literal, Optional, Tuple

from .reference_sets import NearestRecord

Detection = Literal["type_I_rhodopsin", "heliorhodopsin", "rhodopsin_like_not_type_I", "not_a_rhodopsin"]
Classification = Literal["assigned", "unassigned", "not_classified"]
PlacementFlag = Literal["heliorhodopsin_outgroup", "long_pendant", "not_placed"]
HintNote = Literal["not_classified", "unassigned", "not_a_member", "no_E1_in_clade", "motif_differs"]

DETECTION_THRESHOLD = 0.70   # recommended discovery threshold since v1.6.0 (tools/mrdb_search.py, typeI_detected_070)
MEMBER_SCORE = 0.86          # frozen high-confidence threshold that release membership needs (docs/SCIENTIFIC_SCOPE.md)
# Record clade rule, the same on every reference tree (pipeline/v150/placement_assign.py, record_clades.py;
# pipeline/v210/reference_tree_v210.py)
CLADE_LWR = 0.90             # summed LWR inside a clade for clade_call 'assigned'
OUTGROUP_LWR = 0.50          # summed LWR in the heliorhodopsin outgroup for 'outgroup_heliorhodopsin'
PENDANT_MAX = 1.0            # LWR-weighted pendant length above which placement_qc is 'long_pendant'
OUTGROUP = "__outgroup__"    # group name of the heliorhodopsin outgroup in a Placement
BACKBONE_RE = re.compile(r"^MR_CLD\d_B\d{2}$")


@dataclass(frozen=True)
class PlacementBranch:
    edge: str
    lwr: float
    pendant_length: float
    distal_length: float


@dataclass(frozen=True)
class Placement:
    """Primary-model placement of one query on the release's reference tree: the best-supported level-1 group (a clade or OUTGROUP)
    and level-2 group (a subclade, a backbone group such as MR_CLD3_B01, or OUTGROUP), with their summed LWR."""
    clade_id: str
    clade_lwr: float
    subclade_id: str
    subclade_lwr: float
    lwr_weighted_pendant: float
    branches: tuple[PlacementBranch, ...] = ()


@dataclass(frozen=True)
class IdenticalRecord:
    """A release record whose sequence equals the query's, with its curated status, call and record clade."""
    mrdb_acc: str
    source_acc: str
    membership_status: str
    func_class: Optional[str]
    evidence_level: str
    clade_id: Optional[str]
    subclade_id: Optional[str]
    is_reference_tip: bool


@dataclass(frozen=True)
class E1Neighbour:
    """A release record with evidence level E1 that the query hits, with its record clade, helix-C motif and
    function call, and the hit's identity (0-1) and bit score."""
    mrdb_acc: str
    clade_id: Optional[str]
    helixC_motif: Optional[str]
    func_class: str
    identity: float
    bits: float


@dataclass(frozen=True)
class Evidence:
    """What the scorer and the other tools report for one query."""
    query: str
    membership_score: float
    has_domain: bool
    heliorhodopsin_primary: bool
    positive_typeI_margin: bool
    placement: Optional[Placement] = None
    identical_records: Tuple[IdenticalRecord, ...] = ()
    helixC_motif: Optional[str] = None
    motif_class: Optional[str] = None
    e1_neighbours: Tuple[E1Neighbour, ...] = ()
    novel_family_hit: Optional[str] = None
    # Whether a PF18761-primary query has a lysine at the retinal site of any domain. None for releases up to v2.0.x,
    # where a heliorhodopsin needs no lysine; from v2.1.0 on a heliorhodopsin needs one (pipeline/v210/
    # heliorhodopsin_rule.py), as a Type-I member does.
    heliorhodopsin_lysine: Optional[bool] = None
    # Whether the frozen scorer puts the query in a member category (high_confidence_type_I or confirmed_type_I:
    # score >= 0.86, retinal lysine, complete core, Type-I margin), the quantitative test of release membership.
    meets_member_criteria: bool = False


@dataclass(frozen=True)
class Verdict:
    query: str
    detection: Detection
    membership_score: float
    meets_member_score: bool
    novel_family_hit: Optional[str]   # best of five family HMMs beating PF01036 (tools/family_flag.py); a pointer only
    classification: Classification
    clade_id: Optional[str]
    subclade_id: Optional[str]
    placement_flag: Optional[PlacementFlag]
    identical_records: Tuple[IdenticalRecord, ...]
    helixC_motif: Optional[str]
    motif_class: Optional[str]
    function_hint: Optional[str]      # a hypothesis, never an evidence level
    hint_reference: Optional[str]     # MRDB accession of the nearest E1 record in the query's clade
    hint_identity: Optional[float]
    hint_note: Optional[HintNote]     # why there is no hint: not_classified, unassigned, not_a_member, no_E1_in_clade,
    #                                   motif_differs

    nearest_records: Tuple[NearestRecord, ...] | None = ()
    domain_model: Literal["PF01036", "PF18761"] | None = None
    domain_score: float | None = None
    domain_coverage: float | None = None
    retinal_lysine: bool | None = None
    retinal_lysine_position: int | None = None
    clade_lwr: float | None = None
    tm_helices: int | None = None
    tm_status: Literal["predicted", "not_run", "not_applicable"] = "not_applicable"
    tm_predictor: str | None = None
    tm_note: str | None = None
    sequence_length: int | None = None
    domain_start: int | None = None
    domain_end: int | None = None
    motif_positions: tuple[int | None, int | None, int | None] | None = None
    tm_segments: tuple[tuple[int, int], ...] | None = None
    placement_branches: tuple[PlacementBranch, ...] | None = None


def detection(e):
    if not e.has_domain:
        return "not_a_rhodopsin"
    if e.heliorhodopsin_primary:
        return "rhodopsin_like_not_type_I" if e.heliorhodopsin_lysine is False else "heliorhodopsin"
    if e.positive_typeI_margin and e.membership_score >= DETECTION_THRESHOLD:
        return "type_I_rhodopsin"
    return "rhodopsin_like_not_type_I"


def assigned(group, lwr):
    return bool(group) and group != OUTGROUP and lwr >= CLADE_LWR


def classification(e, detected):
    """(classification, clade_id, subclade_id, placement_flag)."""
    if detected != "type_I_rhodopsin":
        return "not_classified", None, None, None
    tips = [r for r in e.identical_records if r.is_reference_tip]
    if tips:   # a reference tip is in its clade by definition, as for records
        t = tips[0]
        return ("assigned" if t.clade_id else "unassigned"), t.clade_id or None, t.subclade_id or None, None
    p = e.placement
    if p is None:
        return "unassigned", None, None, "not_placed"
    if p.clade_id == OUTGROUP and p.clade_lwr >= OUTGROUP_LWR:
        return "unassigned", None, None, "heliorhodopsin_outgroup"
    if p.lwr_weighted_pendant > PENDANT_MAX:
        return "unassigned", None, None, "long_pendant"
    clade = p.clade_id if assigned(p.clade_id, p.clade_lwr) else None
    sub = p.subclade_id if assigned(p.subclade_id, p.subclade_lwr) else None
    if clade is None and sub is not None and BACKBONE_RE.fullmatch(sub):   # backbone groups are top-level groups
        clade, sub = sub, None
    return ("assigned" if clade else "unassigned"), clade, sub, None


def member(e):
    """Whether the query counts as a Type-I member, as the release's E2 rule requires of a recipient: a query identical
    to release records takes their curated status (curated members included, candidates excluded whatever their
    score); any other query must meet the member criteria of the frozen scorer."""
    if e.identical_records:
        return any(r.membership_status.startswith("typeI_member") for r in e.identical_records)
    return e.meets_member_criteria


def function_hint(e, classified, clade):
    """(function_hint, hint_reference, hint_identity, hint_note): the release's E2 rule without its identity cut-off
    (a Type-I member recipient, same clade, helix-C motif equal to the E1 reference's; pipeline/v150/wp5_evidence.py,
    v1.6.2 rule E2M1, pipeline/v160/mrdb_v160_lib.py)."""
    if clade is None:
        return None, None, None, classified
    if not member(e):
        return None, None, None, "not_a_member"
    same = [n for n in e.e1_neighbours if n.clade_id == clade]
    if not same:
        return None, None, None, "no_E1_in_clade"
    n = max(same, key=lambda n: (n.bits, n.identity, n.mrdb_acc))
    if not e.helixC_motif or "-" in e.helixC_motif or n.helixC_motif != e.helixC_motif:
        return None, n.mrdb_acc, n.identity, "motif_differs"
    return n.func_class, n.mrdb_acc, n.identity, None


def decide(e):
    d = detection(e)
    c, clade, sub, flag = classification(e, d)
    hint, ref, ident, note = function_hint(e, c, clade)
    return Verdict(query=e.query, detection=d, membership_score=e.membership_score,
                   meets_member_score=(d == "type_I_rhodopsin" and e.membership_score >= MEMBER_SCORE),
                   novel_family_hit=e.novel_family_hit,
                   classification=c, clade_id=clade, subclade_id=sub, placement_flag=flag,
                   identical_records=tuple(e.identical_records), helixC_motif=e.helixC_motif,
                   motif_class=e.motif_class, function_hint=hint, hint_reference=ref, hint_identity=ident,
                   hint_note=note)
