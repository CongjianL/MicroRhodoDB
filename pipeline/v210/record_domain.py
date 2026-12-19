#!/usr/bin/env python3
"""record_domain: every rhodopsin domain of every record, for the next release (v2.1.0).

Up to v2.0.1 a release stores no domain coordinates, and every domain-based step keeps only the best-scoring HMMER hit
of a record. That cuts short domains HMMER reports in pieces (52 records in v2.0.1, five of them MR_RT_003 tips) and
drops the second domain of tandem proteins (MRDB001935, MRDB003333). This step scans each record with PF01036 and
PF18761, merges the pieces of each domain (tools/rhodopsin_domains.py) and records each domain with its coordinates,
model coverage and the residue at the retinal Schiff-base site (match state 210 of PF01036, 230 of PF18761).

    record_domain.py --db BUILD.sqlite --hmm-dir refpkg/MR_RT_003/hmm            add the table to a build copy
    record_domain.py --db RELEASE.sqlite --hmm-dir ... --report OUT_DIR          compare with a release, read-only

Writing refuses a database whose release_metadata names a published release, or names none; it is meant for the
next release's build copy, after the build has set its version. --report opens the database read-only and
writes review tables (see report()).
"""
import argparse
import csv
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "pipeline" / "v140"))
import rhodopsin_domains as rd  # noqa: E402

HMM_FILES = {"PF01036": "PF01036.25.hmm", "PF18761": "PF18761.8.hmm"}
PUBLISHED = {"1.7.0", "2.0.0", "2.0.1"}

DDL = """
CREATE TABLE record_domain (
    mrdb_acc TEXT NOT NULL REFERENCES record, domain_index INTEGER NOT NULL CHECK (domain_index >= 1),
    model TEXT NOT NULL CHECK (model IN ('PF01036', 'PF18761')),
    env_from INTEGER NOT NULL, env_to INTEGER NOT NULL, hmm_from INTEGER NOT NULL, hmm_to INTEGER NOT NULL,
    hmm_cov REAL NOT NULL, bits REAL NOT NULL, best_i_evalue REAL NOT NULL,
    n_pieces INTEGER NOT NULL CHECK (n_pieces >= 1), is_primary INTEGER NOT NULL CHECK (is_primary IN (0, 1)),
    retinal_site_residue TEXT, retinal_site_position INTEGER,
    PRIMARY KEY (mrdb_acc, domain_index), CHECK (env_from <= env_to)
) STRICT
"""
COLUMNS = ("mrdb_acc", "domain_index", "model", "env_from", "env_to", "hmm_from", "hmm_to", "hmm_cov", "bits",
           "best_i_evalue", "n_pieces", "is_primary", "retinal_site_residue", "retinal_site_position")


def write_fasta(path, seqs):
    with open(path, "w") as f:
        for k, s in seqs.items():
            f.write(f">{k}\n{s}\n")


def domain_rows(seqs, hmm_dir, threads=4, workdir=None):
    """record_domain rows for {mrdb_acc: sequence}, ordered by accession and domain."""
    hmms = {m: Path(hmm_dir) / f for m, f in HMM_FILES.items()}
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        fasta = Path(tmp) / "records.faa"
        write_fasta(fasta, seqs)
        hits = rd.scan(fasta, hmms.values(), threads)
        domains = {acc: rd.logical_domains(hits.get(acc, [])) for acc in seqs}
        sites = rd.retinal_sites(seqs, domains, hmms, tmp)
    rows = []
    for acc in sorted(domains):
        best = rd.primary(domains[acc])
        for i, d in enumerate(domains[acc], 1):
            residue, position = sites[acc, i]
            rows.append(dict(mrdb_acc=acc, domain_index=i, model=d.model, env_from=d.env_from, env_to=d.env_to,
                             hmm_from=d.hmm_from, hmm_to=d.hmm_to, hmm_cov=d.hmm_cov, bits=d.bits,
                             best_i_evalue=d.i_evalue, n_pieces=d.n_pieces, is_primary=int(d is best),
                             retinal_site_residue=residue, retinal_site_position=position))
    return rows


def releases_of(con):
    """Every version a database's release_metadata names (v1 layouts keep the versions they descend from)."""
    try:
        return {str(v) for (v,) in con.execute("SELECT value FROM release_metadata WHERE key = 'version'")}
    except sqlite3.OperationalError:
        return set()


def add_table(con, rows):
    """Create record_domain in an open build database and fill it."""
    con.execute(DDL)
    con.executemany(f"INSERT INTO record_domain VALUES ({', '.join('?' * len(COLUMNS))})",
                    [tuple(r[c] for c in COLUMNS) for r in rows])


def write_tsv(path, rows, columns):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, columns, delimiter="\t", extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def report(con, rows, out_dir):
    """Review tables for a release (no changes are made):

    record_domain.tsv     every domain (the table the next release adds)
    multi_domain.tsv      records with more than one domain, and whether a non-primary domain has the retinal lysine
                          the primary domain lacks (MRDB001935)
    merged_domain.tsv     records whose primary domain HMMER reports in pieces, so the v1.5 trim kept only one piece,
                          and whether the record is a tip of a release tree (MR_RT_003, MR_RT_004)
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    write_tsv(out / "record_domain.tsv", rows, COLUMNS)
    meta = {r[0]: r[1:] for r in con.execute(
        "SELECT r.mrdb_acc, r.length, m.membership_status, q.has_retinal_lysine, m.retinal_site_residue "
        "FROM record r JOIN membership m USING (mrdb_acc) JOIN record_qc q USING (mrdb_acc)")}
    tips = {r[0] for r in con.execute(
        "SELECT DISTINCT e.mrdb_acc FROM tree_node n JOIN source_entry e ON e.source_acc = n.tip_accession")}
    by_acc = {}
    for r in rows:
        by_acc.setdefault(r["mrdb_acc"], []).append(r)
    multi, merged = [], []
    for acc, ds in by_acc.items():
        length, status, lysine, site = meta[acc]
        primary = next(d for d in ds if d["is_primary"])
        common = dict(mrdb_acc=acc, length=length, membership_status=status, record_has_retinal_lysine=lysine,
                      record_retinal_site_residue=site, is_reference_tip=int(acc in tips))
        if len(ds) > 1:
            other_k = [d for d in ds if not d["is_primary"] and d["retinal_site_residue"] == "K"]
            multi.append(dict(common, n_domains=len(ds),
                              domains="; ".join(f"{d['model']} {d['env_from']}-{d['env_to']} cov={d['hmm_cov']} "
                                                f"bits={d['bits']} site={d['retinal_site_residue'] or '-'}"
                                                for d in ds),
                              lysine_only_outside_primary=int(primary["retinal_site_residue"] != "K"
                                                              and bool(other_k))))
        if primary["n_pieces"] > 1:
            merged.append(dict(common, primary=f"{primary['model']} {primary['env_from']}-{primary['env_to']}",
                               hmm_cov=primary["hmm_cov"], n_pieces=primary["n_pieces"]))
    write_tsv(out / "multi_domain.tsv", multi, ["mrdb_acc", "length", "membership_status", "n_domains", "domains",
                                                "lysine_only_outside_primary", "record_has_retinal_lysine",
                                                "record_retinal_site_residue", "is_reference_tip"])
    write_tsv(out / "merged_domain.tsv", merged, ["mrdb_acc", "length", "membership_status", "primary", "hmm_cov",
                                                  "n_pieces", "is_reference_tip"])
    return dict(records=len(by_acc), domains=len(rows), multi_domain=len(multi), merged_primary=len(merged),
                reference_tips_merged=sum(r["is_reference_tip"] for r in merged))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", required=True, type=Path)
    p.add_argument("--hmm-dir", required=True, type=Path)
    p.add_argument("--report", type=Path, help="write review tables here instead of changing the database")
    p.add_argument("--threads", type=int, default=4)
    a = p.parse_args(argv)
    uri = f"file:{a.db}?mode=ro" if a.report else str(a.db)
    with closing(sqlite3.connect(uri, uri=bool(a.report))) as con:
        releases = releases_of(con)
        if not a.report and (not releases or releases & PUBLISHED):
            named = ", ".join(sorted(releases & PUBLISHED)) or "none"
            sys.exit(f"{a.db}: release_metadata names published release(s) {named}; add record_domain to a build "
                     f"copy of the next release after setting its version, or pass --report")
        seqs = dict(con.execute("SELECT mrdb_acc, sequence FROM record"))
        rows = domain_rows(seqs, a.hmm_dir, a.threads)
        if a.report:
            print(report(con, rows, a.report))
        else:
            with con:
                add_table(con, rows)
            print(f"record_domain: {len(rows):,} domains for {len(seqs):,} records")


if __name__ == "__main__":
    main()
