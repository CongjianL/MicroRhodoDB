#!/usr/bin/env python3
"""Freeze the MGnify catalogue scan into envpkg/mgnify/, the second source of MicroRhodoDB-Env (v0.2.0).
Same layout as envpkg/gtdb_r232/ (pipeline/env_scan/make_envpkg.py) plus a source_collection column; every file is
checksummed in SHA256SUMS.

Files
  species_rhodopsin_profile.tsv.gz  one row per scanned MGnify species representative: catalogue, GTDB-Tk lineage
                                    from the catalogue metadata, genome type, completeness, contamination,
                                    high-quality flag, habitat (catalogue biome), counts of Type-I / heliorhodopsin /
                                    other rhodopsin-family proteins
  proteins.tsv.gz                   one row per MGnify protein passing the prefilter (Pfam GA or family HMM): genome,
                                    contig coordinates (from the representative's GFF), sequence SHA-256, prefilter
                                    class, call, matching release record
  sequences.tsv.gz                  one row per unique sequence. Sequences also in envpkg/gtdb_r232 carry that
                                    package's row unchanged (scorer output and placements do not depend on the
                                    collection); the others carry the MGnify scorer run and their own placements on
                                    MR_RT_003 (3 models) and MR_HT_001
  scan_parameters.tsv               search, genome selection, thresholds, software, per catalogue
Usage: make_envpkg_mgnify.py <repo> <mgnify_only dir> <envpkg/gtdb_r232> <release sqlite> <out dir>
"""
import hashlib
import os
import sqlite3
import sys

import pandas as pd

HQ_COMPLETENESS, HQ_CONTAMINATION = 90.0, 5.0
RANKS = ["domain", "phylum", "class", "order", "family", "genus", "species"]
HUMAN, SOIL = {"human-gut"}, {"soil"}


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


def collection(unit):                       # human-gut_v3.0 -> MGnify human-gut v3.0
    cat, ver = unit.rsplit("_", 1)
    return f"MGnify {cat} {ver}"


def habitat(unit):
    cat = unit.rsplit("_", 1)[0]
    return "human_gut" if cat in HUMAN else "soil" if cat in SOIL else "animal_gut"


def main():
    repo, mg, gpkg, db, out = sys.argv[1:6]
    os.makedirs(out, exist_ok=True)
    w = lambda df, name: df.to_csv(f"{out}/{name}", sep="\t", index=False,  # noqa: E731
                                   compression={"method": "gzip", "mtime": 0} if name.endswith(".gz") else None)
    units = sorted(f[:-6] for f in os.listdir(f"{mg}/scanned") if f.endswith(".files"))

    # scanned genomes and their catalogue metadata
    gl = []
    for u in units:
        files = [l.strip() for l in open(f"{mg}/scanned/{u}.files") if l.strip()]
        genomes = [os.path.basename(f).split(".faa")[0] for f in files]
        md = pd.read_csv(f"{mg}/mgnify_meta/{u}/genomes-all_metadata.tsv", sep="\t", dtype=str)
        md = md[md.Genome.isin(genomes)]
        if len(md) != len(genomes) or md.Genome.duplicated().any():
            sys.exit(f"{u}: {len(genomes)} scanned genomes, {len(md)} metadata rows")
        if (md.Genome != md.Species_rep).any():
            sys.exit(f"{u}: scanned genome that is not a species representative")
        md["unit"] = u
        gl.append(md)
    g = pd.concat(gl, ignore_index=True)
    if g.Genome.duplicated().any():
        sys.exit(f"genome in several catalogues: {g.Genome[g.Genome.duplicated()].unique()[:5]}")

    # proteins and calls (annotate_gtdb.py rule)
    hits = pd.read_csv(f"{mg}/hits.tsv", sep="\t", dtype=str, keep_default_na=False,
                       usecols=["protein", "unit", "genome", "length", "seq_sha256", "in_release_as", "prefilter_class"])
    hits = hits[hits.prefilter_class != "weak"]
    if not set(hits.genome) <= set(g.Genome):
        sys.exit("hit genomes outside the scanned set")
    uniq = pd.read_csv(f"{mg}/unique_seqs.tsv", sep="\t", dtype=str, keep_default_na=False)
    sc = pd.read_csv(f"{mg}/scored.tsv", sep="\t", dtype=str, keep_default_na=False).rename(columns={"query": "seq_id"})
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rel = pd.read_sql("select mrdb_acc as in_release_as, membership_status as release_status from v_master", con) \
            .drop_duplicates("in_release_as")
    p = hits.merge(uniq[["seq_sha256", "seq_id"]], on="seq_sha256", how="left") \
            .merge(sc[["seq_id", "typeI_detected_070", "provisional_status"]], on="seq_id", how="left") \
            .merge(rel, on="in_release_as", how="left")
    new = p.in_release_as.eq("")
    if (new & p.provisional_status.isna()).any():
        sys.exit(f"{int((new & p.provisional_status.isna()).sum())} new proteins without a scorer row")
    rs = p.release_status.fillna("")
    p["call"] = "other"
    p.loc[new & (p.typeI_detected_070 == "yes"), "call"] = "typeI"
    p.loc[new & (p.provisional_status == "heliorhodopsin_like"), "call"] = "helio"
    p.loc[~new & rs.str.startswith(("typeI_member", "typeI_candidate")), "call"] = "typeI"
    p.loc[~new & (rs == "heliorhodopsin"), "call"] = "helio"

    genes = pd.read_csv(f"{mg}/mgnify_hit_genes.tsv", sep="\t", dtype=str)
    p = p.merge(genes.drop(columns=["genome"]), on="protein", how="left")
    if p.contig.isna().any():
        sys.exit(f"{int(p.contig.isna().sum())} proteins without gene coordinates")
    p["source_collection"] = p.unit.map(collection)
    p = p.rename(columns={"protein": "source_protein", "in_release_as": "release_mrdb_acc", "seq_id": "env_seq_id"})
    cols = ["source_protein", "source_collection", "genome", "contig", "gene_num", "start", "end", "strand",
            "partial", "contig_n_genes", "edge_dist", "length", "seq_sha256", "env_seq_id", "prefilter_class", "call",
            "release_mrdb_acc"]
    w(p[cols].sort_values("source_protein"), "proteins.tsv.gz")

    # species profile
    tax = g.Lineage.str.split(";", expand=True)
    prof = pd.DataFrame({"genome": g.Genome, "source_collection": g.unit.map(collection), "gtdb_taxonomy": g.Lineage})
    for i, r in enumerate(RANKS):
        prof[f"gtdb_{r}"] = tax[i].str[3:].values
    prof["genome_type"] = g.Genome_type.values
    prof["completeness"], prof["contamination"] = g.Completeness.values, g.Contamination.values
    prof["quality_tool"] = "MGnify catalogue metadata"
    prof["is_high_quality"] = ((pd.to_numeric(g.Completeness) >= HQ_COMPLETENESS) &
                               (pd.to_numeric(g.Contamination) <= HQ_CONTAMINATION)).astype(int).values
    prof["habitat_keyword"] = g.unit.map(habitat).values
    cnt = p.pivot_table(index="genome", columns="call", values="source_protein", aggfunc="count", fill_value=0)
    for c, k in (("typeI", "n_typeI"), ("helio", "n_helio"), ("other", "n_other")):
        prof[k] = prof.genome.map(cnt[c] if c in cnt else {}).fillna(0).astype(int)
    w(prof.sort_values("genome"), "species_rhodopsin_profile.tsv.gz")

    # sequences
    gs = pd.read_csv(f"{gpkg}/sequences.tsv.gz", sep="\t", dtype=str, keep_default_na=False)
    want = p.drop_duplicates("seq_sha256")[["seq_sha256"]]
    nprot = p.groupby("seq_sha256").size().astype(str)
    shared = gs[gs.seq_sha256.isin(want.seq_sha256)].copy()
    own = uniq[uniq.seq_sha256.isin(want.seq_sha256) & ~uniq.seq_sha256.isin(gs.seq_sha256)].copy()
    raw = read_fasta(f"{mg}/scorer_input.faa")
    hf = {}
    for f in sorted(os.listdir(f"{mg}/raw/mgnify")):
        if f.endswith(".hits.faa"):
            hf.update(read_fasta(f"{mg}/raw/mgnify/{f}"))
    own["sequence"] = [raw.get(s) or hf[r].replace("*", "") for s, r in zip(own.seq_id, own.representative_protein)]
    scc = [c for c in gs.columns if c in sc.columns and c != "seq_id"]
    own = own.merge(sc[["seq_id"] + scc], on="seq_id", how="left")
    pl = pd.read_csv(f"{mg}/place_rt003/env_sens_placements_all_models.tsv", sep="\t", dtype=str, keep_default_na=False)
    pw = pl.pivot(index="source_acc", columns="model_tag", values=["clade_id", "clade_lwr", "clade_call_qc"])
    pw.columns = [f"rt003_{a}_{b}" for a, b in pw.columns]
    hp = pd.read_csv(f"{mg}/place_ht001/MR_HT_001_placements_all_models.tsv", sep="\t", dtype=str, keep_default_na=False)
    hp = hp[["source_acc", "clade_id", "clade_lwr", "clade_call_qc"]].add_prefix("ht001_") \
           .rename(columns={"ht001_source_acc": "seq_id"})
    own = own.merge(pw, left_on="seq_id", right_index=True, how="left").merge(hp, on="seq_id", how="left")
    own = own.rename(columns={"seq_id": "env_seq_id", "in_release_as": "release_mrdb_acc"})
    own = own.reindex(columns=gs.columns).fillna("")
    seqs = pd.concat([shared, own], ignore_index=True)
    seqs["n_proteins"] = seqs.seq_sha256.map(nprot)
    if len(seqs) != len(want) or seqs.seq_sha256.duplicated().any():
        sys.exit("sequence rows do not match the proteins")

    # checks: the MGnify scorer run agrees with the GTDB package on shared sequences; every new Type-I / helio
    # sequence was placed
    chk = shared[["env_seq_id", "membership_score", "provisional_status"]].merge(
        sc[["seq_id", "membership_score", "provisional_status"]], left_on="env_seq_id", right_on="seq_id",
        suffixes=("", "_mg"))
    diff = chk[(chk.membership_score != chk.membership_score_mg) | (chk.provisional_status != chk.provisional_status_mg)]
    if len(diff):
        sys.exit(f"{len(diff)} shared sequences score differently in the MGnify run")
    call = p.drop_duplicates("seq_sha256").set_index("seq_sha256").call
    o = own.set_index("seq_sha256")
    newo = o[o.release_mrdb_acc.eq("")]
    miss_t = newo[(call.reindex(newo.index) == "typeI") & newo.rt003_clade_call_qc_run1.eq("")]
    miss_h = newo[(call.reindex(newo.index) == "helio") & newo.ht001_clade_call_qc.eq("")]
    if len(miss_t) or len(miss_h):
        sys.exit(f"unplaced new sequences: {len(miss_t)} Type-I, {len(miss_h)} heliorhodopsin")
    w(seqs.sort_values("env_seq_id"), "sequences.tsv.gz")

    # parameters
    params = []
    for u in units:
        c = collection(u)
        d = dict(zip(*[iter(open(f"{mg}/scanned/{u}.done").read().split())] * 2))
        params.append((c, "source", f"{c} species representatives (reps/*.faa, {d['genome_files']} genomes, "
                                    f"{int(d['proteins']):,} proteins; hmmsearch hit proteins {d['hit_proteins']})"))
        params.append((c, "habitat_keyword", f"catalogue biome: {habitat(u)}"))
    common = [
        ("genome_selection", "species representatives staged with completeness >= 90 and contamination <= 5 (catalogue "
                             "metadata); every scanned genome is therefore high quality, and genomes below that bar are "
                             "not in MicroRhodoDB-Env"),
        ("profiles", "PF01036.25, PF18761.8 and the five v1.6.2 family HMMs (rhodo7.hmm SHA-256 "
                     "a65116a4af56cdb992d9dd94776b6588a24630a756aa2712f4985e23fd4d02e1)"),
        ("prefilter", "HMMER 3.4 hmmsearch -E 1e-3 --domE 1e-3 -Z 618638921 (the GTDB R232 search space, so E-values "
                      "are comparable)"),
        ("prefilter_class", "as GTDB R232: pfam_typeI: PF01036 >= GA 24.6 and > PF18761; pfam_helio: PF18761 >= GA 26.7 "
                            "and >= PF01036; family_only: family HMM E <= 1e-10 (bestrhodopsin: HMM 133-750 overlap >= 50)"),
        ("scorer", "tools/mrdb_search.py, release v1.6.2 (frozen v1.2 scorer; DIAMOND 2.1.10, HMMER 3.4)"),
        ("call", "as GTDB R232 (pipeline/env_scan/annotate_gtdb.py)"),
        ("taxonomy", "GTDB-Tk lineage from the catalogue's genomes-all_metadata.tsv (the GTDB release each catalogue "
                     "was classified with, not necessarily R232)"),
        ("gene_coordinates", "representative's GFF (pipeline/env_scan/mgnify_hit_genes.py); gene_num = CDS order on the "
                             "contig; partial from the GFF attribute, else from the contig ends"),
        ("high_quality_genome", "completeness >= 90 and contamination <= 5 (catalogue metadata)"),
        ("placement", "sequences also in GTDB R232 keep the GTDB placements; the others were placed with the same "
                      "commands (MR_RT_003: EPA-ng 0.3.8 --filter-max 7, Q.pfam+F+R9 primary, LG+G4, LG+R4; MR_HT_001: "
                      "Q.pfam+F+R8, heliorhodopsins only)"),
        ("identity_rule", "sequences compared by SHA-256 of the upper-cased sequence without '*'"),
    ]
    params += [("MGnify", k, v) for k, v in common]
    pd.DataFrame(params, columns=["source_collection", "key", "value"]).to_csv(
        f"{out}/scan_parameters.tsv", sep="\t", index=False)

    files = sorted(f for f in os.listdir(out) if f != "SHA256SUMS")
    with open(f"{out}/SHA256SUMS", "w") as f:
        for name in files:
            f.write(f"{sha256(f'{out}/{name}')}  {name}\n")
    nn = int(((~seqs.seq_sha256.isin(gs.seq_sha256)) & seqs.release_mrdb_acc.eq("")).sum())
    print(f"genomes {len(prof)} (hq {int(prof.is_high_quality.sum())}), proteins {len(p)} {p.call.value_counts().to_dict()}, "
          f"sequences {len(seqs)} (shared with GTDB {len(shared)}, new to GTDB and the release {nn}) -> {out}")


if __name__ == "__main__":
    main()
