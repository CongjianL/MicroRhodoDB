# Corrections to the published clades (for the v2.1.0 release notes)

Approved by the curator on 2026-12-20. Published files stay as they are; v2.1.0 brings new clades (MR_CLD5 on
MR_RT_005).

**1. Two clades were released with the support of a neighbouring branch.** Rooting the tree moved the support values on
some branches by one node.

| Clade | Releases | Published SH-aLRT / UFBoot | Its own | Records |
|---|---|---|---|---|
| MR_CLD3_017, Fungal rhodopsins (CarO / LR / NOP-1-like) | v1.5.0 to v2.0.1 | 100 / 100 | 50.3 / 72 | 1,583 |
| MR_CLD4_019, CarO-type fungal rhodopsins and green-algal DTD pumps (supplementary tree) | v1.7.0 to v2.0.1 | 100 / 100 | 60.7 / 76 | 871 (56 tips, 815 placed) |

Neither reaches the clade cutoffs (80 / 95), so neither should have been one clade. The other clades keep their tips.
With correct support MR_CLD3 would have 19 clades instead of 17: 017 is replaced by three, of 48, 30 and 5 tips. The
rooted tree files in `refpkg/` carry the shifted values; `tree_node` in the database is correct. We found no function
call that this made wrong: MR_CLD3_017 has no function consensus and no call rests on it as a clade.

**2. Stability values of MR_CLD4 (v1.7.0 to v2.0.1).** 12 of the 27 clades (004, 012, 015, 017, 018, 019, 020, 022, 023,
025, 026, 027) show the replicate-search Jaccard values of another clade. MR_CLD3 is not affected.

**3. Placements did not use the model of the tree.** EPA-ng 0.3.8 counted alignment gaps in the amino-acid frequencies
and ignored the weights of the rate categories when placing a sequence. Placing the same 4,837 records again with the
model written correctly changes the clade of 50 on MR_RT_003 (49 leave MR_CLD3_017, one joins it) and of 23 on MR_RT_004
(all lose a clade). 70 of the 73 cross
the distance cutoff; the other three (MRDB004189, MRDB004192 and MRDB004205, on MR_RT_004) fall just below the 0.90
placement weight. None moves to another clade, none is a confirmed member, and all have the function call
`insufficient`. The same error is in the LG+R4 sensitivity runs, which were not repeated.

**4. Some records lack the function of their clade (v1.6.0 to v2.0.1).** A record takes the function of its subclade, or of
its clade if the subclade has none. The second step did not run, so 97 records in MR_CLD3_004.01, 013.01 and 013.02 have no
`clade_function`. Five of them should be E3 instead of E4: MRDB001338, MRDB002786, MRDB003518, MRDB003572 and MRDB003582. No
function class is affected.

**In v2.1.0.** A clade needs both cutoffs in at least two of three tree searches, with support read per branch. This rule
was chosen after its results and those of three alternatives had been seen. Every clade shows its support in each search. The 97 records have
their clade's function, and the five are E3.
