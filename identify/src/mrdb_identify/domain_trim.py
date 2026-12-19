"""Trim to the same envelope and flank as the frozen placement pipeline."""
import subprocess
import tempfile
from pathlib import Path

import pandas as pd

from .scoring import SEARCH_SPACE
from domain_trim import read_fasta


def trim(fasta, hmms, out_fasta, coords, flank, threads, *, search_space=SEARCH_SPACE):
    seqs = read_fasta(fasta)
    rows = []
    search = [] if search_space is None else ["-Z", str(search_space), "--domZ", str(search_space)]
    with tempfile.TemporaryDirectory() as tmp:
        table = Path(tmp) / "domains.tsv"
        for hmm in hmms:
            subprocess.run(["hmmsearch", "--domtblout", table, "-E", "1e-3", "--cpu", str(threads),
                            *search, hmm, fasta], check=True, stdout=subprocess.DEVNULL)
            with table.open() as stream:
                for line in stream:
                    if not line.startswith("#"):
                        fields = line.split()
                        rows.append((fields[0], fields[3], float(fields[13]), int(fields[19]), int(fields[20])))
    domains = pd.DataFrame(rows, columns=["acc", "hmm", "dom_bits", "env_from", "env_to"])
    # With a fixed search space, preserve each query's hit order when bit scores tie.
    order = "quicksort" if search_space is None else "stable"
    best = domains.sort_values("dom_bits", ascending=False, kind=order).groupby("acc").head(1).set_index("acc")
    trimmed = []
    with open(out_fasta, "w") as out:
        for acc, seq in seqs.items():
            start, end, hmm, bits = 1, len(seq), "none", None
            if acc in best.index:
                hit = best.loc[acc]
                start, end = max(1, int(hit.env_from) - flank), min(len(seq), int(hit.env_to) + flank)
                hmm, bits = hit.hmm, hit.dom_bits
            trimmed.append((acc, len(seq), hmm, bits, start, end))
            out.write(f">{acc}\n{seq[start - 1:end]}\n")
    pd.DataFrame(trimmed, columns=["acc", "length", "hmm", "dom_bits", "trim_start", "trim_end"]).to_csv(
        coords, sep="\t", index=False)
