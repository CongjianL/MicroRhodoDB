#!/usr/bin/env python3
"""Trim each sequence to its rhodopsin domain (+/- flank) before MSA, keeping every piece of the domain.

Replaces pipeline/v150/domain_trim.py for trees built from v2.1.0 on. The v1.5 trim keeps the single best-scoring
hit, which cuts short a domain HMMER reports in pieces (five MR_RT_003/MR_RT_004 tips lost 18-40% of their domain) and
drops the second domain of a tandem protein. Here the pieces are merged first (tools/rhodopsin_domains.py):

    default         one sequence per input: its primary (best-scoring) domain, under the input ID
    --all-domains   one sequence per domain; a protein with several domains gets IDs <id>#d1, <id>#d2, ...

Sequences without a domain are kept full-length and reported, as before. pipeline/v150/domain_trim.py stays unchanged:
it is how MR_RT_003 and MR_RT_004 were built, and identification against those trees still uses it.

Usage: domain_trim_v210.py in.faa PF01036.hmm PF18761.hmm out.faa out_coords.tsv [flank] [--all-domains]
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import rhodopsin_domains as rd  # noqa: E402

COLUMNS = ("acc", "out_id", "domain_index", "n_domains", "is_primary", "length", "hmm", "bits", "hmm_cov",
           "n_pieces", "env_from", "env_to", "trim_start", "trim_end")


def read_fasta(path):
    seqs, acc = {}, None
    for line in open(path):
        if line.startswith(">"):
            acc = line[1:].split()[0]
            seqs[acc] = []
        elif acc:
            seqs[acc].append(line.strip())
    return {k: "".join(v) for k, v in seqs.items()}


def trim(fasta, hmms, out_fasta, coords, flank=15, *, all_domains=False, threads=8, search_space=rd.SEARCH_SPACE):
    seqs = read_fasta(fasta)
    hits = rd.scan(fasta, hmms, threads, search_space=search_space)
    rows = []
    with open(out_fasta, "w") as out:
        for acc, seq in seqs.items():
            domains = rd.logical_domains(hits.get(acc, []))
            best = rd.primary(domains)
            chosen = list(enumerate(domains, 1)) if all_domains else [(domains.index(best) + 1, best)] if best else []
            if not chosen:
                rows.append(dict(acc=acc, out_id=acc, domain_index=0, n_domains=0, is_primary=0, length=len(seq),
                                 hmm="none", trim_start=1, trim_end=len(seq)))
                out.write(f">{acc}\n{seq}\n")
                continue
            for i, d in chosen:
                out_id = f"{acc}#d{i}" if all_domains and len(domains) > 1 else acc
                part, start = rd.segment(seq, d, flank)
                rows.append(dict(acc=acc, out_id=out_id, domain_index=i, n_domains=len(domains),
                                 is_primary=int(d is best), length=len(seq), hmm=d.model, bits=d.bits,
                                 hmm_cov=d.hmm_cov, n_pieces=d.n_pieces, env_from=d.env_from, env_to=d.env_to,
                                 trim_start=start, trim_end=start + len(part) - 1))
                out.write(f">{out_id}\n{part}\n")
    with open(coords, "w", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return rows


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    all_domains = "--all-domains" in args
    args = [a for a in args if a != "--all-domains"]
    if len(args) not in (5, 6):
        sys.exit(__doc__)
    faa, h1, h2, out, coords = args[:5]
    rows = trim(faa, (h1, h2), out, coords, int(args[5]) if len(args) > 5 else 15, all_domains=all_domains)
    lengths = sorted(r["trim_end"] - r["trim_start"] + 1 for r in rows)
    print("sequences", len(rows), "no_hit", sum(r["hmm"] == "none" for r in rows),
          "merged", sum(r.get("n_pieces", 0) > 1 for r in rows), "multi_domain_inputs",
          len({r["acc"] for r in rows if r["n_domains"] > 1}), "trimmed_len_median", lengths[len(lengths) // 2],
          "max", lengths[-1])


if __name__ == "__main__":
    main()
