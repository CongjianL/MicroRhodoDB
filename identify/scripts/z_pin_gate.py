"""Compare the fixed search-space gate with the release batches and one-protein inputs."""
import argparse
import csv
import json
import math
import random
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from mrdb_identify.bundle import connect_ro
from mrdb_identify.rules import DETECTION_THRESHOLD, MEMBER_SCORE, Evidence, detection
from mrdb_identify.run import query_id, resolve, run_identification, write_fasta
from mrdb_identify.scoring import SEARCH_SPACE, compute


CORE, EXTENSION = "UniProtKB_2026_02", "UniProtKB_2026_03"
BATCH_SIZES = {CORE: 5361, EXTENSION: 105}
SAMPLE_SEED = 5466
CORE_SAMPLE_SIZE = 200
SCORE_SCALE = 10_000
FIELDS = (
    "source_acc", "source_release", "changes", "pinned_detection", "unpinned_detection", "single_detection",
    "release_detection", "release_membership_status", "pinned_verdict", "unpinned_verdict",
    "pinned_score_class", "unpinned_score_class", "single_score_class", "release_score_class",
    "pinned_score", "unpinned_score", "single_score", "release_score",
    "pinned_minus_unpinned", "pinned_minus_single", "pinned_minus_release", "unpinned_minus_release",
)


@dataclass(frozen=True)
class Call:
    detection: str
    score: float
    score_class: str
    verdict: tuple | None = None


def release_detection(row):
    """Project the stored family, domain coverage and score onto the four detection outcomes."""
    if row["membership_status"] == "heliorhodopsin":
        return "heliorhodopsin"
    if not row["hmm_cov"]:
        return "not_a_rhodopsin"
    if row["membership_score"] >= DETECTION_THRESHOLD:
        return "type_I_rhodopsin"
    return "rhodopsin_like_not_type_I"


def batch_calls(bundle, base, rows, threads, space):
    fasta = base.with_suffix(".faa")
    write_fasta(fasta, {r["source_acc"]: r["sequence"] for r in rows})
    result = run_identification(fasta, bundle=bundle, workdir=base, threads=threads,
                                nearest=None, tm_mode="none", _search_space=space,
                                progress=lambda stage, *_: print(stage, flush=True))
    score_classes = result.scores.set_index("source_acc").membership_category
    return {
        v.query: Call(v.detection, v.membership_score, score_classes.at[v.query],
                      (v.detection, v.classification, v.clade_id, v.subclade_id, v.placement_flag, v.function_hint))
        for v in result.verdicts
    }


def singleton_calls(bundle, base, rows):
    """Execute the detection scorer separately on each one-protein FASTA, with automatic Z."""
    scorer = bundle.scorer
    args = (scorer / "seeds.faa", scorer / "seed_meta.tsv",
            scorer / "PF01036.25.hmm", scorer / "PF18761.8.hmm", base)
    fasta = base.with_suffix(".faa")
    out = {}
    for rec in rows:
        acc = rec["source_acc"]
        write_fasta(fasta, {query_id(0): rec["sequence"]})
        score = compute(fasta, *args, search_space=None).iloc[0]
        value = 0.0 if math.isnan(score.membership_score) else float(score.membership_score)
        evidence = Evidence(acc, value, bool(score.gate_has_domain), bool(score.is_helio_primary),
                            bool(score.gate_positive_typeI_margin))
        out[acc] = Call(detection(evidence), value, score.membership_category)
    return out


def score_units(value):
    """Integer units of the four-decimal precision used by the stored membership score."""
    return round(value * SCORE_SCALE)


def delta(left, right):
    return (score_units(left) - score_units(right)) / SCORE_SCALE


def class_changed(left, right):
    return (left.score_class != right.score_class or
            (left.score >= MEMBER_SCORE) != (right.score >= MEMBER_SCORE))


def compare(records, pinned, unpinned, singletons):
    for rec in records:
        acc = rec["source_acc"]
        pin, batch, single = pinned[acc], unpinned[acc], singletons.get(acc)
        db_score = rec["membership_score"]
        db_class = rec["score_category_v14"]
        # The release uses a separate high-confidence label when it also has a PDB cross-reference.
        db_equivalent = "high_confidence_type_I" if db_class == "confirmed_type_I" else db_class
        stored = Call(release_detection(rec), db_score, db_equivalent)
        deltas = {
            "pinned_minus_unpinned": delta(pin.score, batch.score),
            "pinned_minus_single": delta(pin.score, single.score) if single else None,
            "pinned_minus_release": delta(pin.score, db_score),
            "unpinned_minus_release": delta(batch.score, db_score),
        }
        comparisons = {
            "batch_detection": pin.detection != batch.detection,
            "batch_verdict": pin.verdict != batch.verdict,
            "batch_score_class": class_changed(pin, batch),
            "batch_score": deltas["pinned_minus_unpinned"],
            "single_detection": single and pin.detection != single.detection,
            "single_score_class": single and class_changed(pin, single),
            "single_score": deltas["pinned_minus_single"],
            "pinned_release_detection": pin.detection != stored.detection,
            "pinned_release_score_class": class_changed(pin, stored),
            "pinned_release_score": deltas["pinned_minus_release"],
            "unpinned_release_detection": batch.detection != stored.detection,
            "unpinned_release_score_class": class_changed(batch, stored),
            "unpinned_release_score": deltas["unpinned_minus_release"],
        }
        yield {
            "source_acc": acc, "source_release": rec["source_release"],
            "changes": ",".join(name for name, changed in comparisons.items() if changed),
            "pinned_detection": pin.detection, "unpinned_detection": batch.detection,
            "single_detection": single.detection if single else None, "release_detection": stored.detection,
            "release_membership_status": rec["membership_status"],
            "pinned_verdict": json.dumps(pin.verdict), "unpinned_verdict": json.dumps(batch.verdict),
            "pinned_score_class": pin.score_class, "unpinned_score_class": batch.score_class,
            "single_score_class": single.score_class if single else None, "release_score_class": db_class,
            "pinned_score": pin.score, "unpinned_score": batch.score, "single_score": single.score if single else None,
            "release_score": db_score, **deltas,
        }


def counts_row(label, rows, change, shift, *, verdict=False):
    counts = Counter(kind for row in rows for kind in row["changes"].split(",") if kind)
    verdict_count = str(counts[f"{change}_verdict"]) if verdict else "—"
    maximum = max((abs(row[shift]) for row in rows), default=0.0)
    return (f"| {label} | {len(rows):,} | {counts[f'{change}_detection']:,} | {verdict_count} | "
            f"{counts[f'{change}_score_class']:,} | {counts[f'{change}_score']:,} | {maximum:.4f} |")


def largest_shifts(rows, left, right, shift):
    largest = sorted((row for row in rows if row[shift]),
                     key=lambda row: (-abs(row[shift]), row["source_acc"]))[:20]
    if not largest:
        return ["All differences were zero at four decimal places."]
    lines = ["| Source accession | Source release | Run score | Comparison score | Difference |",
             "|---|---|---:|---:|---:|"]
    lines.extend(f"| {r['source_acc']} | {r['source_release']} | {r[left]:.4f} | "
                 f"{r[right]:.4f} | {r[shift]:+.4f} |" for r in largest)
    return lines


def write_report(rows, out):
    rows.sort(key=lambda row: row["source_acc"])
    changed = [row for row in rows if row["changes"]]
    out.mkdir(parents=True, exist_ok=True)
    with (out / "z-pin-gate.tsv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for row in changed:
            writer.writerow({k: f"{v:.4f}" if isinstance(v, float) else v for k, v in row.items()})

    batches = {source: [r for r in rows if r["source_release"] == source] for source in BATCH_SIZES}
    singletons = {source: [r for r in batch if r["single_score"] is not None] for source, batch in batches.items()}
    lines = [
        "# v1.7.0 fixed search-space gate",
        "",
        f"Rescored {len(rows):,} records in their original source batches. Joining `membership` to",
        "`sequence_source` by `source_acc` in the read-only v1.7.0 DB gives the split",
        "`UniProtKB_2026_02` (5,361 records) and `UniProtKB_2026_03` (105 records). Within each batch,",
        "`protein.rowid` order matches the original February membership TSV and the March `extension_delta`",
        "rows marked `new`. The original corpus scores were carried forward. The 105 extension records",
        "were scored separately. [Original membership TSV](../../releases/v1.0/tables/membership_assignments.tsv) ·",
        "[v1.4.0 build report](../../releases/v1.4.0/report_microrhododb_v1.4.0.md)",
        "",
        "The pinned and unpinned runs used the same two FASTAs. The pinned run fixed Z and domZ to 5,466.",
        "The unpinned run used automatic Z (5,361 or 105) and domZ. The singleton run used the same unpinned detection",
        f"scorer on one-protein FASTAs (Z = 1), for all {len(singletons[EXTENSION]):,} March records and",
        f"{len(singletons[CORE]):,} February records sampled without replacement from sorted accessions",
        f"with Python `random.Random({SAMPLE_SEED})`. Batch runs also compared classification and function hints.",
        "",
        "Stored-score comparisons use `membership.membership_score` at its four-decimal precision.",
        "The stored detection outcome is projected from the family label, nonzero domain coverage and 0.70 threshold.",
        "The database stores membership status and lacks the positive Type-I margin needed for an exact replay of the detection gate.",
        "Stored PDB-confirmed and high-confidence score classes are treated as equivalent. Score classes also track crossing 0.86.",
        "A verdict change covers detection, classification, clade, subclade, placement flag or function hint.",
        "",
        "| Comparison | Records | Detection changes | Verdict changes | Score-class changes | Nonzero score differences | Max absolute difference |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for source, batch in batches.items():
        if batch:
            lines.append(counts_row(f"Pinned vs unpinned batch ({source})", batch, "batch",
                                    "pinned_minus_unpinned", verdict=True))
    for source, single in singletons.items():
        if single:
            lines.append(counts_row(f"Pinned vs unpinned singletons ({source})", single, "single",
                                    "pinned_minus_single"))
    lines.extend((
        counts_row("Pinned vs release DB", rows, "pinned_release", "pinned_minus_release"),
        counts_row("Unpinned release batches vs release DB", rows, "unpinned_release", "unpinned_minus_release"),
        "",
        f"The [TSV](z-pin-gate.tsv) lists all {len(changed):,} records with a difference in any comparison.",
    ))
    for title, left, right, shift in (
        ("pinned vs unpinned release batches", "pinned_score", "unpinned_score", "pinned_minus_unpinned"),
        ("pinned vs unpinned singletons", "pinned_score", "single_score", "pinned_minus_single"),
        ("pinned vs release DB", "pinned_score", "release_score", "pinned_minus_release"),
        ("unpinned release batches vs release DB", "unpinned_score", "release_score", "unpinned_minus_release"),
    ):
        lines.extend(("", f"## Largest score differences, {title}", "",
                      *largest_shifts(rows, left, right, shift)))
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
    accessions = set(args.accession or ())
    with closing(connect_ro(bundle.db)) as con:
        con.row_factory = sqlite3.Row
        records = [r for r in con.execute(
            "select source_acc, s.source_release, p.sequence, m.membership_status, m.score_category_v14, "
            "m.membership_score, q.hmm_cov from membership m join protein p using(source_acc) "
            "left join sequence_source s using(source_acc) left join qc_feature q using(source_acc) order by p.rowid"
        ) if not accessions or r["source_acc"] in accessions]
    sizes = Counter(r["source_release"] for r in records)
    if (not accessions and sizes != BATCH_SIZES) or set(sizes) - set(BATCH_SIZES):
        parser.error(f"expected release batches {BATCH_SIZES}, found {dict(sizes)}")
    if accessions and len(records) != len(accessions):
        parser.error(f"expected {len(accessions)} records, found {len(records)}")
    if any(r["membership_score"] is None for r in records):
        parser.error("a record has no stored membership score")
    batches = {source: [r for r in records if r["source_release"] == source] for source in BATCH_SIZES}
    core = sorted(batches[CORE], key=lambda row: row["source_acc"])
    sampled = random.Random(SAMPLE_SEED).sample(core, min(CORE_SAMPLE_SIZE, len(core))) + batches[EXTENSION]

    pinned, unpinned = {}, {}
    with TemporaryDirectory(prefix="mrdb_z_gate_") as tmp:
        base = Path(tmp)
        for source, batch in batches.items():
            if not batch:
                continue
            for label, space, calls in (("unpinned", None, unpinned), ("pinned", SEARCH_SPACE, pinned)):
                print(f"Scoring {len(batch)} {source} records ({label})", flush=True)
                calls.update(batch_calls(bundle, base / f"{source}_{label}", batch, args.threads, space))
        print(f"Scoring {len(sampled)} singleton inputs (unpinned)", flush=True)
        singles = singleton_calls(bundle, base / "singleton", sampled)
        write_report(list(compare(records, pinned, unpinned, singles)), args.out)


if __name__ == "__main__":
    main()
