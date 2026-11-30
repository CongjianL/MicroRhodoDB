# Regenerated primary placement model (2026-11-30)

`README.md` (section 6) says `model_*.txt` are the exact model strings passed to EPA-ng. They are not:
`pipeline/v150/place_queries.sh` wrote only the first 40 and last 60 characters (`${RM:0:40}...${RM: -60}`), and
the eval trees EPA-ng placed on were not shipped. `README.md` and `SHA256SUMS` are frozen (website baseline
`docs/website/baseline/frozen_sha256_fab9182.txt`), so this correction lives here until a release changes them.

For the primary model, Q.pfam+F+R9, both pieces were regenerated:

| File | SHA-256 | How |
|---|---|---|
| `model_Q_pfam_F_R9.full.txt` | `d874eef8c0949ed4d099b12fb91d0d2bed933f8117b3916422809d32507f6d9a` | `pipeline/v150/iqtree_to_raxml_model.py eval_Q_pfam_F_R9.iqtree modelprotein.cpp` with IQ-TREE 2.3.6 `model/modelprotein.cpp` (Q.PFAM exchangeabilities) |
| `eval_Q_pfam_F_R9.treefile` | `c6fe70abda6e6eb0e524c30dfff010bf8633188a6a75b72ea51ce50564961b34` | IQ-TREE 2.3.6 (macOS ARM) `-s ../alignment/ref_for_placement.trim.faa -te ../tree/run1.treefile -m Q.pfam+F+R9 -seed 122162 -T 8` |

Checks:

- The full model string equals every character shown in `model_Q_pfam_F_R9.txt`; its FreeRate rates and weights equal
  `eval_Q_pfam_F_R9.log` (line 520).
- Log-likelihood of the refit: -188453.133 (original fit on Linux x86, `eval_Q_pfam_F_R9.log`: -188453.128).
- Re-aligning release records as `place_queries.sh` does gives a reference alignment byte-identical to
  `../alignment/ref_for_placement.trim.faa`.
- Identifying all 5,466 records of v1.6.2 and of v1.7.0 (same MR_RT_003 placements) (`tests/test_identify_release_gate.py`) reproduces the record clade and
  subclade of all 2,974 placed records detected as Type-I, except one record whose release pendant (1.0011) lies at
  the 1.0 cut-off. LWRs and pendants differ by about 1% (platform).

Identification (`microrhododb.identify`) places queries with these two files.
