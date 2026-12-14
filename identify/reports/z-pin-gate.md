# v1.7.0 fixed search-space gate

Rescored 5,466 records in their original source batches. Joining `membership` to
`sequence_source` by `source_acc` in the read-only v1.7.0 DB gives the split
`UniProtKB_2026_02` (5,361 records) and `UniProtKB_2026_03` (105 records). Within each batch,
`protein.rowid` order matches the original February membership TSV and the March `extension_delta`
rows marked `new`. The original corpus scores were carried forward. The 105 extension records
were scored separately. [Original membership TSV](../../releases/v1.0/tables/membership_assignments.tsv) ·
[v1.4.0 build report](../../releases/v1.4.0/report_microrhododb_v1.4.0.md)

The pinned and unpinned runs used the same two FASTAs. The pinned run fixed Z and domZ to 5,466.
The unpinned run used automatic Z (5,361 or 105) and domZ. The singleton run used the same unpinned detection
scorer on one-protein FASTAs (Z = 1), for all 105 March records and
200 February records sampled without replacement from sorted accessions
with Python `random.Random(5466)`. Batch runs also compared classification and function hints.

Stored-score comparisons use `membership.membership_score` at its four-decimal precision.
The stored detection outcome is projected from the family label, nonzero domain coverage and 0.70 threshold.
The database stores membership status and lacks the positive Type-I margin needed for an exact replay of the detection gate.
Stored PDB-confirmed and high-confidence score classes are treated as equivalent. Score classes also track crossing 0.86.
A verdict change covers detection, classification, clade, subclade, placement flag or function hint.

| Comparison | Records | Detection changes | Verdict changes | Score-class changes | Nonzero score differences | Max absolute difference |
|---|---:|---:|---:|---:|---:|---:|
| Pinned vs unpinned batch (UniProtKB_2026_02) | 5,361 | 0 | 0 | 0 | 0 | 0.0000 |
| Pinned vs unpinned batch (UniProtKB_2026_03) | 105 | 0 | 0 | 0 | 0 | 0.0000 |
| Pinned vs unpinned singletons (UniProtKB_2026_02) | 200 | 0 | — | 0 | 0 | 0.0000 |
| Pinned vs unpinned singletons (UniProtKB_2026_03) | 105 | 0 | — | 0 | 0 | 0.0000 |
| Pinned vs release DB | 5,466 | 0 | — | 0 | 3 | 0.0006 |
| Unpinned release batches vs release DB | 5,466 | 0 | — | 0 | 3 | 0.0006 |

The [TSV](z-pin-gate.tsv) lists all 3 records with a difference in any comparison.

## Largest score differences, pinned vs unpinned release batches

All differences were zero at four decimal places.

## Largest score differences, pinned vs unpinned singletons

All differences were zero at four decimal places.

## Largest score differences, pinned vs release DB

| Source accession | Source release | Run score | Comparison score | Difference |
|---|---|---:|---:|---:|
| B5LYR7 | UniProtKB_2026_02 | 0.4202 | 0.4208 | -0.0006 |
| H2ATW0 | UniProtKB_2026_02 | 0.3995 | 0.3990 | +0.0005 |
| A0ACE1S858 | UniProtKB_2026_03 | 0.8749 | 0.8748 | +0.0001 |

## Largest score differences, unpinned release batches vs release DB

| Source accession | Source release | Run score | Comparison score | Difference |
|---|---|---:|---:|---:|
| B5LYR7 | UniProtKB_2026_02 | 0.4202 | 0.4208 | -0.0006 |
| H2ATW0 | UniProtKB_2026_02 | 0.3995 | 0.3990 | +0.0005 |
| A0ACE1S858 | UniProtKB_2026_03 | 0.8749 | 0.8748 | +0.0001 |
