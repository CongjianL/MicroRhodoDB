"""Compare the pinned and unpinned v1.7.0 detection gate for owner review."""
import argparse
import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from mrdb_identify.bundle import connect_ro
from mrdb_identify.rules import DETECTION_THRESHOLD
from mrdb_identify.run import resolve, run_identification, write_fasta
from mrdb_identify.scoring import SEARCH_SPACE


CHANGE_TYPES = ("detection", "verdict", "score_class", "release_detection", "release_score_class")
FIELDS = (
    "source_acc", "changes", "unpinned_detection", "pinned_detection", "release_detection",
    "release_membership_status", "unpinned_verdict", "pinned_verdict", "unpinned_score_class",
    "pinned_score_class", "release_score_class", "unpinned_score", "pinned_score", "release_score",
)


def release_detection(row):
    """Project the stored family, domain coverage and score onto the four detection outcomes."""
    if row["membership_status"] == "heliorhodopsin":
        return "heliorhodopsin"
    if not row["hmm_cov"]:
        return "not_a_rhodopsin"
    if row["membership_score"] >= DETECTION_THRESHOLD:
        return "type_I_rhodopsin"
    return "rhodopsin_like_not_type_I"


def verdict_signature(v):
    return (v.detection, v.classification, v.clade_id, v.subclade_id, v.placement_flag, v.function_hint)


def score_class(value):
    # The release gives otherwise high-confidence records with PDB cross-references a separate label.
    return "high_confidence_type_I" if value == "confirmed_type_I" else value


def compare(records, unpinned, pinned):
    before = {v.query: v for v in unpinned.verdicts}
    after = {v.query: v for v in pinned.verdicts}
    before_class = unpinned.scores.set_index("source_acc").membership_category
    after_class = pinned.scores.set_index("source_acc").membership_category
    for rec in records:
        acc = rec["source_acc"]
        old, new = before[acc], after[acc]
        old_verdict, new_verdict = verdict_signature(old), verdict_signature(new)
        old_class, new_class, db_class = before_class.at[acc], after_class.at[acc], rec["score_category_v14"]
        stored = release_detection(rec)
        changes = [kind for kind, changed in zip(CHANGE_TYPES, (
            old.detection != new.detection,
            old_verdict != new_verdict,
            old_class != new_class or old.meets_member_score != new.meets_member_score,
            stored != new.detection,
            score_class(db_class) != new_class,
        )) if changed]
        yield dict(zip(FIELDS, (
            acc, ",".join(changes), old.detection, new.detection, stored, rec["membership_status"],
            json.dumps(old_verdict), json.dumps(new_verdict), old_class, new_class, db_class,
            old.membership_score, new.membership_score, rec["membership_score"],
        )))


def score_shift(row):
    return round(row["pinned_score"] - row["unpinned_score"], 4)


def write_report(rows, out):
    changed = [row for row in rows if row["changes"]]
    out.mkdir(parents=True, exist_ok=True)
    with (out / "z-pin-gate.tsv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(changed)
    largest = sorted((row for row in rows if score_shift(row)),
                     key=lambda row: (-abs(score_shift(row)), row["source_acc"]))[:20]
    lines = [
        "# v1.7.0 fixed search-space gate",
        "",
        f"Rescored {len(rows):,} records in a single FASTA with and without Z and domZ fixed at {SEARCH_SPACE:,}.",
        "The release was scored in batches of 5,361 and 105. Its DB stores a curated membership status,",
        "domain coverage, membership score and score category. The release detection column projects those",
        "fields onto the four outcomes using the stored heliorhodopsin label, nonzero coverage and the 0.70",
        "threshold. The DB lacks a separate four-way detection field and a stored positive Type-I margin.",
        "In the score-class comparison, a stored PDB-confirmed score class counts as high confidence.",
        "A verdict change means detection, classification, clade, subclade, placement flag or function hint changed.",
        "",
        "| Comparison | Records |",
        "|---|---:|",
    ]
    for kind in CHANGE_TYPES:
        lines.append(f"| {kind.replace('_', ' ')} | {sum(kind in row['changes'].split(',') for row in changed):,} |")
    lines += [
        f"| Unpinned vs release detection | {sum(r['unpinned_detection'] != r['release_detection'] for r in rows):,} |",
        f"| Any change in the TSV | {len(changed):,} |",
        f"| Nonzero score shifts, pinned vs unpinned | {sum(bool(score_shift(r)) for r in rows):,} |",
        "",
        "## Largest score shifts from the pin",
        "",
    ]
    if largest:
        lines.extend(("| Source accession | Unpinned | Pinned | Release DB | Pinned − unpinned |",
                      "|---|---:|---:|---:|---:|"))
    else:
        lines.append("All pinned and unpinned scores were identical at the reported precision.")
    for row in largest:
        lines.append(f"| {row['source_acc']} | {row['unpinned_score']:.4f} | {row['pinned_score']:.4f} | "
                     f"{row['release_score']:.4f} | {score_shift(row):+.4f} |")
    (out / "z-pin-gate.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default="v1.7.0")
    parser.add_argument("--db", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--accession", action="append", help="limit the report to these accessions for a test run")
    args = parser.parse_args(argv)
    bundle = resolve(args.release, args.db)
    with closing(connect_ro(bundle.db)) as con:
        con.row_factory = sqlite3.Row
        records = [r for r in con.execute(
            "select source_acc, p.sequence, m.membership_status, m.score_category_v14, m.membership_score, q.hmm_cov "
            "from membership m join protein p using(source_acc) left join qc_feature q using(source_acc) "
            "order by source_acc"
        ) if not args.accession or r["source_acc"] in args.accession]
    count = len(set(args.accession)) if args.accession else SEARCH_SPACE
    if len(records) != count:
        parser.error(f"expected {count} records, found {len(records)}")
    with TemporaryDirectory(prefix="mrdb_z_gate_") as tmp:
        base = Path(tmp)
        fasta = base / "release.faa"
        write_fasta(fasta, {r["source_acc"]: r["sequence"] for r in records})
        runs = []
        for name, space in (("unpinned", None), ("pinned", SEARCH_SPACE)):
            print(f"Scoring {len(records)} records ({name})", flush=True)
            runs.append(run_identification(fasta, bundle=bundle, workdir=base / name, threads=args.threads,
                                           nearest=None, tm_mode="none", _search_space=space,
                                           progress=lambda stage, *_: print(stage, flush=True)))
        write_report(list(compare(records, *runs)), args.out)


if __name__ == "__main__":
    main()
