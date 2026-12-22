# mrdb-identify

Identify protein sequences against a frozen MicroRhodoDB release.

Install the CLI from Bioconda together with HMMER, DIAMOND, MAFFT and EPA-ng. Bioconda may still offer 2.1.0 for a
while, which cannot fetch the v2.2.0 bundle; check `mrdb-identify --version`, and until it reports 2.2.0 use the PyPI
installation below or the container image `ghcr.io/congjianl/mrdb-identify:2.2.0`.

```sh
conda install -c conda-forge -c bioconda mrdb-identify
```

For a PyPI installation, create the pinned tool environment first.

```sh
curl -fsSLO https://raw.githubusercontent.com/CongjianL/MicroRhodoDB/main/workflow/envs/identify.yml
conda env create -f identify.yml
conda activate mrdb-identify
pip install mrdb-identify==2.2.0
```

With either installation, fetch the bundle and run identification.

```sh
mrdb-identify fetch v2.2.0
mrdb-identify queries.faa -o verdicts.tsv --json verdicts.json
```

Version 2.2.0 identifies against MicroRhodoDB v2.2.0 by default. `fetch v2.1.0` or `fetch v1.7.0` and `--release` select an
earlier release. Versions up to 1.7.3 cannot read v2 bundles, and 2.1.0 does not pin the v2.2.0 bundle.

Each query receives a detection, classification and function hint. The hint, the function of the nearest E1 record
in the query's clade when the helix-C motifs are equal, is given only to a Type-I member: a query identical to a member
record, or one that meets the member criteria (score at least 0.86, retinal lysine, complete core). The separate
nearest-record table ranks release accessions in the selected reference set.
Use `--reference-set E3` to search E1 through E3, or
`mrdb-identify reference-sets --help` to list and export the sets.

The TSV and JSON verdicts record the primary rhodopsin domain, bit score and HMM coverage,
the retinal Schiff-base lysine and its one-based query position, the helix-C motif,
clade placement likelihood weight ratio (LWR) and the TM-helix count. The count and
predictor are reported for queries with a rhodopsin domain. Seven helices are consistent
with a rhodopsin. A different count is a warning alongside the identification.

When nearest records are searched, the CLI writes `<out>_alignment.faa` alongside the TSV
(`verdicts_alignment.faa` in the example). Each block aligns a query's rhodopsin domain with up to five
nearest records and includes bacteriorhodopsin for PF01036. Use `--alignment-out FILE` to set the path.
This flag requires the nearest-record search. An existing alignment is replaced only when all requested
verdict outputs are also being replaced. The JSON records the path in `alignment_faa`, relative to the
verdict file when possible. If alignment fails, the CLI still writes the verdicts and records the reason in
`alignment_note` and on stderr.

The JSON records up to five EPA-ng branches from the 95% credible set of each placed query in
`placement_branches`, ordered by decreasing LWR, with edge ID, LWR, pendant length and distal length.

## Scan a proteome

```sh
mrdb-identify proteome organism.faa.gz -o verdicts.tsv
```

Submit one protein FASTA, plain or gzipped. The command reads it in batches and writes `verdicts.tsv` and
`verdicts.json` with the standard identification schema for proteins with a rhodopsin domain. The default
nearest-record search also writes `verdicts_nearest.tsv` and the query alignment FASTA when available.
The `verdicts_summary.json` file counts all proteins, those with or without a domain, and those outside
the supported length range. It also counts `nucleotide_like` proteins with at least 90% A, C, G, T, U or N,
and lists any `novel_family_hit` pointers found among the scanned proteins. Proteins with nucleotide-like
composition are scanned normally when their lengths qualify. If they make up more than half the records,
the file is rejected as a likely genome or nucleotide FASTA.
Use `--json` and `--summary` to choose the JSON paths.

The scan allows 100,000 proteins and 50,000,000 decompressed bytes by default. Set
`--max-proteins` and `--max-bytes` for larger local scans. Proteins outside 30–5,000 residues are counted
separately and skipped by identification. Use `--min-length` or `--max-length` to set the length limits.
`--max-domain` optionally caps the number of domain-bearing proteins before downstream identification.
Local scans have no domain-count cap by default.
`--progress FILE` reports the stage and the number of proteins scanned.

Profile-HMM searches use a fixed search space of 5,466 proteins, so running individually, in a batch, or as
part of a proteome gives the same identification. The release-wide comparison is in the [Z pin gate report](reports/z-pin-gate.md).

## Optional TM-helix predictors

`MRDB_TM` or `--tm auto|tmbed|tmhmm|none` selects the predictor. The CLI option takes precedence.
`auto` (default) prefers TMbed, then tries TMHMM. Missing predictors produce a `not_run` status and a reason.

Install TMbed from its upstream repository:

```sh
pip install "transformers<5" git+https://github.com/BernhoferM/TMbed
tmbed download --model-dir /path/to/prott5 --no-use-gpu
MRDB_TMBED_MODEL=/path/to/prott5 mrdb-identify queries.faa --tm tmbed --threads 4
```

TMbed is distributed under Apache-2.0 and runs on CPU using `--threads`. The first run without
`MRDB_TMBED_MODEL` uses TMbed's default model location and downloads ProtT5 as needed.
On macOS, if PyTorch reports a duplicate OpenMP runtime, install `mrdb-identify` and TMbed in a clean
Python virtual environment and keep the pinned command-line tools on PATH.
TMHMM 2.0 requires your own licence. The executable is selected from `--tmhmm PATH`, `MRDB_TMHMM`,
or `tmhmm` on PATH, in that order.
[DTU Health Tech TMHMM 2.0](https://services.healthtech.dtu.dk/services/TMHMM-2.0/)
