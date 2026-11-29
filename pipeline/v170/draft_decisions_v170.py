#!/usr/bin/env python3
"""Draft the v1.7.0 curation decisions (curation/v170/curation_v170_draft.tsv), all UNSIGNED.

Rules
  DOC1   documentation corrections of existing rows (old value must match the v1.6.2 database)
  CLD4N  MR_CLD4 clade naming on MR_RT_004: one decision each for clade.name, clade.naming_basis and
         clade.name_basis_type (all three are empty in refpkg/MR_RT_004 and set only by signed decisions)

The proposed names (PROPOSALS) are curatorial; the evidence in naming_basis and rationale is computed here from
refpkg/MR_RT_004 and the v1.6.2 database:
  records   release records in the MR_CLD4 group: reference tips plus primary placements with clade_call_qc
            'assigned' (subclade groups: tips plus placements whose subclade_call is 'assigned')
  overlap   with each MR_CLD3 group, in both directions (share of the MR_CLD4 group, share of the MR_CLD3 group)
  E1        experimentally characterised members (function_evidence E1), with their protein labels
  support   UFBoot/SH-aLRT and the minimum Jaccard across the other two ML searches and midpoint rooting
name_basis_type keeps the existing vocabulary: characterised_member, provisional_motif_taxonomy; an inherited name
carries the type of the MR_CLD3 group it inherits.
Usage: draft_decisions_v170.py <v1.6.2 db> <refpkg/MR_RT_004> <out.tsv> [--check]   (--check: compare, do not write)
"""
import sqlite3
import sys

import pandas as pd

# clade -> (name, basis kind, curator note). kind: 'inherit:<MR_CLD3 id>' | 'characterised' | 'provisional' | 'unnamed'
PROPOSALS = {
    "MR_CLD4_001": ("Schizorhodopsins", "inherit:MR_CLD3_001",
                    "all 93 GTDB sequences of the clade score higher against the schizorhodopsin family HMM than PF01036"),
    "MR_CLD4_002": ("Eukaryotic enzyme rhodopsins (Rh-GC and relatives)", "inherit:MR_CLD3_004", ""),
    "MR_CLD4_003": ("Eukaryotic DTE BR-like group A", "inherit:MR_CLD3_008", ""),
    "MR_CLD4_004": ("", "unnamed",
                    "left unnamed in v1.7.0: median membership score of its GTDB sequences 0.837 (< 0.86), 3 of 11 "
                    "GTDB proteins from high-quality genomes, no isolate; holds one MR_RT_003 backbone tip "
                    "(A0AC59EXE7, Phaeocystis globosa virus rhodopsin, E4)"),
    "MR_CLD4_005": ("Stratiformator-type rhodopsins (Planctomycetota/Verrucomicrobiota)", "characterised",
                    "named after its E1 member, not 'proteorhodopsins', to avoid confusion with MR_CLD4_009; GTDB members "
                    "mostly DTE, the E1 member DTK"),
    "MR_CLD4_006": ("ESR-like rhodopsins (Exiguobacterium sibiricum rhodopsin)", "characterised",
                    "helix-C motifs mixed (DTK, DTE, YTM); only ESR characterised"),
    "MR_CLD4_007": ("Verrucomicrobiota DTK rhodopsins (GTDB lineage; provisional)", "provisional", ""),
    "MR_CLD4_008": ("Bacteroidota DTK SRI-like rhodopsins", "inherit:MR_CLD3_005", ""),
    "MR_CLD4_009": ("Proteorhodopsins", "inherit:MR_CLD3_006", ""),
    "MR_CLD4_010": ("Na+ (NDQ) and Cl- (NTQ) pumps and cryorhodopsins", "characterised",
                    "part of MR_CLD3_007; also holds the actinorhodopsin KrActR (A6W8Z2, E4) in subclade .01"),
    "MR_CLD4_011": ("Actinomycetota DTE pumps (provisional)", "provisional",
                    "part of MR_CLD3_007; no characterised member"),
    "MR_CLD4_012": ("Xanthorhodopsins and relatives (XR, GR, TR, OR1)", "characterised", "part of MR_CLD3_007"),
    "MR_CLD4_013": ("Eukaryotic ETK rhodopsins (enzyme-rhodopsin-like)", "inherit:MR_CLD3_002", ""),
    "MR_CLD4_014": ("Chlorophyte channelrhodopsins", "inherit:MR_CLD3_003", ""),
    "MR_CLD4_015": ("Eukaryotic DTN rhodopsins", "inherit:MR_CLD3_015", ""),
    "MR_CLD4_016": ("Sar DTD BR-like group B1 (provisional)", "provisional", "part of MR_CLD3_014; no characterised member"),
    "MR_CLD4_017": ("Sar DTD BR-like group B2 (provisional)", "provisional", "part of MR_CLD3_014; no characterised member"),
    "MR_CLD4_018": ("Fungal NOP-1/LR-type rhodopsins", "characterised", "part of MR_CLD3_017"),
    "MR_CLD4_019": ("CarO-type fungal rhodopsins and green-algal DTD pumps", "characterised",
                    "part of MR_CLD3_017; absorbs MR_CLD3_016 (Chlorophyte DTD pumps) as subclade MR_CLD4_019.01; "
                    "CarO (Q70LL3) is E4 since its v1.6.0 re-tiering"),
    "MR_CLD4_019.01": ("Chlorophyte DTD pumps", "inherit:MR_CLD3_016", "MR_CLD3_016 becomes a subclade of MR_CLD4_019"),
    "MR_CLD4_020": ("Halorhodopsins", "inherit:MR_CLD3_012", ""),
    "MR_CLD4_021": ("Haloarchaeal bacteriorhodopsins, archaerhodopsins and BR-like pumps", "characterised",
                    "merges MR_CLD3_011 with the backbone group MR_CLD3_B01 (now subclade MR_CLD4_021.02); least stable "
                    "MR_CLD4 clade (see minimum Jaccard)"),
    "MR_CLD4_022": ("Archaeal sensory rhodopsins (SRI/SRII/SRIII)", "inherit:MR_CLD3_013", ""),
    "MR_CLD4_023": ("Chloroflexota/Actinomycetota DTD pumps", "inherit:MR_CLD3_010", ""),
    "MR_CLD4_024": ("Cyanobacterial Cl- importers and cyanorhodopsin-II", "characterised", "part of MR_CLD3_009"),
    "MR_CLD4_025": ("Xenorhodopsins and Anabaena sensory rhodopsin", "characterised", "part of MR_CLD3_009"),
    "MR_CLD4_026": ("Thermoleophilia/Saccharimonadia DTG rhodopsins (GTDB lineage; provisional)", "provisional", ""),
    "MR_CLD4_027": ("DTG proton pumps (PvR/PspR/PaR-type)", "characterised", "part of MR_CLD3_009"),
    "MR_CLD4_B04": ("Amoebozoan (Evosea) DTE rhodopsins (backbone group)", "inherit:MR_CLD3_B02",
                    "same 4 tips as MR_CLD3_B02"),
}
DOC1_MRCLD3_007 = ("E1 Na+ pumps (KR2-type NDQ), Cl- pumps (NTQ), xanthorhodopsin, actinorhodopsin; mixed function at "
                   "level 1 - use subclades",
                   "E1 Na+ pumps (KR2-type NDQ), Cl- pumps (NTQ), xanthorhodopsin; also the actinorhodopsin KrActR "
                   "(A6W8Z2, E4: lambda-max-only source, not E1-eligible); mixed function at level 1 - use subclades")


def main():
    db, R, out = sys.argv[1:4]
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rc = pd.read_sql("SELECT source_acc, clade_id AS c3, subclade_id AS s3 FROM record_clade", con)
    c3 = pd.read_sql("SELECT clade_id, name, name_basis_type FROM clade WHERE scheme = 'MR_CLD3'", con).set_index("clade_id")
    e1 = pd.read_sql("""SELECT f.source_acc, COALESCE(c.protein_label, '') AS label FROM function_evidence f
                        LEFT JOIN characterized_protein c USING(source_acc) WHERE f.evidence_level = 'E1'""", con)
    e1 = dict(zip(e1.source_acc, e1.label))
    C = pd.read_csv(f"{R}/clades/MR_CLD4_clades_db.tsv", sep="\t", dtype=str, keep_default_na=False).set_index("clade_id")
    T = pd.read_csv(f"{R}/clades/MR_CLD4_tips.tsv", sep="\t", dtype=str, keep_default_na=False)
    P = pd.read_csv(f"{R}/placement/placements_release_records.tsv", sep="\t", dtype=str, keep_default_na=False)
    P = P[P.model_tag == "Q_pfam_F_R9"]
    chk = pd.read_csv(f"{R}/clades/MR_CLD4_env_lineage_checks.tsv", sep="\t").set_index("clade")
    for k in PROPOSALS:
        if k not in C.index:
            sys.exit(f"{k} not an MR_CLD4 group")
    # release records per MR_CLD4 group
    rec = pd.concat([T[["source_acc", "clade_id", "subclade_id"]],
                     P[P.clade_call_qc == "assigned"].assign(
                         subclade_id=lambda d: d.subclade_id.where(d.subclade_call == "assigned", ""))[
                         ["source_acc", "clade_id", "subclade_id"]]])
    rec = rec.merge(rc, on="source_acc")
    # MR_CLD3 group of a record: its backbone group when it has one (B01/B02 are stored as clade_id)
    n3 = pd.concat([rc.c3, rc.s3[rc.s3.str.startswith("MR_CLD3_", na=False)]]).value_counts()

    def members(g):
        return rec[(rec.clade_id == g) | (rec.subclade_id == g)]

    def overlap(g):
        m = members(g)
        grp = pd.concat([m.c3, m.s3[m.s3.isin(["MR_CLD3_016"])]]) if g == "MR_CLD4_019.01" else m.c3
        vc = grp[grp.notna() & (grp != "")].value_counts()
        return [(k, int(v), len(m), round(v / len(m), 3), round(v / n3.get(k, v), 3)) for k, v in vc.items()]

    rows = [dict(table_name="reference_tree", object_id="MR_RT_003", field="note", rule="DOC1",
                 old_value=con.execute("SELECT note FROM reference_tree WHERE tree_id='MR_RT_003'").fetchone()[0],
                 rationale="ClipKIT kpic-smart-gap reproduces the shipped 453-of-773 column mask in MR_RT_003.trim.faa.log "
                           "exactly (ClipKIT 2.14.0); kpic-gappy keeps 308 columns; pipeline/v150/build_tree.sh runs "
                           "kpic-smart-gap.")]
    rows[0]["new_value"] = rows[0]["old_value"].replace("ClipKIT kpic-gappy", "ClipKIT kpic-smart-gap")
    assert rows[0]["new_value"] != rows[0]["old_value"]
    cur = con.execute("SELECT naming_basis FROM clade WHERE clade_id='MR_CLD3_007'").fetchone()[0]
    assert cur == DOC1_MRCLD3_007[0], cur
    rows.append(dict(table_name="clade", object_id="MR_CLD3_007", field="naming_basis", rule="DOC1",
                     old_value=DOC1_MRCLD3_007[0], new_value=DOC1_MRCLD3_007[1],
                     rationale="The naming basis lists an actinorhodopsin among the E1 members; the only actinorhodopsin "
                               "record, KrActR (A6W8Z2), is E4 (characterized_protein.e1_exclusion_reason "
                               "lambda_max_only_compilation)."))

    for g, (name, kind, note) in PROPOSALS.items():
        c = C.loc[g]
        ov = overlap(g)
        ovtxt = "; ".join(f"{k}: {n}/{tot} records ({a:.0%} of this group, {b:.0%} of {k})" for k, n, tot, a, b in ov[:3])
        e1m = [f"{a} {e1[a]}".strip() for a in sorted(set(members(g).source_acc)) if a in e1]
        sup = f"UFBoot/SH-aLRT {c.ufboot}/{c.sh_alrt}"
        if c.min_cross_replicate_jaccard:
            sup += f"; min Jaccard across searches/midpoint {float(c.min_cross_replicate_jaccard):.2f}"
        parts = []
        if kind.startswith("inherit:"):
            src = kind.split(":")[1]
            parts.append(f"inherits {src} ({c3.at[src, 'name']})")
            btype = c3.at[src, "name_basis_type"] or "provisional_motif_taxonomy"
        elif kind == "characterised":
            btype = "characterised_member"
        elif kind == "provisional":
            btype = "provisional_motif_taxonomy"
        else:
            btype = ""
        if kind == "characterised" and not e1m:
            sys.exit(f"{g}: proposed as characterised_member but has no E1 member")
        if e1m:
            parts.append(f"E1 members: {', '.join(e1m[:8])}" + (f" (+{len(e1m) - 8} more)" if len(e1m) > 8 else ""))
        parts.append(f"dominant helix-C motif {c.dominant_helixC_motif}; {c.dominant_phylum}")
        if g in chk.index:
            k = chk.loc[g]
            parts.append(f"GTDB: {int(k.proteins)} proteins in {int(k.species)} species ({int(k.isolates)} isolates), "
                         f"top class {k.top_class.replace('c__', '')}, top motif {k.top_motif}, "
                         f"{k.frac_passes_all:.0%} pass all artefact checks")
        if note:
            parts.append(note)
        basis = "; ".join(parts)
        why = f"{ovtxt or 'no release record from an MR_CLD3 group'}; {sup}"
        for field, val in (("name", name), ("naming_basis", basis), ("name_basis_type", btype)):
            if val:
                rows.append(dict(table_name="clade", object_id=g, field=field, rule="CLD4N", old_value="",
                                 new_value=val, rationale=why))
    d = pd.DataFrame(rows)
    d.insert(0, "decision_id", [f"V170-{i:03d}" for i in range(1, len(d) + 1)])
    d = d[["decision_id", "table_name", "object_id", "field", "old_value", "new_value", "rule", "rationale"]]
    d["decided_by"], d["decided_at"], d["approval"] = "UNSIGNED", "", "pending curator review"
    if len(sys.argv) > 4 and sys.argv[4] == "--check":
        # compare with an existing (draft or signed) decision file on every column except the signature columns
        have = pd.read_csv(out, sep="\t", dtype=str, keep_default_na=False)
        cols = [c for c in d.columns if c not in ("decided_by", "decided_at", "approval")]
        if not have[cols].equals(d[cols].astype(str)):
            sys.exit(f"{out} differs from the decisions regenerated from the package and the v1.6.2 database")
        print(f"{out}: content equals the regenerated draft ({len(d)} decisions)")
        return
    d.to_csv(out, sep="\t", index=False)
    print(f"{len(d)} decisions: {d.rule.value_counts().to_dict()}; {d[d.field == 'name'].shape[0]} names, "
          f"{d[d.rule == 'CLD4N'].object_id.nunique()} MR_CLD4 groups")


if __name__ == "__main__":
    main()
