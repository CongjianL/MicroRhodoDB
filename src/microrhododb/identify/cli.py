"""mrdb-identify: identify protein queries against a frozen MicroRhodoDB release.

  mrdb-identify queries.faa -o verdicts.tsv [--json verdicts.json] [--release releases/v1.7.0] [--db path.sqlite] [--threads 4]

One row per query: detection (gated 0.70 threshold), classification on MR_RT_003 (MR_CLD3 clade/subclade under the
record rule), function hint (a hypothesis from the nearest E1 record in the clade with the same helix-C motif, never
an evidence level) and identical release records. Needs the pinned tools (workflow/envs) and a repository checkout.
"""
import argparse
from collections import Counter

from .run import DEFAULT_RELEASE, run_identification
from .table import write_json, write_tsv


def build_parser():
    ap = argparse.ArgumentParser(prog="mrdb-identify", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("query")
    ap.add_argument("-o", "--out", default="mrdb_identify.tsv")
    ap.add_argument("--json", default=None, help="also write the verdict file the website's #/identify page reads")
    ap.add_argument("--release", default=str(DEFAULT_RELEASE), help="release directory with the scorer files")
    ap.add_argument("--db", default=None, help="release database (default: MRDB_DB, else the one in --release/db)")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--workdir", default=None)
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    res = run_identification(a.query, db_path=a.db, release_dir=a.release, workdir=a.workdir, threads=a.threads)
    write_tsv(res.verdicts, a.out)
    print(f"{len(res.verdicts)} queries -> {a.out}")
    if a.json:
        write_json(res.verdicts, res.db, a.json)
        print(f"verdict file -> {a.json}")
    for k, n in sorted(Counter(v.detection for v in res.verdicts).items()):
        print(f"  {k}: {n}")


if __name__ == "__main__":
    main()
