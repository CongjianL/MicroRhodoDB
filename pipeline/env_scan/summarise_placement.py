#!/usr/bin/env python3
"""Combine EPA-ng placements of the environmental scan with the per-protein table and summarise by clade.

Clade per protein: the release record's clade for sequences already in MicroRhodoDB, otherwise the placement's
level-1 clade when clade_call_qc is 'assigned' (LWR >= 0.90, LWR-weighted pendant <= 1.0, the v1.5 rule).
distant_assigned / tentative / unassigned / outgroup placements keep no clade and are reported as such.

Usage: summarise_placement.py <proteins.tsv> <env_placements_all_models.tsv> <release sqlite> <out_dir>
Writes: proteins_placed.tsv, clade_summary.tsv, clade_by_phylum.tsv, unplaced_by_phylum.tsv,
        placement_vs_nn.tsv
"""
import sqlite3
import sys

import pandas as pd


def main():
    prot, plc, db, out = sys.argv[1:5]
    p = pd.read_csv(prot, sep="\t", dtype=str)
    pl = pd.read_csv(plc, sep="\t", dtype=str).rename(columns={"source_acc": "seq_id"})
    pl = pl[["seq_id", "clade_id", "clade_lwr", "subclade_id", "clade_call", "clade_call_qc",
             "lwr_weighted_pendant", "n_credible95"]].add_prefix("pl_").rename(columns={"pl_seq_id": "seq_id"})
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    names = dict(con.execute("select clade_id, name from clade"))

    p = p.merge(pl, on="seq_id", how="left")
    new = p.in_release_as.isna()
    placed_ok = p.pl_clade_call_qc == "assigned"
    p["final_clade_id"] = None
    p.loc[~new, "final_clade_id"] = p.loc[~new, "clade_id"]
    p.loc[new & placed_ok, "final_clade_id"] = p.loc[new & placed_ok, "pl_clade_id"]
    p["final_clade_basis"] = "none"
    p.loc[~new & p.clade_id.notna(), "final_clade_basis"] = "release_record"
    p.loc[new & placed_ok, "final_clade_basis"] = "placement_assigned"
    p.loc[new & ~placed_ok & p.pl_clade_call_qc.notna(), "final_clade_basis"] = "placement_" + p.pl_clade_call_qc
    p["final_clade_name"] = p.final_clade_id.map(names)
    p.to_csv(f"{out}/proteins_placed.tsv", sep="\t", index=False)

    t1 = p[p.call.isin(["typeI", "other"])]
    # Agreement of placement with the nearest-neighbour clade (new sequences with both).
    both = t1[t1.in_release_as.isna() & t1.pl_clade_call_qc.eq("assigned") & t1.clade_basis.eq("nearest_neighbour")
              & t1.clade_id.notna()]
    agree = (both.pl_clade_id == both.clade_id)
    pd.DataFrame([{"n_new_assigned_with_nn_clade": len(both), "same_level1_clade": int(agree.sum()),
                   "fraction": round(agree.mean(), 4)}]).to_csv(f"{out}/placement_vs_nn.tsv", sep="\t", index=False)

    rel = pd.read_sql("select clade_id as final_clade_id, count(*) as release_records from v_counted "
                      "where membership_status like 'typeI%' and clade_id is not null and clade_id != '' "
                      "group by clade_id", con)
    s = t1.groupby(["final_clade_id"], dropna=False).agg(
        gtdb_proteins=("protein", "size"), gtdb_species=("genome", "nunique"),
        new_sequences=("in_release_as", lambda x: int(x.isna().sum())),
        phyla=("gtdb_p", "nunique"), top_phylum=("gtdb_p", lambda x: x.value_counts().index[0])).reset_index()
    s = s.merge(rel, on="final_clade_id", how="outer").fillna({"gtdb_proteins": 0, "release_records": 0})
    s.insert(1, "clade_name", s.final_clade_id.map(names))
    s["fold_vs_release"] = (s.gtdb_proteins / s.release_records.where(s.release_records > 0)).round(2)
    s.sort_values("gtdb_proteins", ascending=False).to_csv(f"{out}/clade_summary.tsv", sep="\t", index=False)

    cp = t1[t1.final_clade_id.notna()].pivot_table(index="final_clade_id", columns="gtdb_p", values="protein",
                                                   aggfunc="count", fill_value=0)
    cp.to_csv(f"{out}/clade_by_phylum.tsv", sep="\t")
    un = t1[t1.final_clade_id.isna()]
    (un.groupby(["final_clade_basis", "gtdb_p"]).size().rename("proteins").reset_index()
       .sort_values("proteins", ascending=False).to_csv(f"{out}/unplaced_by_phylum.tsv", sep="\t", index=False))

    print("Type-I/other proteins by clade basis:", t1.final_clade_basis.value_counts().to_dict())
    print(f"placement vs nearest-neighbour clade: {int(agree.sum())}/{len(both)} same ({agree.mean():.3f})")


if __name__ == "__main__":
    main()
