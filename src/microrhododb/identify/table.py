"""Verdicts as flat TSV rows and JSON verdict documents (schema identify-verdict 1.1.0)."""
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


SCHEMA_VERSION = "1.1.0"   # web/src/data/schemas/identify-verdict.schema.json; 1.1.0 adds `bundle`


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


def verdict_document(verdicts, db, bundle=None):
    """The verdict file (schema identify-verdict 1.1.0) for verdicts made against the release database `db`, or
    against the identification bundle `bundle` (whose slim database is `db`). `database_sha256` always names the
    full release database, so a file made from a bundle and one made from a checkout of the same release agree."""
    import dataclasses
    from ..api import MicroRhodoDB, __version__
    from .bundle import sha256_file
    from .run import CHECKOUT
    with MicroRhodoDB(db) as m:   # the database's own release, not an earlier one of its lineage
        release = m.version()["database_release"]
    commit, dirty = _git(CHECKOUT)
    rows = []
    for v in verdicts:
        row = {k: getattr(v, k) for k in SCALAR_FIELDS}
        row["identical_records"] = [dataclasses.asdict(r) for r in v.identical_records]
        rows.append(row)
    return {"format": "microrhododb-identify-verdicts", "schema_version": SCHEMA_VERSION, "dataset_release": release,
            "database_sha256": bundle.source_db_sha256 if bundle else sha256_file(db),
            "bundle": bundle.provenance() if bundle else None,
            "tool": {"package_version": __version__, "git_commit": commit, "git_dirty": dirty}, "verdicts": rows}


def write_json(verdicts, db, path, bundle=None):
    import json
    with open(path, "w") as f:
        json.dump(verdict_document(verdicts, db, bundle), f, indent=1, ensure_ascii=False)
        f.write("\n")
