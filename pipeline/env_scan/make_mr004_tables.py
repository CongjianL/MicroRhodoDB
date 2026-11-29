#!/usr/bin/env python3
"""Write the database-format tables of the MR_RT_004 reference package (inputs of pipeline/v170/build_v170.py).

  tree_meta.tsv                         reference_tree row content
  tree_tables/tree_nodes.tsv, tree_edges.tsv
                                        from the EPA-ng jplace of the primary placement (pipeline/v150/export_tree_tables.py),
                                        so placement.best_edge joins tree_edge.edge_id
  clades/MR_CLD4_clades_db.tsv          clade-table rows (scheme MR_CLD4): level-1 clades, level-2 subclades, backbone
                                        groups; replicate Jaccards (run2, run3, midpoint) for level 1; name, naming_basis
                                        and name_basis_type left empty (curation_v170 decisions, rule CLD4N)
  clades/clade_robustness_grid_db.tsv   clade_robustness rows; tree = 'MR_RT_004/<runN>.treefile'
  placement/placements_release_records.tsv
                                        placement-table rows (without tree_id/track/is_current, added by the builder)
  clades/crosswalk_mr_cld3.tsv          clade_crosswalk rows: release records' MR_CLD3 clade (record_clade) against their
                                        MR_CLD4 clade (reference tip, or primary placement with clade_call_qc 'assigned')
Usage: make_mr004_tables.py <refpkg/MR_RT_004> <release db>
"""
import hashlib
import os
import sqlite3
import subprocess
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))


def md5(p):
    return hashlib.md5(open(p, "rb").read()).hexdigest()


def main():
    R, db = sys.argv[1:3]
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    A = pd.read_csv(f"{R}/tips_annot.tsv", sep="\t", dtype=str)

    # tree tables from the primary jplace
    os.makedirs(f"{R}/tree_tables", exist_ok=True)
    subprocess.run([sys.executable, f"{HERE}/../v150/export_tree_tables.py", f"{R}/placement/placements_Q_pfam_F_R9.jplace",
                    "MR_RT_004", f"{R}/tree_tables/tree_nodes.tsv", f"{R}/tree_tables/tree_edges.tsv"], check=True)

    rep = open(f"{R}/tree/run1.iqtree").read()
    ll = float(rep.split("Log-likelihood of the tree:")[1].split()[0])
    roles = A.tip_role.value_counts().to_dict()
    meta = {
        "n_tips": len(A), "model": "Q.pfam+F+R9", "log_likelihood": ll, "treefile_md5": md5(f"{R}/tree/run1.treefile"),
        "method": "IQ-TREE 2.3.6; UFBoot2 1000 + SH-aLRT 1000; 3 independent searches (seeds 1603 = run1 release tree, "
                  "1601 = run2 with ModelFinder, 1602 = run3)",
        "note": (f"{len(A)} tips: the 472 MR_RT_003 tips plus {roles.get('env_cl0.6_representative', 0)} GTDB R232 cl0.6 "
                 "representatives of Type-I sequences that share no 60%-identity cluster with an MR_RT_003 tip "
                 "(pipeline/env_scan/make_tree_pools.py). MAFFT L-INS-i, ClipKIT kpic-smart-gap (534 of 1,014 columns). "
                 "Biological root = heliorhodopsin outgroup (15 tips, monophyletic in run1 and run3; one outgroup tip "
                 "groups with a long-branched amoebozoan tip in run2). Supplementary tree: record_clade, function "
                 "evidence and all is_current placements stay on MR_RT_003. Reference package refpkg/MR_RT_004/.")}
    pd.DataFrame(list(meta.items()), columns=["key", "value"]).to_csv(f"{R}/tree_meta.tsv", sep="\t", index=False)

    # placements
    P = pd.read_csv(f"{R}/placement/mr_rt_004_placements_all_models.tsv", sep="\t", dtype=str)
    P["best_edge"] = "E" + P.best_edge.astype(int).map("{:04d}".format)
    cols = ["source_acc", "model_tag", "best_edge", "best_lwr", "best_pendant", "clade_id", "clade_lwr", "subclade_id",
            "subclade_lwr", "n_credible95", "lwr_weighted_pendant", "clade_call", "subclade_call", "placement_qc",
            "clade_call_qc"]
    P[cols].fillna("").to_csv(f"{R}/placement/placements_release_records.tsv", sep="\t", index=False)
    edges = set(pd.read_csv(f"{R}/tree_tables/tree_edges.tsv", sep="\t", dtype=str).edge_id)
    if not set(P.best_edge) <= edges:
        sys.exit("placement edges not in tree_edges")

    # clade rows
    C = pd.read_csv(f"{R}/clades/MR_CLD4_clades.tsv", sep="\t", dtype=str, keep_default_na=False)
    S = pd.read_csv(f"{R}/clades/MR_CLD4_subclades.tsv", sep="\t", dtype=str, keep_default_na=False)
    T = pd.read_csv(f"{R}/clades/MR_CLD4_tips.tsv", sep="\t", dtype=str, keep_default_na=False)
    st = pd.read_csv(f"{R}/clades/clade_stability_primary.tsv", sep="\t")
    st.index = C.clade_id.values
    rc = pd.read_sql("SELECT source_acc, clade_id AS mr_cld3 FROM record_clade", con)
    prim = P[P.model_tag == "Q_pfam_F_R9"]
    rec4 = pd.concat([T[["source_acc", "clade_id", "subclade_id"]].assign(basis="tip"),
                      prim[prim.clade_call_qc == "assigned"][["source_acc", "clade_id", "subclade_id"]].fillna("")
                      .assign(basis="placement")])
    rec4 = rec4[rec4.source_acc.isin(set(rc.source_acc))]
    j = rec4.merge(rc, on="source_acc")
    n4 = j.groupby("clade_id").size()
    rows = []
    # name, naming_basis and name_basis_type are left empty: all three are curation decisions (curation/v170,
    # rule CLD4N, drafted by pipeline/v170/draft_decisions_v170.py from the evidence in this package)
    for c in C.itertuples():
        js = [float(st.at[c.clade_id, "jaccard_run2.treefile"]), float(st.at[c.clade_id, "jaccard_run3.treefile"]),
              float(st.at[c.clade_id, "jaccard_midpoint"])]
        rows.append(dict(clade_id=c.clade_id, level=1, parent_clade_id="", n_tips=c.n_tips, ufboot=c.ufboot,
                         sh_alrt=c.sh_alrt, dominant_subfamily_v14=c.dominant_subfamily_v14,
                         dominant_helixC_motif=c.dominant_helixC_motif, dominant_domain=c.dominant_domain,
                         dominant_phylum=c.dominant_phylum, e1_classes_tips=c.e1_classes, name="", naming_basis="",
                         n_records_assigned=int(n4.get(c.clade_id, 0)), tree_id="MR_RT_004", scheme="MR_CLD4",
                         jaccard_run2=js[0], jaccard_run3=js[1], jaccard_midpoint_rooting=js[2],
                         min_cross_replicate_jaccard=min(js), name_basis_type=""))
    sub4 = j[j.subclade_id != ""].groupby("subclade_id").size()
    for s in S.itertuples():
        rows.append(dict(clade_id=s.subclade_id, level=2 if s.parent_clade != "backbone" else 1,
                         parent_clade_id=s.parent_clade, n_tips=s.n_tips, ufboot=s.ufboot, sh_alrt=s.sh_alrt,
                         dominant_subfamily_v14=s.dominant_subfamily_v14, dominant_helixC_motif=s.dominant_helixC_motif,
                         dominant_domain=s.dominant_domain, dominant_phylum=s.dominant_phylum, e1_classes_tips=s.e1_classes,
                         name="", naming_basis="", n_records_assigned=int(sub4.get(s.subclade_id, 0)), tree_id="MR_RT_004",
                         scheme="MR_CLD4", name_basis_type=""))
    pd.DataFrame(rows).to_csv(f"{R}/clades/MR_CLD4_clades_db.tsv", sep="\t", index=False)

    rob = pd.read_csv(f"{R}/clades/clade_robustness_grid.tsv", sep="\t")
    rob["tree"] = "MR_RT_004/" + rob.tree
    rob.to_csv(f"{R}/clades/clade_robustness_grid_db.tsv", sep="\t", index=False)

    # crosswalk MR_CLD3 <-> MR_CLD4 (level-1 clades, release records)
    l1 = j[j.clade_id.str.match(r"^MR_CLD4_\d{3}$") & j.mr_cld3.notna() & (j.mr_cld3 != "")]
    n3 = rc.groupby("mr_cld3").size()
    cw = l1.groupby(["mr_cld3", "clade_id"]).size().rename("n_shared").reset_index()
    cw = pd.DataFrame({"clade_id": cw.mr_cld3, "scheme": "MR_CLD4", "other_id": cw.clade_id, "n_shared": cw.n_shared,
                       "frac_of_mr_cld3": (cw.n_shared / cw.mr_cld3.map(n3)).round(3),
                       "frac_of_other": (cw.n_shared / cw.clade_id.map(n4)).round(3), "level": "clade",
                       "parent_clade_id": cw.mr_cld3})
    cw.to_csv(f"{R}/clades/crosswalk_mr_cld3.tsv", sep="\t", index=False)
    print(f"tree_meta ll={ll}; placements {len(P)}; clade rows {len(rows)} ({len(C)} level-1, {len(S)} subclades/backbone); "
          f"robustness {len(rob)}; crosswalk {len(cw)}; records with an MR_CLD4 clade {j.source_acc.nunique()}")


if __name__ == "__main__":
    main()
