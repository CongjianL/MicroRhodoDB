---
status: accepted
---

# A clade needs support in two of three tree searches

MR_CLD3 and MR_CLD4 take their clades from one tree, with the other two searches as a robustness check. Preparing
MR_RT_005 (2026-12-20) showed two weaknesses. The v1.5 script moves support values by one node when it roots the tree, so
two released clades (MR_CLD3_017, MR_CLD4_019) carry the support of a neighbouring branch. And with support read
correctly, clades near the cutoffs change with the search that is taken as the reference.

From v2.1.0 a branch is a clade if it has UFBoot >= 95 and SH-aLRT >= 80 together in at least two of the three searches,
with support looked up by bipartition (`pipeline/v210/define_clades_v210.py`). Two such branches share a search, so they
never conflict, and membership does not depend on which search comes first. The curator approved the rule after two outside
reviews, and after its results and those of the alternatives (one search, mean UFBoot, all three searches) had been seen.

## Consequences

- MR_RT_005 is the canonical tree. `clade_assignment.is_current` marks its primary assignments and nothing else. MR_RT_003
  is `superseded` but stays in the core, because the v1.7.0 compatibility views show its clades; they select it by tree and
  model. `clade_crosswalk` links MR_CLD3 to MR_CLD5 by shared records.
- `clade` gives the support in each search, so a clade that passes in two only is visible as such.
- E2, E3 and the clade consensus are computed again by the v1.6.0 rules (`pipeline/v210/function_calls_v210.py`). A call
  changes where the new clades change the outcome, and where v1.6.0 to v2.0.1 missed the function of a clade (97 records, five
  levels). Calls set by a signed decision stay.
- Published releases, their files and the v1.5 scripts are not changed; the release notes of v2.1.0 correct them
  (`curation/v210/corrections_to_published_clades.md`).
- Identification places a query on the canonical tree of its release, so the v2.1.0 bundle ships MR_RT_005 (ADR 0001;
  `mrdb_identify.bundle.TREES`).
