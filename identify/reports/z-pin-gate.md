# v1.7.0 fixed search-space gate

Rescored 5,466 records in a single FASTA with and without Z and domZ fixed at 5,466.
The release was scored in batches of 5,361 and 105. Its DB stores a curated membership status,
domain coverage, membership score and score category. The release detection column projects those
fields onto the four outcomes using the stored heliorhodopsin label, nonzero coverage and the 0.70
threshold. The DB lacks a separate four-way detection field and a stored positive Type-I margin.
In the score-class comparison, a stored PDB-confirmed score class counts as high confidence.
A verdict change means detection, classification, clade, subclade, placement flag or function hint changed.

| Comparison | Records |
|---|---:|
| detection | 0 |
| verdict | 0 |
| score class | 0 |
| release detection | 0 |
| release score class | 0 |
| Unpinned vs release detection | 0 |
| Any change in the TSV | 0 |
| Nonzero score shifts, pinned vs unpinned | 0 |

## Largest score shifts from the pin

All pinned and unpinned scores were identical at the reported precision.
