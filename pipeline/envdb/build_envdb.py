#!/usr/bin/env python3
"""Build MicroRhodoDB-Env, the environmental companion database of MicroRhodoDB.

MicroRhodoDB-Env holds rhodopsin-family sequences found by scanning genome collections outside UniProtKB (v0.1.0:
GTDB R232 species representatives). It never changes MicroRhodoDB: records are linked to it only by exact
sequence identity (SHA-256 of the upper-cased sequence without '*').

Inputs: envpkg/<source>/ (checksummed by SHA256SUMS; produced by pipeline/env_scan/make_envpkg.py) and the
MicroRhodoDB release the scan was scored against (read-only, checksum verified).

Tables
  env_sequence       one row per unique sequence, accession MRDBE####### (assigned in SHA-256 order; later
                     versions keep existing accessions and append); frozen-scorer output; env_status;
                     MR_RT_003 placement (primary model + LG sensitivity); MR_HT_001 placement for heliorhodopsins;
                     link to the identical MicroRhodoDB record, if any
  env_protein        one row per source protein: genome, contig coordinates, Prodigal partial flag
  env_genome         one row per scanned genome (all species representatives, with or without hits): taxonomy,
                     genome type, CheckM2, high-quality flag, habitat keyword, rhodopsin counts
  scan_parameter     search, thresholds and software of the scan
  release_metadata   version, sources, base release, counts
  data_dictionary    every column of every table and view
Views: v_env_typeI (env_status typeI_*), v_env_heliorhodopsin, v_env_prevalence_phylum.

env_status: for sequences already in MicroRhodoDB, 'in_microrhododb' (see mrdb_status); otherwise from the frozen
scorer: typeI_member_like (membership score >= 0.86 and gates), typeI_candidate_like (0.70-0.86),
heliorhodopsin_like, boundary_or_unresolved_like, below_threshold, not_rhodopsin.

Usage: build_envdb.py --envpkg envpkg/gtdb_r232 --mrdb releases/v1.6.2/db/microrhododb_v1.6.2.sqlite
                      --version 0.1.0 --date 2026-11-28 --out releases_env/v0.1.0/db/microrhododb_env_v0.1.0.sqlite
"""
import argparse
import hashlib
import os
import sqlite3
import sys

import pandas as pd

MRDB_SHA256 = {"1.6.2": None}   # filled from releases/<v>/SHA256SUMS at run time
STATUS = {"member_like": "typeI_member_like", "candidate_like": "typeI_candidate_like",
          "heliorhodopsin_like": "heliorhodopsin_like", "boundary_or_unresolved_like": "boundary_or_unresolved_like",
          "below_threshold": "below_threshold", "not_rhodopsin": "not_rhodopsin"}


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def verify_envpkg(d):
    for line in open(f"{d}/SHA256SUMS"):
        want, name = line.split()
        if sha256(f"{d}/{name}") != want:
            sys.exit(f"envpkg checksum mismatch: {name}")


def main():
    ap = argparse.ArgumentParser()
    for a in ("--envpkg", "--mrdb", "--version", "--date", "--out", "--dictionary", "--previous"):
        ap.add_argument(a, required=a not in ("--dictionary", "--previous"))
    a = ap.parse_args()
    for pkg in a.envpkg.split(","):
        verify_envpkg(pkg)
    rel_dir = os.path.dirname(os.path.dirname(os.path.abspath(a.mrdb)))
    sums = dict(reversed(l.split()) for l in open(f"{rel_dir}/SHA256SUMS") if l.strip())
    key = next(k for k in sums if k.endswith(os.path.basename(a.mrdb)))
    if sha256(a.mrdb) != sums[key]:
        sys.exit("MicroRhodoDB release checksum mismatch")
    mcon = sqlite3.connect(f"file:{a.mrdb}?mode=ro", uri=True)
    mrdb_version = mcon.execute("select value from release_metadata where key='version' "
                                "order by release desc limit 1").fetchone()[0]
    vm = pd.read_sql("select mrdb_acc, membership_status, clade_id, func_class, evidence_level from v_master", mcon) \
           .drop_duplicates("mrdb_acc")

    seqs, prots, profs, pars = [], [], [], []
    for pkg in a.envpkg.split(","):
        rd = lambda n: pd.read_csv(f"{pkg}/{n}", sep="\t", dtype=str, keep_default_na=False)  # noqa: E731
        s, p, g, r = rd("sequences.tsv.gz"), rd("proteins.tsv.gz"), rd("species_rhodopsin_profile.tsv.gz"), \
            rd("scan_parameters.tsv")
        # GTDB R232 package (v0.1.0 layout): GTDB column names, CheckM2 quality, one collection
        p = p.rename(columns={"gtdb_protein": "source_protein", "gtdb_genome": "genome"})
        g = g.rename(columns={"gtdb_genome": "genome", "checkm2_completeness": "completeness",
                              "checkm2_contamination": "contamination"})
        if "source_collection" not in p.columns:
            p.insert(1, "source_collection", "GTDB R232")
            g.insert(1, "source_collection", "GTDB R232")
            g["quality_tool"] = "CheckM2 (GTDB R232 metadata)"
            r.insert(0, "source_collection", "GTDB R232")
        seqs.append(s); prots.append(p); profs.append(g); pars.append(r)
    # one row per sequence; a sequence found in several packages keeps the row of the first package listed
    seq = pd.concat(seqs, ignore_index=True)
    rep = seq[seq.seq_sha256.duplicated(keep=False)].drop(columns=["n_proteins"]).drop_duplicates()
    if rep.seq_sha256.duplicated().any():
        sys.exit(f"{int(rep.seq_sha256.duplicated().sum())} sequences differ between packages")
    seq = seq.drop_duplicates("seq_sha256", keep="first")
    prot = pd.concat(prots, ignore_index=True)
    prof = pd.concat(profs, ignore_index=True)
    par = pd.concat(pars, ignore_index=True)
    if prot.source_protein.duplicated().any() or prof.genome.duplicated().any():
        sys.exit("protein or genome identifiers repeat across packages")
    seq["n_proteins"] = seq.seq_sha256.map(prot.groupby("seq_sha256").size()).fillna(0).astype(int).astype(str)
    seq["collections"] = seq.seq_sha256.map(prot.groupby("seq_sha256").source_collection.agg(
        lambda x: ";".join(sorted(set(x)))))

    # accessions: keep those of the previous release, append new sequences in SHA-256 order
    prev = {}
    if a.previous:
        pc = sqlite3.connect(f"file:{a.previous}?mode=ro", uri=True)
        prev = dict(pc.execute("SELECT seq_sha256, env_acc FROM env_sequence"))
        pc.close()
        if set(prev) - set(seq.seq_sha256):
            sys.exit(f"{len(set(prev) - set(seq.seq_sha256))} sequences of the previous release are missing")
    seq = seq.sort_values("seq_sha256").reset_index(drop=True)
    nxt = max([int(v[5:]) for v in prev.values()], default=0)
    accs = []
    for h in seq.seq_sha256:
        if h in prev:
            accs.append(prev[h])
        else:
            nxt += 1
            accs.append(f"MRDBE{nxt:07d}")
    seq.insert(0, "env_acc", accs)
    seq = seq.merge(vm.rename(columns={"mrdb_acc": "release_mrdb_acc", "membership_status": "mrdb_status",
                                       "clade_id": "mrdb_clade_id", "func_class": "mrdb_func_class",
                                       "evidence_level": "mrdb_evidence_level"}),
                    on="release_mrdb_acc", how="left")
    inrel = seq.release_mrdb_acc.ne("")
    seq["env_status"] = seq.provisional_status.map(STATUS)
    seq.loc[inrel, "env_status"] = "in_microrhododb"
    if seq.env_status.isna().any():
        sys.exit(f"{int(seq.env_status.isna().sum())} sequences without a status: "
                 f"{seq.loc[seq.env_status.isna(), 'provisional_status'].unique()[:5]}")
    seq["length"] = seq.sequence.str.len()
    seq = seq.drop(columns=["seq_id"], errors="ignore").rename(columns={"env_seq_id": "scan_seq_id"})
    seq.columns = [c.replace("_run1", "_primary") for c in seq.columns]   # run1 = primary model Q.pfam+F+R9
    acc = dict(zip(seq.seq_sha256, seq.env_acc))
    prot["env_acc"] = prot.seq_sha256.map(acc)
    if prot.env_acc.isna().any():
        sys.exit("proteins without a sequence row")
    prot = prot.drop(columns=["env_seq_id"], errors="ignore")

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    tmp = a.out + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    con = sqlite3.connect(tmp)
    ints = {"length", "start", "end", "gene_num", "contig_n_genes", "edge_dist", "is_high_quality", "n_typeI",
            "n_helio", "n_other"}
    ints |= {"n_proteins"}
    num = {"membership_score", "pf01036_bits", "hmm_cov", "nn_identity", "completeness",
           "contamination", "novel_family_evalue"} | {c for c in seq.columns if c.endswith("_clade_lwr")}

    def put(df, name, pk):
        df = df.replace("", None)
        for c in df.columns:
            if c in ints:
                df[c] = pd.to_numeric(df[c]).astype("Int64")
            elif c in num:
                df[c] = pd.to_numeric(df[c])
        typ = lambda c: "INTEGER" if c in ints else ("REAL" if c in num else "TEXT")  # noqa: E731
        cols = ", ".join(f'"{c}" {typ(c)}' + (" PRIMARY KEY" if c == pk else "") for c in df.columns)
        con.execute(f'CREATE TABLE "{name}" ({cols})')
        df.to_sql(name, con, if_exists="append", index=False)

    put(seq, "env_sequence", "env_acc")
    put(prot, "env_protein", "source_protein")
    put(prof, "env_genome", "genome")
    put(par, "scan_parameter", None)
    con.execute("CREATE INDEX ix_protein_acc ON env_protein(env_acc)")
    con.execute("CREATE INDEX ix_protein_genome ON env_protein(genome)")
    con.execute("CREATE INDEX ix_seq_mrdb ON env_sequence(release_mrdb_acc)")
    con.execute("CREATE VIEW v_env_typeI AS SELECT * FROM env_sequence WHERE env_status LIKE 'typeI_%' "
                "OR (env_status = 'in_microrhododb' AND mrdb_status LIKE 'typeI_%')")
    con.execute("CREATE VIEW v_env_heliorhodopsin AS SELECT * FROM env_sequence WHERE env_status = 'heliorhodopsin_like' "
                "OR (env_status = 'in_microrhododb' AND mrdb_status = 'heliorhodopsin')")
    con.execute("""CREATE VIEW v_env_prevalence_phylum AS
        SELECT source_collection, gtdb_domain, gtdb_phylum, COUNT(*) AS n_genomes,
               SUM(is_high_quality) AS n_high_quality,
               SUM(is_high_quality AND n_typeI > 0) AS n_hq_with_typeI,
               SUM(is_high_quality AND n_helio > 0) AS n_hq_with_helio,
               ROUND(1.0 * SUM(is_high_quality AND n_typeI > 0) / NULLIF(SUM(is_high_quality), 0), 4) AS frac_hq_with_typeI,
               ROUND(1.0 * SUM(is_high_quality AND n_helio > 0) / NULLIF(SUM(is_high_quality), 0), 4) AS frac_hq_with_helio
        FROM env_genome GROUP BY 1, 2, 3""")

    st = dict(con.execute("select env_status, count(*) from env_sequence group by 1").fetchall())
    meta = [("name", "MicroRhodoDB-Env"), ("version", a.version), ("release_date", a.date),
            ("description", "Environmental companion database of MicroRhodoDB: rhodopsin-family sequences from genome "
                            "collections outside UniProtKB, scored with the frozen MicroRhodoDB scorer. Not part of "
                            "MicroRhodoDB membership or counts."),
            ("sources", "; ".join(f"{c} ({n} genomes)" for c, n in prof.groupby("source_collection").size().items())),
            ("scored_against", f"MicroRhodoDB {mrdb_version} ({os.path.basename(a.mrdb)}, sha256 {sums[key]})"),
            ("envpkg_sha256sums", " | ".join(
                f"{os.path.basename(p.rstrip('/'))}: " + open(f"{p}/SHA256SUMS").read().replace("\n", "; ").strip("; ")
                for p in a.envpkg.split(","))),
            ("n_sequences", len(seq)), ("n_proteins", len(prot)), ("n_genomes", len(prof)),
            ("env_status_counts", "{" + ", ".join(f'"{k}": {v}' for k, v in sorted(st.items())) + "}"),
            ("accession_rule", "MRDBE + 7 digits, assigned in SHA-256 order of the sequence in v0.1.0; later versions keep "
                               "existing accessions and append new ones in SHA-256 order"
                               + (f" (previous release: {os.path.basename(a.previous)})" if a.previous else "")),
            ("license", "CC BY 4.0 (data); MIT (code); GTDB data CC BY-SA 4.0; MGnify data CC BY 4.0")]
    con.execute("CREATE TABLE release_metadata (key TEXT PRIMARY KEY, value TEXT)")
    con.executemany("INSERT INTO release_metadata VALUES (?, ?)", [(k, str(v)) for k, v in meta])
    con.commit()
    con.close()
    if a.dictionary:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "v160"))
        import data_dictionary_v160 as ddict
        tdefs, cdefs = a.dictionary.split(",")
        ddict.build(tmp, tdefs, cdefs, a.out.replace(".sqlite", "_data_dictionary.tsv"))
        c2 = sqlite3.connect(tmp)
        c2.execute("UPDATE data_dictionary SET release = ?", (a.version,))
        c2.commit(); c2.close()
    c2 = sqlite3.connect(tmp)
    ic = c2.execute("PRAGMA integrity_check").fetchone()[0]
    c2.execute("VACUUM"); c2.close()
    if ic != "ok":
        sys.exit(f"integrity {ic}")
    os.replace(tmp, a.out)
    print(f"MicroRhodoDB-Env {a.version}: {len(seq)} sequences, {len(prot)} proteins, {len(prof)} genomes; "
          f"status {st}; sha256 {sha256(a.out)}")


if __name__ == "__main__":
    main()
