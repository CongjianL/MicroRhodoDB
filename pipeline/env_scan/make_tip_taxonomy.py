#!/usr/bin/env python3
"""Domain, phylum and helix-C motif for every tip of the expanded Type-I and heliorhodopsin trees.

ENV_ tips (GTDB representatives): GTDB domain/phylum of the representative protein's genome.
UniProt tips (MR_RT_003) and MRDB tips (release heliorhodopsins): GTDB phylum from v_master.gtdb_taxonomy when
present, else the NCBI phylum (refpkg tips_annot.tsv, or the protein lineage) - label_source says which.
Usage: make_tip_taxonomy.py <repo> <env_scan dir> <tips.tsv> <out.tsv>
"""
import sqlite3
import sys

import pandas as pd


def main():
    repo, env, tipsf, out = sys.argv[1:5]
    tips = pd.read_csv(tipsf, sep="\t", dtype=str)
    con = sqlite3.connect(f"file:{repo}/releases/v1.6.2/db/microrhododb_v1.6.2.sqlite?mode=ro", uri=True)
    vm = pd.read_sql("select v.mrdb_acc, v.source_acc, v.tax_domain, v.gtdb_taxonomy, v.helixC_motif, "
                     "s.taxonomy as ncbi_lineage from v_master v left join sequence_source s using(source_acc)", con)
    ann = pd.read_csv(f"{repo}/refpkg/MR_RT_003/tips_annot.tsv", sep="\t", dtype=str).set_index("source_acc")
    pp = pd.read_csv(f"{env}/gtdb_annot/proteins_placed.tsv", sep="\t", dtype=str,
                     usecols=["protein", "seq_id", "gtdb_d", "gtdb_p", "helixC"])
    rep = pd.read_csv(f"{env}/gtdb_only/unique_seqs.tsv", sep="\t", dtype=str).set_index("seq_id").representative_protein
    by_prot = pp.drop_duplicates("protein").set_index("protein")
    by_src = vm.set_index("source_acc"); by_mrdb = vm.set_index("mrdb_acc")

    def ncbi_phylum(lineage):
        if not isinstance(lineage, str):
            return None
        parts = [p.strip() for p in lineage.split(",")]
        for part in parts:
            if "(phylum)" in part:
                return part.replace("(phylum)", "").strip()
        # no phylum rank (common for protists): the first named group under the domain, e.g. 'Sar', 'Haptista'
        for i, part in enumerate(parts):
            if "(domain)" in part and i + 1 < len(parts):
                return "euk_group:" + parts[i + 1].split(" (")[0]
        return None

    rows = []
    for t in tips.tip:
        if t.startswith("ENV_"):
            r = by_prot.loc[rep[t]]
            rows.append((t, r.gtdb_d, r.gtdb_p, r.helixC, "gtdb_genome"))
            continue
        v = by_mrdb.loc[t] if t in by_mrdb.index else (by_src.loc[t] if t in by_src.index else None)
        if isinstance(v, pd.DataFrame):
            v = v.iloc[0]
        dom = v.tax_domain if v is not None else (ann.at[t, "tax_domain"] if t in ann.index else None)
        gt = v.gtdb_taxonomy if v is not None else None
        if isinstance(gt, str) and "p__" in gt:
            ph, src = gt.split("p__")[1].split(";")[0], "gtdb_taxid_map"
        else:
            ph = ann.at[t, "phylum"] if t in ann.index and isinstance(ann.at[t, "phylum"], str) else \
                ncbi_phylum(v.ncbi_lineage if v is not None else None)
            src = "ncbi"
        motif = v.helixC_motif if v is not None else (ann.at[t, "helixC_motif"] if t in ann.index else None)
        rows.append((t, dom or "unknown", ph or f"unknown_{dom or 'domain'}", motif, src))
    T = pd.DataFrame(rows, columns=["tip", "domain", "phylum", "helixC", "label_source"])
    T.to_csv(out, sep="\t", index=False)
    print(out, len(T), T.label_source.value_counts().to_dict(), "unknown phylum:",
          int(T.phylum.str.startswith("unknown").sum()))


if __name__ == "__main__":
    main()
