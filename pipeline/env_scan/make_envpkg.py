#!/usr/bin/env python3
"""Freeze the GTDB R232 environmental scan into envpkg/gtdb_r232/: the inputs of the v1.7.0 build and of the
MicroRhodoDB-Env companion database. Every file is checksummed in SHA256SUMS.

Files
  species_rhodopsin_profile.tsv.gz  one row per GTDB R232 species representative (199,923): GTDB taxonomy, genome
                                    type, CheckM2, high-quality flag, habitat keyword, counts of Type-I /
                                    heliorhodopsin / other rhodopsin-family proteins
  proteins.tsv.gz                   one row per GTDB protein passing the prefilter (Pfam GA or family HMM): genome,
                                    contig coordinates, sequence SHA-256, prefilter class, call, matching release record
  sequences.tsv.gz                  one row per unique sequence: SHA-256, sequence, frozen scorer output (v1.6.2),
                                    MR_RT_003 placement (3 models), MR_HT_001 placement for heliorhodopsins
  genome_occurrence.tsv.gz          proteins whose sequence equals a release record (exact SHA-256 match)
  scan_parameters.tsv               search, thresholds, software, input checksums
Usage: make_envpkg.py <repo> <env_scan dir> <out dir>
"""
import hashlib
import json
import os
import sys

import pandas as pd


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def read_fasta(p):
    d, k = {}, None
    for line in open(p):
        if line.startswith(">"):
            k = line[1:].split()[0]; d[k] = []
        elif k:
            d[k].append(line.strip())
    return {a: "".join(b) for a, b in d.items()}


def main():
    repo, env, out = sys.argv[1:4]
    os.makedirs(out, exist_ok=True)
    w = lambda df, name: df.to_csv(f"{out}/{name}", sep="\t", index=False,  # noqa: E731
                                   compression={"method": "gzip", "mtime": 0} if name.endswith(".gz") else None)

    # species profile
    g = pd.read_csv(f"{env}/gtdb_annot/genomes.tsv", sep="\t", dtype=str)
    hab = pd.read_csv(f"{env}/gtdb_meta/habitat-table.tsv", sep="\t", dtype=str, usecols=["genome", "gtdb_taxonomy"])
    g = g.merge(hab, on="genome")
    tax = g.gtdb_taxonomy.str.split(";", expand=True)
    for i, r in enumerate(["domain", "phylum", "class", "order", "family", "genus", "species"]):
        g[f"gtdb_{r}"] = tax[i].str[3:]
    prof = g[["genome", "gtdb_taxonomy"] + [f"gtdb_{r}" for r in ["domain", "phylum", "class", "order", "family",
                                                                    "genus", "species"]]
             + ["genome_type", "checkm2_completeness", "checkm2_contamination", "hq", "habitat_keyword",
                "typeI", "helio", "other"]].rename(columns={"genome": "gtdb_genome", "hq": "is_high_quality",
                                                            "typeI": "n_typeI", "helio": "n_helio", "other": "n_other"})
    prof["is_high_quality"] = prof.is_high_quality.str.lower().eq("true").astype(int)
    w(prof.sort_values("gtdb_genome"), "species_rhodopsin_profile.tsv.gz")

    # proteins
    pp = pd.read_csv(f"{env}/gtdb_annot/proteins_placed.tsv", sep="\t", dtype=str)
    hits = pd.read_csv(f"{env}/gtdb_only/hits.tsv", sep="\t", dtype=str,
                       usecols=["protein", "seq_sha256", "prefilter_class", "length"])
    genes = pd.read_csv(f"{env}/gtdb_meta/hit_genes.tsv", sep="\t", dtype=str)
    p = pp[["protein", "genome", "seq_id", "call", "in_release_as"]].merge(hits, on="protein") \
          .merge(genes.drop(columns=["genome"]), on="protein", how="left")
    if p.contig.isna().any():
        sys.exit(f"{int(p.contig.isna().sum())} proteins without gene coordinates")
    p = p.rename(columns={"genome": "gtdb_genome", "protein": "gtdb_protein", "in_release_as": "release_mrdb_acc",
                          "seq_id": "env_seq_id"})
    cols = ["gtdb_protein", "gtdb_genome", "contig", "gene_num", "start", "end", "strand", "partial",
            "contig_n_genes", "edge_dist", "length", "seq_sha256", "env_seq_id", "prefilter_class", "call",
            "release_mrdb_acc"]
    w(p[cols].sort_values("gtdb_protein"), "proteins.tsv.gz")
    w(p[p.release_mrdb_acc.notna()][cols].sort_values("gtdb_protein"), "genome_occurrence.tsv.gz")

    # sequences: scorer + placements
    u = pd.read_csv(f"{env}/gtdb_only/unique_seqs.tsv", sep="\t", dtype=str)
    u = u[u.seq_sha256.isin(p.seq_sha256)]
    raw = read_fasta(f"{env}/gtdb_only/scorer_input.faa")
    hits_faa = {}
    for f in sorted(os.listdir(f"{env}/raw/gtdb")):
        if f.endswith(".hits.faa"):
            hits_faa.update(read_fasta(f"{env}/raw/gtdb/{f}"))
    u["sequence"] = [raw.get(s) or hits_faa[r].replace("*", "") for s, r in zip(u.seq_id, u.representative_protein)]
    sc = pd.read_csv(f"{env}/gtdb_only/scored.tsv", sep="\t", dtype=str).rename(columns={"query": "seq_id"})
    sc = sc[["seq_id", "membership_score", "membership_category", "provisional_status", "typeI_detected_070",
             "novel_family_hit", "novel_family_evalue", "pf01036_bits", "has_retinal_lysine", "hmm_cov",
             "helixC_motif", "motif_class", "nn_mrdb_acc", "nn_identity", "nn_clade_id", "nn_func_class"]]
    pl = pd.read_csv(f"{env}/place/env_sens_placements_all_models.tsv", sep="\t", dtype=str)
    pw = pl.pivot(index="source_acc", columns="model_tag", values=["clade_id", "clade_lwr", "clade_call_qc"])
    pw.columns = [f"rt003_{a}_{b}" for a, b in pw.columns]
    hp = pd.read_csv(f"{env}/trees/helio_place/MR_HT_001_placements_all_models.tsv", sep="\t", dtype=str)
    hp = hp[["source_acc", "clade_id", "clade_lwr", "clade_call_qc"]].add_prefix("ht001_").rename(
        columns={"ht001_source_acc": "seq_id"})
    ht = pd.read_csv(f"{env}/trees/helio/MR_HT_001_tip_clades.tsv", sep="\t", dtype=str)
    seqs = u.merge(sc, on="seq_id", how="left").merge(pw, left_on="seq_id", right_index=True, how="left") \
            .merge(hp, on="seq_id", how="left")
    tipc = dict(zip(ht.tip, ht.clade))
    is_tip = seqs.seq_id.isin(tipc)
    seqs.loc[is_tip, "ht001_clade_id"] = seqs.loc[is_tip, "seq_id"].map(tipc)
    seqs.loc[is_tip, "ht001_clade_call_qc"] = "reference_tip"
    seqs = seqs.rename(columns={"seq_id": "env_seq_id", "in_release_as": "release_mrdb_acc"})
    w(seqs.drop(columns=["representative_protein"]).sort_values("env_seq_id"), "sequences.tsv.gz")

    # parameters
    verify = json.load(open(f"{env}/gtdb_meta/VERIFY.json")) if os.path.exists(f"{env}/gtdb_meta/VERIFY.json") else None
    params = [
        ("source", "GTDB R232 species representatives, gtdb_proteins_aa_reps_r232.tar.gz (MD5 86de3eaaba22288ed6b6712b1c3fcac3); "
                   "199,923 genomes, 618,638,921 proteins"),
        ("profiles", "PF01036.25, PF18761.8 and the five v1.6.2 family HMMs (rhodo7.hmm SHA-256 "
                     "a65116a4af56cdb992d9dd94776b6588a24630a756aa2712f4985e23fd4d02e1)"),
        ("prefilter", "HMMER 3.4 hmmsearch -E 1e-3 --domE 1e-3 -Z 618638921"),
        ("prefilter_class", "pfam_typeI: PF01036 full-sequence score >= GA 24.6 and > PF18761; pfam_helio: PF18761 >= GA 26.7 "
                            "and >= PF01036; family_only: family HMM E <= 1e-10 (bestrhodopsin: domain overlaps HMM 133-750 "
                            "by >= 50 positions)"),
        ("scorer", "tools/mrdb_search.py, release v1.6.2 (frozen v1.2 scorer; DIAMOND 2.1.10, HMMER 3.4)"),
        ("call", "typeI: new sequence with typeI_detected_070 = yes, or release record that is a Type-I member or candidate; "
                 "helio: provisional_status heliorhodopsin_like or release heliorhodopsin; other: remaining prefilter hits"),
        ("high_quality_genome", "CheckM2 completeness >= 90 and contamination <= 5 (GTDB R232 metadata)"),
        ("habitat_keyword", "keyword rules on GTDB isolation_source (habitat-summary.json); about 80% unknown"),
        ("placement_mr_rt_003", "EPA-ng 0.3.8 --filter-max 7 on MR_RT_003 run1; models Q.pfam+F+R9 (primary), LG+G4, LG+R4; "
                                "clade_call_qc rule of pipeline/v150/placement_assign.py"),
        ("placement_mr_ht_001", "EPA-ng 0.3.8 on MR_HT_001 (Q.pfam+F+R8), heliorhodopsins only"),
        ("identity_rule", "sequences compared by SHA-256 of the upper-cased sequence without '*'"),
    ]
    pd.DataFrame(params, columns=["key", "value"]).to_csv(f"{out}/scan_parameters.tsv", sep="\t", index=False)

    files = sorted(f for f in os.listdir(out) if f != "SHA256SUMS")
    with open(f"{out}/SHA256SUMS", "w") as f:
        for name in files:
            f.write(f"{sha256(f'{out}/{name}')}  {name}\n")
    print(f"species {len(prof)}, proteins {len(p)}, occurrences {int(p.release_mrdb_acc.notna().sum())}, "
          f"sequences {len(seqs)} -> {out}")


if __name__ == "__main__":
    main()
