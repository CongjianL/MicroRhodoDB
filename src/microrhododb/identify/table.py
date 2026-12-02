"""Verdicts as flat TSV rows and JSON verdict documents (schema identify-verdict 1.0.0)."""
VERDICT_COLUMNS = ["detection", "meets_member_score", "classification", "clade_id", "subclade_id", "placement_flag",
                   "function_hint", "hint_reference", "hint_identity", "hint_note", "identical_records"]
COLUMNS = ["query", "membership_score", "novel_family_hit", "helixC_motif", "motif_class"] + VERDICT_COLUMNS
SCALAR_FIELDS = [c for c in COLUMNS if c != "identical_records"]


def verdict_row(v):
    row = {c: getattr(v, c) for c in SCALAR_FIELDS}
    row["identical_records"] = ";".join(f"{r.mrdb_acc}:{r.source_acc}" for r in v.identical_records)
    return row


def write_tsv(verdicts, path, columns=COLUMNS):
    import pandas as pd
    pd.DataFrame([verdict_row(v) for v in verdicts], columns=COLUMNS)[columns].to_csv(path, sep="\t", index=False)


SCHEMA_VERSION = "1.0.0"   # web/src/data/schemas/identify-verdict.schema.json


def _git(repo):
    """(commit, dirty) of the repository checkout identification ran from; (None, None) outside a git checkout."""
    import subprocess
    try:
        commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True,
                                check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, check=True).stdout.strip() != ""
        return commit, dirty
    except (OSError, subprocess.CalledProcessError):
        return None, None


def verdict_document(verdicts, db):
    """The verdict file (schema identify-verdict 1.0.0) for verdicts made against the release database `db`."""
    import dataclasses
    from ..api import MicroRhodoDB, __version__
    from .run import REPO, sha256_file
    with MicroRhodoDB(db) as m:   # the database's own release, not an earlier one of its lineage
        release = m.version()["database_release"]
    commit, dirty = _git(REPO)
    rows = []
    for v in verdicts:
        row = {k: getattr(v, k) for k in SCALAR_FIELDS}
        row["identical_records"] = [dataclasses.asdict(r) for r in v.identical_records]
        rows.append(row)
    return {"format": "microrhododb-identify-verdicts", "schema_version": SCHEMA_VERSION, "dataset_release": release,
            "database_sha256": sha256_file(db),
            "tool": {"package_version": __version__, "git_commit": commit, "git_dirty": dirty}, "verdicts": rows}


def write_json(verdicts, db, path):
    import json
    with open(path, "w") as f:
        json.dump(verdict_document(verdicts, db), f, indent=1, ensure_ascii=False)
        f.write("\n")
