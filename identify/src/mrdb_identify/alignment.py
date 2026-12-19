"""Protein alignments for the identification report."""
import shutil
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from .bundle import connect_ro
from .reference_sets import members


def query_columns(sequence, start, end):
    """Locate the query's domain envelope in its aligned full-length sequence."""
    residues = [i for i, residue in enumerate(sequence) if residue.isalpha()]
    return range(residues[start - 1], residues[end - 1] + 1)


def align_queries(verdicts, queries, db, level, hmms, workdir, names, *, starts=None):
    """One alignment block per query: its domain, bacteriorhodopsin (PF01036) and its top five nearest records.
    `queries` may hold each query's domain segment rather than the whole protein, with `starts` giving the 1-based
    position of each segment in its protein, so that hmmalign aligns the selected domain and not another repeat of
    a tandem protein; positions are reported in protein coordinates."""
    from features_v140 import run_hmmalign
    from helixc_motif import br_sequence

    groups = defaultdict(list)
    for verdict in verdicts:
        if verdict.domain_model:
            groups[verdict.domain_model].append(verdict)
    if not groups:
        return ""

    with closing(connect_ro(db)) as con:
        sequences = {acc: seq for acc, seq, *_ in members(con, level)}
    hmmer_bin = str(Path(shutil.which("hmmalign") or "/usr/bin/hmmalign").parent)
    workdir = Path(workdir)
    workdir.mkdir(exist_ok=True)
    blocks = {}
    for model, group in groups.items():
        # Each model needs each distinct protein only once, including identical records.
        ids, rows = {}, {}
        br = br_sequence(db) if model == "PF01036" else None
        for verdict in group:
            proteins = [("query", queries[verdict.query])]
            if br is not None:
                proteins.append(("bacteriorhodopsin", br))
            proteins.extend((record.mrdb_acc, sequences[record.mrdb_acc]) for record in verdict.nearest_records[:5])
            rows[verdict.query] = [
                (label, ids.setdefault(sequence, f"protein{len(ids)}")) for label, sequence in proteins
            ]
        aligned, _ = run_hmmalign(hmmer_bin, hmms[model], {key: seq for seq, key in ids.items()}, workdir, model)
        for verdict in group:
            block = [(label, aligned[key]) for label, key in rows[verdict.query]]
            offset = (starts or {}).get(verdict.query, 1) - 1
            columns = query_columns(block[0][1], verdict.domain_start - offset, verdict.domain_end - offset)
            # Insert columns introduced solely by proteins from other blocks are padding here.
            keep = [i for i in columns if any(sequence[i] != "." for _, sequence in block)]
            blocks[verdict.query] = []
            for n, (label, sequence) in enumerate(block):
                start = 1 + sum(residue.isalpha() for residue in sequence[:columns.start]) + (offset if n == 0 else 0)
                cropped = "".join(sequence[i] for i in keep)
                blocks[verdict.query].append(f">{names[verdict.query]}|{label} start={start}\n{cropped}\n")
    return "".join(row for verdict in verdicts for row in blocks.get(verdict.query, ()))
