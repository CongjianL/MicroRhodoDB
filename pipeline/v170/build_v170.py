#!/usr/bin/env python3
"""Build MicroRhodoDB v1.7.0 from the immutable v1.6.2 database.

v1.7.0 adds genome context and a supplementary reference tree. It does not change the corpus, the scorer, its
thresholds, membership, function evidence, MR_RT_003, its placements or record_clade; all counts stay as in v1.6.2.

  1  verify the v1.6.2 checksum and copy it (v1.6.2 is opened read-only and never modified); verify envpkg and
     refpkg/MR_RT_004 checksums
  2  genome_occurrence: release records whose sequence occurs in a GTDB R232 species representative
     (exact SHA-256 identity, checked against mrdb_accession.sequence_sha256)
  3  species_rhodopsin_profile (199,923 GTDB R232 species representatives) and view v_prevalence_phylum
     (prevalence among high-quality genomes); env_scan_parameter
  4  MR_RT_004 as a supplementary reference tree: reference_tree row (status 'supplementary'), tree_node /
     tree_edge, clade rows of scheme MR_CLD4, clade_tip, clade_robustness, placement rows of every release record
     that is not a tip (track 'supplementary_MR_RT_004', is_current = 0, so every query on is_current = 1 still
     returns MR_RT_003 only), clade_crosswalk MR_CLD3 <-> MR_CLD4, view v_record_clade_mr_cld4
  5  apply curation/v170 decisions (DOC1 reference_tree note; CLD4N clade names), table curation_v170_decision,
     v_curation_decision extended
  6  release_metadata rows for 1.7.0; data dictionary (100% coverage); integrity and foreign-key checks

Usage: python pipeline/v170/build_v170.py --base <v1.6.2 db> --envpkg envpkg/gtdb_r232 --treepkg refpkg/MR_RT_004
         --decisions <tsv> --tdefs <tsv> --cdefs <tsv> --out-db <db> --dict-tsv <tsv> --log <txt>
"""
import argparse
import hashlib
import os
import sqlite3
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "v160"))
import data_dictionary_v160 as ddict  # noqa: E402

V162_SHA256 = "7f2bf0c766ffa1f3f2730c493a1bbeca8b50871f6e2a2f462ab6f9c49dc03288"
RELEASE, RELEASE_DATE, SCHEMA = "1.7.0", "2026-11-28", "v170.1"
TREE_ID, SCHEME, TRACK = "MR_RT_004", "MR_CLD4", "supplementary_MR_RT_004"
COLLECTION = "GTDB R232"
log_lines = []


def log(msg):
    print(msg)
    log_lines.append(msg)


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def verify_sums(d):
    n = 0
    for line in open(f"{d}/SHA256SUMS"):
        if not line.strip():
            continue
        want, name = line.split(maxsplit=1)
        name = name.strip()
        if sha256(f"{d}/{name}") != want:
            sys.exit(f"checksum mismatch: {d}/{name}")
        n += 1
    return n


def put(con, df, name, ints=(), reals=(), pk=None):
    df = df.replace("", None).copy()
    for c in df.columns:
        if c in ints:
            df[c] = pd.to_numeric(df[c]).astype("Int64")
        elif c in reals:
            df[c] = pd.to_numeric(df[c])
    typ = lambda c: "INTEGER" if c in ints else ("REAL" if c in reals else "TEXT")  # noqa: E731
    cols = ", ".join(f'"{c}" {typ(c)}' for c in df.columns)
    if pk:
        cols += f", PRIMARY KEY ({', '.join(pk)})"
    con.execute(f'CREATE TABLE "{name}" ({cols})')
    df.to_sql(name, con, if_exists="append", index=False)
    return len(df)


def add_genome_context(con, envpkg):
    rd = lambda n: pd.read_csv(f"{envpkg}/{n}", sep="\t", dtype=str, keep_default_na=False)  # noqa: E731
    occ, prof, par = rd("genome_occurrence.tsv.gz"), rd("species_rhodopsin_profile.tsv.gz"), rd("scan_parameters.tsv")
    acc = pd.read_sql("SELECT mrdb_acc, sequence_sha256 FROM mrdb_accession", con)
    j = occ.merge(acc, left_on="release_mrdb_acc", right_on="mrdb_acc", how="left")
    if j.mrdb_acc.isna().any() or (j.seq_sha256 != j.sequence_sha256).any():
        sys.exit("genome_occurrence: accession missing or sequence hash differs from mrdb_accession")
    p = prof.set_index("gtdb_genome")
    o = pd.DataFrame({
        "mrdb_acc": j.release_mrdb_acc, "genome_collection": COLLECTION, "genome_accession": j.gtdb_genome,
        "protein_id": j.gtdb_protein, "contig": j.contig, "gene_num": j.gene_num, "start": j.start, "end": j.end,
        "strand": j.strand, "partial": j.partial, "contig_n_genes": j.contig_n_genes, "edge_dist": j.edge_dist,
        "gtdb_taxonomy": j.gtdb_genome.map(p.gtdb_taxonomy), "genome_type": j.gtdb_genome.map(p.genome_type),
        "checkm2_completeness": j.gtdb_genome.map(p.checkm2_completeness),
        "checkm2_contamination": j.gtdb_genome.map(p.checkm2_contamination),
        "is_high_quality": j.gtdb_genome.map(p.is_high_quality), "match_basis": "exact_sequence_sha256"})
    n = put(con, o.sort_values(["mrdb_acc", "protein_id"]), "genome_occurrence",
            ints={"gene_num", "start", "end", "strand", "contig_n_genes", "edge_dist", "is_high_quality"},
            reals={"checkm2_completeness", "checkm2_contamination"}, pk=("genome_collection", "protein_id"))
    con.execute("CREATE INDEX ix_genome_occurrence_mrdb ON genome_occurrence(mrdb_acc)")
    prof = prof.rename(columns={"gtdb_genome": "genome_accession"})
    prof.insert(1, "genome_collection", COLLECTION)
    ns = put(con, prof, "species_rhodopsin_profile",
             ints={"is_high_quality", "n_typeI", "n_helio", "n_other"},
             reals={"checkm2_completeness", "checkm2_contamination"}, pk=("genome_collection", "genome_accession"))
    con.execute("""CREATE VIEW v_prevalence_phylum AS
        SELECT genome_collection, gtdb_domain, gtdb_phylum, COUNT(*) AS n_species,
               SUM(is_high_quality) AS n_high_quality,
               SUM(is_high_quality AND n_typeI > 0) AS n_hq_with_typeI,
               SUM(is_high_quality AND n_helio > 0) AS n_hq_with_helio,
               ROUND(1.0 * SUM(is_high_quality AND n_typeI > 0) / NULLIF(SUM(is_high_quality), 0), 4) AS frac_hq_with_typeI,
               ROUND(1.0 * SUM(is_high_quality AND n_helio > 0) / NULLIF(SUM(is_high_quality), 0), 4) AS frac_hq_with_helio,
               SUM(n_typeI > 0) AS n_with_typeI_any_quality, SUM(n_helio > 0) AS n_with_helio_any_quality
        FROM species_rhodopsin_profile GROUP BY 1, 2, 3""")
    par.insert(0, "genome_collection", COLLECTION)
    put(con, par, "env_scan_parameter", pk=("genome_collection", "key"))
    log(f"genome_occurrence {n} rows ({o.mrdb_acc.nunique()} MRDB accessions in {o.genome_accession.nunique()} "
        f"genomes); species_rhodopsin_profile {ns} rows; v_prevalence_phylum; env_scan_parameter {len(par)} rows")
    return o


def add_tree(con, pkg):
    rd = lambda n: pd.read_csv(f"{pkg}/{n}", sep="\t", dtype=str, keep_default_na=False)  # noqa: E731
    meta = dict(rd("tree_meta.tsv").values)
    con.execute("INSERT INTO reference_tree (tree_id, n_tips, method, model, log_likelihood, treefile_md5, unrooted, "
                "status, note) VALUES (?, ?, ?, ?, ?, ?, 1, 'supplementary', ?)",
                (TREE_ID, int(meta["n_tips"]), meta["method"], meta["model"], float(meta["log_likelihood"]),
                 meta["treefile_md5"], meta["note"]))
    nodes, edges = rd("tree_tables/tree_nodes.tsv"), rd("tree_tables/tree_edges.tsv")
    for df, t in ((nodes, "tree_node"), (edges, "tree_edge")):
        cols = [c for c in df.columns]
        df = df.replace("", None)
        con.executemany(f"INSERT INTO {t} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                        df.itertuples(index=False, name=None))
    cl = rd("clades/MR_CLD4_clades_db.tsv")
    cols = list(cl.columns)
    con.executemany(f"INSERT INTO clade ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    cl.replace("", None).itertuples(index=False, name=None))
    ct = rd("clades/MR_CLD4_tips.tsv")
    con.executemany("INSERT INTO clade_tip (source_acc, clade_id, subclade_id, tree_id) VALUES (?, ?, ?, ?)",
                    [(a, c, s or None, TREE_ID) for a, c, s in zip(ct.source_acc, ct.clade_id, ct.subclade_id)])
    rob = rd("clades/clade_robustness_grid_db.tsv")
    cols = list(rob.columns)
    con.executemany(f"INSERT INTO clade_robustness ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    rob.itertuples(index=False, name=None))
    pl = rd("placement/placements_release_records.tsv")
    pl["tree_id"], pl["track"] = TREE_ID, TRACK
    pl["is_current"] = 0
    cols = list(pl.columns)
    con.executemany(f"INSERT INTO placement ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    pl.replace("", None).itertuples(index=False, name=None))
    cw = rd("clades/crosswalk_mr_cld3.tsv")
    cols = list(cw.columns)
    con.executemany(f"INSERT INTO clade_crosswalk ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    cw.replace("", None).itertuples(index=False, name=None))
    con.execute(f"""CREATE VIEW v_record_clade_mr_cld4 AS
        SELECT a.source_acc, a.mrdb_acc,
               COALESCE(t.clade_id, p.clade_id) AS mr_cld4_clade_id,
               COALESCE(t.subclade_id, p.subclade_id) AS mr_cld4_subclade_id,
               CASE WHEN t.source_acc IS NOT NULL THEN 'reference_tip'
                    WHEN p.source_acc IS NOT NULL THEN p.clade_call_qc
                    WHEN n.source_acc IS NOT NULL THEN 'outgroup_tip' END AS mr_cld4_call,
               p.clade_lwr AS mr_cld4_clade_lwr, rc.clade_id AS mr_cld3_clade_id
        FROM accession_map a
        LEFT JOIN clade_tip t ON t.source_acc = a.source_acc AND t.tree_id = '{TREE_ID}'
        LEFT JOIN tree_node n ON n.source_acc = a.source_acc AND n.tree_id = '{TREE_ID}' AND n.kind = 'tip'
        LEFT JOIN placement p ON p.source_acc = a.source_acc AND p.tree_id = '{TREE_ID}' AND p.model_tag = 'Q_pfam_F_R9'
        LEFT JOIN record_clade rc ON rc.source_acc = a.source_acc""")
    log(f"{TREE_ID}: reference_tree (supplementary), tree_node {len(nodes)}, tree_edge {len(edges)}, clade {len(cl)} "
        f"({SCHEME}), clade_tip {len(ct)}, clade_robustness {len(rob)}, placement {len(pl)} ({TRACK}, is_current 0), "
        f"clade_crosswalk {len(cw)}; view v_record_clade_mr_cld4")


def apply_decisions(con, d):
    keys = {"reference_tree": "tree_id", "clade": "clade_id"}
    for r in d.itertuples():
        k = keys[r.table_name]
        cur = con.execute(f'SELECT "{r.field}" FROM {r.table_name} WHERE {k} = ?', (r.object_id,)).fetchall()
        if len(cur) != 1:
            sys.exit(f"{r.decision_id}: expected one {r.table_name} row {r.object_id}, found {len(cur)}")
        if (cur[0][0] or "") != r.old_value:
            sys.exit(f"{r.decision_id}: {r.table_name}.{r.field} of {r.object_id} is {cur[0][0]!r}, expected {r.old_value!r}")
        con.execute(f'UPDATE {r.table_name} SET "{r.field}" = ? WHERE {k} = ?', (r.new_value or None, r.object_id))
    log(f"applied {len(d)} curation_v170 decisions ({d.rule.value_counts().to_dict()})")


def main():
    ap = argparse.ArgumentParser()
    for a in ("--base", "--envpkg", "--treepkg", "--decisions", "--tdefs", "--cdefs", "--out-db", "--dict-tsv", "--log"):
        ap.add_argument(a, required=True)
    a = ap.parse_args()
    got = sha256(a.base)
    if got != V162_SHA256:
        sys.exit(f"base database checksum {got} != v1.6.2 {V162_SHA256}")
    ne, nt = verify_sums(a.envpkg), verify_sums(a.treepkg)
    os.makedirs(os.path.dirname(a.out_db) or ".", exist_ok=True)
    tmp = a.out_db + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    src = sqlite3.connect(f"file:{a.base}?mode=ro", uri=True)
    con = sqlite3.connect(tmp)
    src.backup(con)
    src.close()
    log(f"copied v1.6.2 ({V162_SHA256[:16]}...) read-only; envpkg {ne} files and {TREE_ID} package {nt} files verified")

    before = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
              for t in ("membership", "function_evidence", "record_clade", "accession_map")}
    add_genome_context(con, a.envpkg)
    add_tree(con, a.treepkg)

    d = pd.read_csv(a.decisions, sep="\t", dtype=str, keep_default_na=False)
    if (d.decided_by == "UNSIGNED").any():
        log("WARNING: curation_v170 decisions are UNSIGNED (decided_by); the v1.7.0 release test fails until they are signed")
    apply_decisions(con, d)
    d.to_sql("curation_v170_decision", con, index=False)
    view = con.execute("SELECT sql FROM sqlite_master WHERE name = 'v_curation_decision'").fetchone()[0]
    con.execute("DROP VIEW v_curation_decision")
    con.execute(view + """
        UNION ALL
        SELECT '1.7.0', decision_id, rule, NULL, NULL, table_name || '.' || field || ' [' || object_id || ']',
               old_value, new_value, 'APPROVE', decided_by, decided_at
        FROM curation_v170_decision""")
    after = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in before}
    if after != before:
        sys.exit(f"core tables changed: {before} -> {after}")

    q = lambda s: con.execute(s).fetchone()[0]  # noqa: E731
    fmt = lambda dct: "{" + ", ".join(f'"{k}": {dct[k]}' for k in sorted(dct)) + "}"  # noqa: E731
    tiers = dict(con.execute("""SELECT s.status_group, COUNT(*) FROM membership m
                                JOIN status_definition s ON s.status = m.membership_status GROUP BY 1""").fetchall())
    ev_cnt = dict(con.execute("SELECT evidence_level, COUNT(*) FROM v_counted GROUP BY 1").fetchall())
    meta = [
        ("version", RELEASE), ("release_date", RELEASE_DATE), ("database_release", RELEASE), ("schema_revision", SCHEMA),
        ("base_release", "1.6.2 (immutable; opened read-only and copied)"),
        ("changes", "Genome context and a supplementary tree; membership, function evidence, MR_RT_003, its placements "
                    "and record_clade unchanged. New: genome_occurrence (release records found in GTDB R232 species "
                    "representatives), species_rhodopsin_profile + v_prevalence_phylum (prevalence among high-quality "
                    "GTDB genomes), env_scan_parameter, MR_RT_004 supplementary reference tree with MR_CLD4 clades, "
                    "placements of release records (track supplementary_MR_RT_004, is_current 0), MR_CLD3<->MR_CLD4 "
                    "crosswalk and v_record_clade_mr_cld4. Correction: MR_RT_003 trimming mode recorded as kpic-smart-gap."),
        ("canonical_tree", "MR_RT_003 (record_clade, function evidence and all is_current = 1 placements)"),
        ("environmental_companion", "MicroRhodoDB-Env v0.1.0 holds the GTDB R232 sequences that are not in MicroRhodoDB"),
        ("n_protein_records", q("SELECT COUNT(*) FROM membership")),
        ("n_counted_records", q("SELECT COUNT(*) FROM v_counted")),
        ("membership_tier_counts_all", fmt(tiers)), ("evidence_level_counts_counted", fmt(ev_cnt)),
        ("n_genome_occurrence", q("SELECT COUNT(*) FROM genome_occurrence")),
        ("n_mrdb_acc_with_gtdb_genome", q("SELECT COUNT(DISTINCT mrdb_acc) FROM genome_occurrence")),
        ("n_species_profiled", q("SELECT COUNT(*) FROM species_rhodopsin_profile")),
        ("license", "CC BY 4.0 (data); MIT (code); GTDB-derived tables CC BY-SA 4.0"),
    ]
    con.executemany("INSERT INTO release_metadata (release, key, value) VALUES (?, ?, ?)",
                    [(RELEASE, k, str(v)) for k, v in meta])
    con.commit()
    con.close()

    ddict.build(tmp, a.tdefs, a.cdefs, a.dict_tsv)
    con = sqlite3.connect(tmp)
    con.execute("UPDATE data_dictionary SET release = ?", (RELEASE,))
    con.commit()
    dd = pd.read_sql("SELECT * FROM data_dictionary ORDER BY object_name, ordinal", con)
    dd.to_csv(a.dict_tsv, sep="\t", index=False)
    ic = con.execute("PRAGMA integrity_check").fetchone()[0]
    fk = con.execute("PRAGMA foreign_key_check").fetchall()
    con.execute("VACUUM")
    con.close()
    if ic != "ok" or fk:
        sys.exit(f"integrity {ic}; foreign-key violations {len(fk)}")
    os.replace(tmp, a.out_db)
    log(f"data_dictionary {len(dd)} rows; integrity ok; foreign keys ok")
    log(f"v1.7.0 database {a.out_db} sha256 {sha256(a.out_db)}")
    with open(a.log, "w") as f:
        f.write(f"MicroRhodoDB v{RELEASE} build log ({RELEASE_DATE})\n" + "\n".join(log_lines) + "\n")


if __name__ == "__main__":
    main()
