"""Verdicts as flat TSV rows and JSON verdict documents (schema identify-verdict 1.2.0)."""
import csv
import os
from dataclasses import asdict, fields
from pathlib import Path

from .reference_sets import NearestRecord
from .rules import DETECTION_THRESHOLD, MEMBER_SCORE
from .version import __version__

VERDICT_COLUMNS = ["detection", "meets_member_score", "classification", "clade_id", "subclade_id", "placement_flag",
                   "function_hint", "hint_reference", "hint_identity", "hint_note", "identical_records"]
VERDICT_FIELDS = ["query", "membership_score", "novel_family_hit", "helixC_motif", "motif_class"] + VERDICT_COLUMNS
REPORT_FIELDS = ["domain_model", "domain_score", "domain_coverage", "retinal_lysine", "retinal_lysine_position",
                 "clade_lwr", "tm_helices", "tm_status", "tm_predictor", "tm_note"]
SCALAR_FIELDS = [c for c in VERDICT_FIELDS if c != "identical_records"] + REPORT_FIELDS
JSON_SCALAR_FIELDS = SCALAR_FIELDS + ["sequence_length", "domain_start", "domain_end"]
COLUMNS = VERDICT_FIELDS + ["nearest_record", "nearest_evidence_level", "nearest_identity"] + REPORT_FIELDS


def verdict_row(v):
    top = v.nearest_records[0] if v.nearest_records else None
    row = {c: getattr(v, c) for c in SCALAR_FIELDS}
    row["identical_records"] = ";".join(f"{r.mrdb_acc}:{r.source_acc}" for r in v.identical_records)
    row.update(nearest_record=top and top.mrdb_acc, nearest_evidence_level=top and top.evidence_level,
               nearest_identity=top and top.identity)
    return row


def write_tsv(verdicts, path, columns=COLUMNS):
    import pandas as pd
    frame = pd.DataFrame([verdict_row(v) for v in verdicts], columns=COLUMNS)
    for field in ("retinal_lysine_position", "tm_helices"):
        frame[field] = frame[field].astype("Int64")
    frame[columns].to_csv(path, sep="\t", index=False)


def nearest_table_path(path):
    path = Path(path)
    return path.with_name(path.stem + "_nearest.tsv")


def alignment_path(path):
    path = Path(path)
    return path.with_name(path.stem + "_alignment.faa")


def write_nearest_tsv(verdicts, path):
    with open(path, "w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, ["query", "rank", *(f.name for f in fields(NearestRecord))],
                                delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for v in verdicts:
            for rank, record in enumerate(v.nearest_records or (), start=1):
                row = asdict(record)
                row["source_accs"] = ";".join(record.source_accs)
                writer.writerow(dict(query=v.query, rank=rank, **row))


SCHEMA_VERSION = "1.2.0"   # web/src/data/schemas/identify-verdict.schema.json


def _git(repo):
    """(commit, dirty) of the repository checkout identification ran from; (None, None) when installed, so that a git
    repository the package happens to sit in (e.g. a project with a .venv) is never reported."""
    import subprocess
    if repo is None:
        return None, None
    try:
        commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True,
                                check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, check=True).stdout.strip() != ""
        return commit, dirty
    except (OSError, subprocess.CalledProcessError):
        return None, None


def verdict_document(verdicts, db, bundle=None, nearest_search=None, *, tools=None, tm_prediction=None,
                     alignment_faa=None, alignment_note=None):
    """The verdict file (schema identify-verdict 1.2.0) for verdicts made against the release database `db`, or
    against the identification bundle `bundle` (whose slim database is `db`). `database_sha256` always names the
    full release database, so a file made from a bundle and one made from a checkout of the same release agree."""
    from .bundle import dataset_release, sha256_file
    from .cli import check_tools
    from .run import CHECKOUT
    release = dataset_release(db)
    commit, dirty = _git(CHECKOUT)
    rows = []
    for v in verdicts:
        row = {k: getattr(v, k) for k in JSON_SCALAR_FIELDS}
        row["motif_positions"] = None if v.motif_positions is None else list(v.motif_positions)
        row["tm_segments"] = None if v.tm_segments is None else [list(segment) for segment in v.tm_segments]
        row["placement_branches"] = (None if v.placement_branches is None else
                                     [asdict(branch) for branch in v.placement_branches])
        row["identical_records"] = [asdict(r) for r in v.identical_records]
        row["nearest_records"] = (None if v.nearest_records is None else
                                  [{**asdict(r), "source_accs": list(r.source_accs)} for r in v.nearest_records])
        rows.append(row)
    if tm_prediction is None:
        predictor = next((row["tm_predictor"] for row in rows if row["tm_predictor"]), None)
        tm_prediction = dict(predictor=predictor, mode=os.getenv("MRDB_TM") or "auto", max_queries=None, max_length=None)
    return {"format": "microrhododb-identify-verdicts", "schema_version": SCHEMA_VERSION, "dataset_release": release,
            "database_sha256": bundle.source_db_sha256 if bundle else sha256_file(db),
            "bundle": bundle.provenance() if bundle else None,
            "nearest_search": nearest_search,
            "alignment_faa": alignment_faa,
            **({"alignment_note": alignment_note} if alignment_note else {}),
            "tools": check_tools()[0] if tools is None else tools, "tm_prediction": tm_prediction,
            "detection_threshold": DETECTION_THRESHOLD, "member_threshold": MEMBER_SCORE,
            "tool": {"package": "mrdb-identify", "package_version": __version__, "git_commit": commit, "git_dirty": dirty},
            "verdicts": rows}


def write_json(verdicts, db, path, bundle=None, nearest_search=None, *, tools=None, tm_prediction=None,
               alignment_faa=None, alignment_note=None):
    import json
    with open(path, "w") as f:
        json.dump(verdict_document(verdicts, db, bundle, nearest_search, tools=tools, tm_prediction=tm_prediction,
                                   alignment_faa=alignment_faa, alignment_note=alignment_note),
                  f, indent=1, ensure_ascii=False)
        f.write("\n")
