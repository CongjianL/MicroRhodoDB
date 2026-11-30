"""Verdicts as flat table rows (TSV)."""
VERDICT_COLUMNS = ["detection", "meets_member_score", "classification", "clade_id", "subclade_id", "placement_flag",
                   "function_hint", "hint_reference", "hint_identity", "hint_note", "identical_records"]
COLUMNS = ["query", "membership_score", "novel_family_hit", "helixC_motif", "motif_class"] + VERDICT_COLUMNS


def verdict_row(v):
    row = {c: getattr(v, c) for c in COLUMNS if c != "identical_records"}
    row["identical_records"] = ";".join(f"{r.mrdb_acc}:{r.source_acc}" for r in v.identical_records)
    return row


def write_tsv(verdicts, path, columns=COLUMNS):
    import pandas as pd
    pd.DataFrame([verdict_row(v) for v in verdicts], columns=COLUMNS)[columns].to_csv(path, sep="\t", index=False)
