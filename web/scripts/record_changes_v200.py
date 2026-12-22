#!/usr/bin/env python
"""Per-source-entry website values that differ between v1.7.0 and the current v2 release, from independent SQL.

The v1.7.0 side reads the published v1.7.0 tables and v_master. The v2 side reads the v2 core tables (and the
audit file for the retired func_class_v14) through web/scripts/audit_queries.py; neither side imports the exporter.
Every difference must follow from ADR 0005: a non-representative source entry takes its record's value, the record's
E1 call is made once (MRDB001659 and MRDB001838 become E1 at record level), and the two pointers that v2 no longer
stores per entry (exact_duplicate_of, e1_representative) are derived from the record. Three more reasons come from later
releases: a signed correction (audit.curation_decision, of a record or of a source entry), the canonical tree MR_RT_005 of
v2.1.0 (the clade fields), and the function rules run again on its clades and, in v2.2.0, on the new E1 records. `explain()` checks each of them and returns the reason for each changed cell: the
clade fields against the files of refpkg/MR_RT_005, a call of the rules against the frozen E2 hits of the release
(curation/v220/e2_hits_v220.tsv) and the rules themselves, the others against the v2 tables.

    python web/scripts/record_changes_v200.py --v170 OLD.sqlite --db CORE.sqlite --audit AUDIT.sqlite \
        --out tests/data/web_record_changes_v200.json
"""
import argparse
import csv
import functools
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_queries import SOURCE_FIELDS  # noqa: E402

REPO = Path(__file__).resolve().parents[2]

V170_SQL = """
SELECT v.*, f.e2_ref, f.e2_identity, f.override_rule, m.status_reason, p.reviewed, r.pocket_string_br,
       n.novel_family_hit AS novel_family_flag, (a.representative_source_acc = v.source_acc) AS is_mrdb_representative
FROM v_master v JOIN function_evidence f USING (source_acc) JOIN membership m USING (source_acc)
JOIN protein p USING (source_acc) JOIN retinal_pocket_summary r USING (source_acc)
JOIN novel_family_flag n USING (source_acc) JOIN mrdb_accession a ON a.mrdb_acc = v.mrdb_acc
"""
V200_EXTRA_SQL = """
SELECT e.source_acc, f.e2_ref, f.e2_identity, f.override_rule, m.status_reason, e.reviewed,
       (SELECT group_concat(residue, '') FROM (SELECT residue FROM residue_feature x
         WHERE x.mrdb_acc = e.mrdb_acc AND ref_system = 'BR' ORDER BY ref_position)) AS pocket_string_br,
       n.novel_family_hit AS novel_family_flag, (r.representative_source_acc = e.source_acc) AS is_mrdb_representative,
       r.representative_source_acc
FROM source_entry e JOIN record r USING (mrdb_acc) JOIN function_call f USING (mrdb_acc)
JOIN membership m USING (mrdb_acc) JOIN novel_family_flag n USING (mrdb_acc)
"""
# Pointers that v1.7.0 stored per entry and v2.0.0 derives from the record.
DERIVED = {"exact_duplicate_of", "e1_representative"}
E1_FIELDS = {"evidence_level", "function_basis", "e2_ref", "e2_identity"}
E1_RECORDS = {"MRDB001659", "MRDB001838"}
# Signed corrections after v2.0.0: {mrdb_acc: {field: (decision_id, new_value)}} for record values and
# {source_acc: {...}} for the values of a source entry (v2.2.0: protein names). A chain of decisions ends at its last value.
SIGNED_SQL = """
SELECT CASE table_name WHEN 'source_entry' THEN source_acc ELSE mrdb_acc END, table_name = 'source_entry',
       CASE field WHEN 'helixc_motif' THEN 'helixC_motif' WHEN 'basis' THEN 'function_basis' ELSE field END,
       release || ':' || decision_id, new_value
FROM audit.curation_decision
WHERE table_name IN ('function_call', 'membership', 'record', 'source_entry') AND field <> '(row)'
  AND release NOT LIKE '1.%' AND release <> '2.0.0'
ORDER BY release, decision_id
"""
CANONICAL_TREE = "MR_RT_005"
PRIMARY_MODEL = "Q_pfam_F_I_R8"
BACKBONE_RE = re.compile(r"MR_CLD5_B\d\d")
# The E2 transfer rule (pipeline/v160/mrdb_v160_lib.py e2_search and e2_assign, unchanged since v1.5): an MMseqs2 hit of
# 90% identity or more covering 80% or more of both sequences, on an E1 record (not engineered) of the same clade, all
# such E1 records agreeing on the class; the reported donor is the best hit by bit score. The recipient is a Type-I
# member, and the helix-C motifs are equal (v1.6.2 rule E2M1).
E2_HITS = REPO / "curation" / "v220" / "e2_hits_v220.tsv"
E2_MIN_IDENTITY, E2_MIN_COVERAGE = 0.90, 0.80
PUMPS = {"proton_pump", "anion_pump", "sodium_pump"}
UNASSIGNED = {"unassigned", "unresolved", "insufficient_data", None, ""}
CLADE_FIELDS = {"clade_id", "subclade_id", "clade_source", "clade_lwr", "placement_call", "clade_name",
                "tentative_clade_id", "tentative_clade_name", "placement_qc_flag"}
CALL_FIELDS = {"evidence_level", "function_basis", "e2_ref", "e2_identity", "override_rule", "call_conflict_detail"}


def _norm(v):
    return None if v == "" else v


def _same(x, y):
    x, y = _norm(x), _norm(y)
    if isinstance(x, (int, float)) and isinstance(y, (int, float)) and not isinstance(x, bool):
        return abs(float(x) - float(y)) < 1e-9
    return x == y


def load(v170, core, audit):
    old = sqlite3.connect(f"file:{v170}?mode=ro", uri=True)
    new = sqlite3.connect(f"file:{core}?mode=ro", uri=True)
    new.execute("ATTACH DATABASE ? AS audit", (f"file:{audit}?mode=ro",))
    for c in (old, new):
        c.row_factory = sqlite3.Row
    a = {r["source_acc"]: dict(r) for r in old.execute(V170_SQL)}
    b = {r["source_acc"]: dict(r) for r in new.execute(SOURCE_FIELDS)}
    for r in new.execute(V200_EXTRA_SQL):
        b[r["source_acc"]].update(dict(r))
    signed, signed_entry = {}, {}
    for key, entry, field, decision, value in new.execute(SIGNED_SQL):
        (signed_entry if entry else signed).setdefault(key, {})[field] = (decision, value)
    trees = {t for (t,) in new.execute("SELECT DISTINCT tree_id FROM clade_assignment WHERE is_current = 1")}
    assert trees == {CANONICAL_TREE}, trees
    consensus = dict(tuple(r) for r in new.execute(
        "SELECT group_id, clade_function FROM clade_function_consensus WHERE consensus_status = 'consensus'"))
    expected = reference_package_clades(b)
    donors = e2_donors(b)
    for row in b.values():
        row["signed_corrections"] = {**signed.get(row["mrdb_acc"], {}), **signed_entry.get(row["source_acc"], {})}
        if "is_engineered" in row["signed_corrections"]:   # counts_eligible is NOT is_engineered
            decision, value = row["signed_corrections"]["is_engineered"]
            row["signed_corrections"]["counts_eligible"] = (decision, str(1 - int(value)))
        row["reference_package"] = expected[row["mrdb_acc"]]
        # the function of the subclade, or of the clade when the subclade has none
        row["clade_function"] = consensus.get(row["subclade_id"]) or consensus.get(row["clade_id"])
        row["e2_donors"] = donors.get(row["mrdb_acc"], [])
    return a, b


def e2_donors(b, path=E2_HITS):
    """{mrdb_acc: [donor]}: the E1 records an E2 call can take from by the frozen hits and the current clades, each as
    {mrdb_acc, func_class, helixC_motif, identity, bits}."""
    record = {r["mrdb_acc"]: r for r in b.values() if r["source_acc"] == r["representative_source_acc"]}
    out = {}
    for h in _tsv(path):
        q, t = record.get(h["q"]), record.get(h["t"])
        if (h["q"] == h["t"] or q is None or t is None or t["evidence_level"] != "E1" or t["is_engineered"]
                or not q["clade_id"] or q["clade_id"] != t["clade_id"] or float(h["fident"]) < E2_MIN_IDENTITY
                or min(float(h["qcov"]), float(h["tcov"])) < E2_MIN_COVERAGE):
            continue
        out.setdefault(h["q"], []).append(dict(mrdb_acc=h["t"], func_class=t["func_class"], helixC_motif=t["helixC_motif"],
                                               identity=float(h["fident"]), bits=float(h["bits"])))
    return out


def conflict(call, motif):
    """The v1.6.0 conflict rule (pipeline/v160/mrdb_v160_lib.py conflict): a sensory_like motif conflicts only with a pump
    call, a pump motif with any other call; unassigned values are not testable."""
    if call in UNASSIGNED or motif in UNASSIGNED or call == motif:
        return 0
    return int(call in PUMPS) if motif == "sensory_like" else 1


def _tsv(path):
    with open(path) as f:
        return list(csv.DictReader(f, delimiter="\t"))


def reference_package_clades(b):
    """{mrdb_acc: {clade field: value}} from the files of refpkg/MR_RT_005 and the signed clade names, without the database's
    clade tables. Tips come from MR_CLD5_tips.tsv and the outgroup of tips.tsv, all others from the primary placement."""
    pkg = REPO / "refpkg" / CANONICAL_TREE
    names = {r["clade_id"]: r["name"] for r in _tsv(REPO / "curation/v210/clade_names_v210.tsv")}
    group = {r["source_acc"]: r for r in _tsv(pkg / "clades/MR_CLD5_tips.tsv")}
    tips = {r["source_acc"] for r in _tsv(pkg / "tips.tsv")}
    placed = {r["source_acc"]: r for r in _tsv(pkg / "placement/mr_rt_005_placements_all_models.tsv") if r["model_tag"] == PRIMARY_MODEL}

    def level1(row):   # the files keep a backbone group in subclade_id
        sub, clade = row["subclade_id"] or None, row["clade_id"] or None
        if sub and BACKBONE_RE.fullmatch(sub):
            return sub, None
        return (clade, sub) if clade and clade.startswith("MR_CLD5_") else (None, None)

    out = {}
    for acc, row in b.items():
        record = row["mrdb_acc"]
        e = dict.fromkeys(CLADE_FIELDS)
        if acc in tips:
            e["clade_source"] = "reference_tip" if acc in group else None
            if acc in group:
                e["clade_id"], e["subclade_id"] = level1(group[acc])
        elif acc in placed:
            p = placed[acc]
            clade, sub = level1(p)
            backbone = bool(clade and BACKBONE_RE.fullmatch(clade))
            call = p["subclade_call"] if backbone else p["clade_call"]
            lwr = p["subclade_lwr"] if backbone else p["clade_lwr"]
            if call != "outgroup_heliorhodopsin" and call != "unassigned" and p["placement_qc"] == "long_pendant":
                call = "distant_" + call
            e.update(clade_source="placement", clade_lwr=float(lwr) if lwr else None, placement_call=call)
            if call == "assigned":
                e["clade_id"], e["subclade_id"] = clade, sub if p["subclade_call"] == "assigned" else None
            elif call == "distant_assigned":
                e["tentative_clade_id"] = clade
            if call == "outgroup_heliorhodopsin" and row["membership_status"].startswith("typeI_"):
                models = {r["clade_call"] for r in _models(pkg)[acc]}
                e["placement_qc_flag"] = "typeI_status_in_heliorhodopsin_outgroup:" + (
                    "consistent_outgroup_placement" if models == {"outgroup_heliorhodopsin"} else "model_sensitive")
        else:
            continue
        e["clade_name"], e["tentative_clade_name"] = names.get(e["clade_id"]), names.get(e["tentative_clade_id"])
        assert out.setdefault(record, e) == e, f"{record}: its source entries have different positions on {CANONICAL_TREE}"
    assert out.keys() == {row["mrdb_acc"] for row in b.values()}, f"{CANONICAL_TREE} does not cover the records"
    return out


@functools.lru_cache(maxsize=1)
def _models(pkg):
    rows = {}
    for r in _tsv(pkg / "placement/mr_rt_005_placements_all_models.tsv"):
        rows.setdefault(r["source_acc"], []).append(r)
    return rows


def changes(a, b):
    """{source_acc: {field: v2 value}} for every compared field whose value differs."""
    assert a.keys() == b.keys(), "source entry sets differ"
    fields = [c for c in next(iter(a.values())) if c in next(iter(b.values()))]
    out = {}
    for s in sorted(a):
        d = {c: _norm(b[s][c]) for c in fields if not _same(a[s][c], b[s][c])}
        if d:
            out[s] = d
    return out


def follows_the_clade(old, new, b):
    """Whether a changed call is what the function rules give on the record's current clade and the release's E1 records.
    Only an unsigned call of a Type-I member follows the rules (a record with a signed call keeps it). E2 is the transfer
    rule above: the donor is the best qualifying hit, its class and helix-C motif are the record's, and the identity and
    basis are the hit's. E3 is the clade rule: no E1 record can transfer, the E2 fields are empty, the basis names the
    clade, and the E1 consensus of its subclade or clade is the record's unchanged function (sensory_like is the motif's
    name for sensory). A record without a signed call is never E1 by the rules. Up to v2.1.0 only E4 calls rose and no
    class changed; from v2.2.0 an E2 call follows the new E1 records: it may change its donor, a call may rise to E2 from
    any level and take the donor's class, and an E2 call whose donor is gone falls back to E3. A curated rule is dropped
    only when its call rises. The conflict flag and detail are those of the v1.6.0 rule on the new call."""
    level = new["evidence_level"]
    if level not in ("E2", "E3") or not new["membership_status"].startswith("typeI_member"):
        return False
    if {"evidence_level", "func_class"} & new["signed_corrections"].keys():
        return False
    rises = old["evidence_level"] > level
    if not _same(old["override_rule"], new["override_rule"]) and not (rises and not new["override_rule"]):
        return False
    flag = conflict(new["func_class"], new["motif_class"])
    detail = f"v14={new['func_class']}; motif={new['motif_class']}; action=flag_only_{level}" if flag else None
    if new["call_conflict"] != flag or not (_same(new["call_conflict_detail"], detail) or (
            _same(old["call_conflict_detail"], new["call_conflict_detail"]) and old["call_conflict"] == flag)):
        return False
    donors = new["e2_donors"]
    classes = {d["func_class"] for d in donors}
    if level == "E3":
        return (not donors and old["evidence_level"] in ("E2", "E3", "E4") and old["func_class"] == new["func_class"]
                and bool(new["clade_id"]) and new["e2_ref"] is None and new["e2_identity"] is None
                and new["function_basis"] == f"motif+phylogeny:{new['clade_id']}"
                and new["clade_function"] == {"sensory_like": "sensory"}.get(new["func_class"], new["func_class"]))
    if len(classes) != 1 or new["e2_ref"] not in b or new["e2_identity"] is None:
        return False
    best = max(d["bits"] for d in donors)
    ref = b[new["e2_ref"]]["mrdb_acc"]
    hit = next((d for d in donors if d["mrdb_acc"] == ref and d["bits"] == best), None)
    return (hit is not None and hit["func_class"] == new["func_class"] and hit["helixC_motif"] == new["helixC_motif"]
            and _same(hit["identity"], new["e2_identity"])
            and new["function_basis"] == f"experimental_ortholog:{new['e2_ref']}@{new['e2_identity']:.2f}:same_clade")


def explain(a, b, ch):
    """One reason per changed cell, or AssertionError if a change is not explained."""
    reasons = {}
    for s, fields in ch.items():
        rep = b[s]["representative_source_acc"]
        for f, v in fields.items():
            correction = b[s]["signed_corrections"].get(f)
            if f in CLADE_FIELDS and _same(b[s]["reference_package"][f], v):
                why = f"reference tree {CANONICAL_TREE}"
            elif f in DERIVED:
                why = "pointer derived from the record (v1.7.0 stored it per entry)"
            elif correction and _same(type(v)(correction[1]) if isinstance(v, (int, float)) else correction[1], v):
                why = f"signed correction {correction[0]}"
            elif f in CALL_FIELDS | {"func_class", "call_conflict"} and follows_the_clade(a[rep], b[s], b):
                why = "function rules on the MR_CLD5 clades"
            elif f in E1_FIELDS and b[s]["mrdb_acc"] in E1_RECORDS and b[s]["evidence_level"] == "E1":
                why = "record-level E1 call (ADR 0005)"
            elif f in E1_FIELDS and b[s]["evidence_level"] == "E1" and a[s]["evidence_level"] == "E2":
                why = "record-level E1 call: the record is E1 (ADR 0005)"
            elif s != rep and _same(a[rep][f], v):
                why = "record value: the representative source entry's v1.7.0 value"
            elif f in E1_FIELDS and s != rep and b[s]["evidence_level"] == "E1":
                why = "record-level E1 call: value of the assayed source entry (ADR 0005)"
            else:
                raise AssertionError(f"unexplained change {s}.{f}: {a[s][f]!r} -> {v!r}")
            reasons[s, f] = why
    return reasons


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--v170", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--audit", required=True)
    ap.add_argument("--out")
    args = ap.parse_args()
    a, b = load(args.v170, args.db, args.audit)
    ch = changes(a, b)
    explain(a, b, ch)
    text = json.dumps(ch, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
