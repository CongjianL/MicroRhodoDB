#!/usr/bin/env python3
"""Join the GTDB scan to scorer calls, release records and genome metadata; summarise per species and phylum.

A protein is called
  typeI   new sequence with typeI_detected_070 = yes (the scorer's recommended discovery threshold), or a sequence
          already in the release whose membership_status is a Type-I member or candidate
  helio   new sequence with provisional_status heliorhodopsin_like, or a release heliorhodopsin
  other   everything else that reached the scorer (boundary, below threshold, ...)
Prevalence uses genomes with CheckM2 completeness >= 90 and contamination <= 5 (high-quality genomes), so that
absence is less likely to be an assembly gap; all genomes are reported as well.

Usage: annotate_gtdb.py <collect_dir> <scored.tsv> <release sqlite> <habitat-table.tsv> <out_dir>
Writes: proteins.tsv, genomes.tsv, phylum_prevalence.tsv, habitat_prevalence.tsv, clade_composition.tsv
"""
import os
import sqlite3
import sys

import pandas as pd

HQ_COMPLETENESS, HQ_CONTAMINATION = 90.0, 5.0


def main():
    cdir, scored, db, habitat, out = sys.argv[1:6]
    os.makedirs(out, exist_ok=True)
    hits = pd.read_csv(f"{cdir}/hits.tsv", sep="\t", usecols=["protein", "genome", "seq_sha256", "in_release_as",
                                                              "prefilter_class"], dtype=str)
    hits = hits[hits.prefilter_class != "weak"]
    uniq = pd.read_csv(f"{cdir}/unique_seqs.tsv", sep="\t", usecols=["seq_sha256", "seq_id"], dtype=str)
    sc = pd.read_csv(scored, sep="\t", dtype=str).rename(columns={"query": "seq_id"})
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rel = pd.read_sql("select mrdb_acc as in_release_as, membership_status as release_status, clade_id as "
                      "release_clade_id, clade_name as release_clade_name, helixC_motif as release_helixC_motif, "
                      "func_class as release_func_class from v_master", con)
    # identical sequences share one MRDB accession (several UniProt records, same status and clade since v1.6.1):
    # keep one row per accession so a GTDB protein is not counted once per UniProt record
    if (rel.groupby("in_release_as")[["release_status", "release_clade_id"]].nunique() > 1).any().any():
        sys.exit("records sharing an MRDB accession differ in status or clade")
    rel = rel.drop_duplicates("in_release_as")

    p = hits.merge(uniq, on="seq_sha256", how="left").merge(sc, on="seq_id", how="left").merge(
        rel, on="in_release_as", how="left")
    new = p.in_release_as.isna()
    if (new & p.provisional_status.isna()).any():
        sys.exit(f"{int((new & p.provisional_status.isna()).sum())} new proteins have no scorer row")
    rs = p.release_status.fillna("")
    p["call"] = "other"
    p.loc[new & (p.typeI_detected_070 == "yes"), "call"] = "typeI"
    p.loc[new & (p.provisional_status == "heliorhodopsin_like"), "call"] = "helio"
    p.loc[~new & rs.str.startswith(("typeI_member", "typeI_candidate")), "call"] = "typeI"
    p.loc[~new & (rs == "heliorhodopsin"), "call"] = "helio"
    # One clade/motif column for both cases: the release record's own values, else the nearest neighbour's.
    p["clade_id"] = p.release_clade_id.where(~new, p.nn_clade_id)
    p["clade_name"] = p.release_clade_name.where(~new, p.nn_clade_name)
    p["helixC"] = p.release_helixC_motif.where(~new, p.helixC_motif)
    p["clade_basis"] = new.map({True: "nearest_neighbour", False: "release_record"})

    hab = pd.read_csv(habitat, sep="\t", dtype=str)
    for c in ("checkm2_completeness", "checkm2_contamination"):
        hab[c] = pd.to_numeric(hab[c], errors="coerce")
    hab["hq"] = (hab.checkm2_completeness >= HQ_COMPLETENESS) & (hab.checkm2_contamination <= HQ_CONTAMINATION)
    tax = hab.gtdb_taxonomy.str.split(";", expand=True)
    for i, r in enumerate("dpcofgs"):
        hab[f"gtdb_{r}"] = tax[i].str[3:]
    p = p.merge(hab[["genome", "gtdb_d", "gtdb_p", "gtdb_c", "habitat_keyword", "genome_type", "hq"]],
                on="genome", how="left")
    if p.gtdb_d.isna().any():
        sys.exit(f"{int(p.gtdb_d.isna().sum())} hit genomes missing from the habitat table")
    keep = ["protein", "genome", "gtdb_d", "gtdb_p", "gtdb_c", "habitat_keyword", "genome_type", "hq", "call",
            "seq_id", "in_release_as", "release_status", "provisional_status", "membership_score",
            "typeI_detected_070", "novel_family_hit", "has_retinal_lysine", "helixC", "motif_class", "clade_id",
            "clade_name", "clade_basis", "nn_identity", "nn_func_class", "nn_evidence_level"]
    p[keep].to_csv(f"{out}/proteins.tsv", sep="\t", index=False)

    per = p.pivot_table(index="genome", columns="call", values="protein", aggfunc="count", fill_value=0)
    for c in ("typeI", "helio", "other"):
        if c not in per:
            per[c] = 0
    g = hab.merge(per[["typeI", "helio", "other"]].reset_index(), on="genome", how="left").fillna(
        {"typeI": 0, "helio": 0, "other": 0})
    g[["typeI", "helio", "other"]] = g[["typeI", "helio", "other"]].astype(int)
    g.drop(columns=["gtdb_taxonomy", "matched_text", "isolation_source"]).to_csv(f"{out}/genomes.tsv", sep="\t",
                                                                                 index=False)

    def prevalence(by):
        rows = []
        for key, s in g.groupby(by):
            hq = s[s.hq]
            rows.append({**dict(zip(by, key if isinstance(key, tuple) else (key,))),
                         "species": len(s), "with_typeI": int((s.typeI > 0).sum()),
                         "with_helio": int((s.helio > 0).sum()), "hq_species": len(hq),
                         "hq_with_typeI": int((hq.typeI > 0).sum()), "hq_with_helio": int((hq.helio > 0).sum()),
                         "hq_frac_typeI": round((hq.typeI > 0).mean(), 4) if len(hq) else None,
                         "hq_frac_helio": round((hq.helio > 0).mean(), 4) if len(hq) else None,
                         "typeI_proteins": int(s.typeI.sum()), "helio_proteins": int(s.helio.sum())})
        return pd.DataFrame(rows).sort_values("species", ascending=False)

    prevalence(["gtdb_d", "gtdb_p"]).to_csv(f"{out}/phylum_prevalence.tsv", sep="\t", index=False)
    prevalence(["habitat_keyword"]).to_csv(f"{out}/habitat_prevalence.tsv", sep="\t", index=False)
    t1 = p[p.call == "typeI"]
    cc = t1.groupby(["clade_id", "clade_name", "clade_basis"], dropna=False).size().unstack(fill_value=0)
    cc["total"] = cc.sum(axis=1)
    cc.sort_values("total", ascending=False).to_csv(f"{out}/clade_composition.tsv", sep="\t")

    print("proteins by call:", p.call.value_counts().to_dict())
    print(f"species: {len(g)}, with Type-I {int((g.typeI > 0).sum())}, with helio {int((g.helio > 0).sum())}; "
          f"HQ species {int(g.hq.sum())}, HQ with Type-I {int(((g.typeI > 0) & g.hq).sum())}")


if __name__ == "__main__":
    main()
