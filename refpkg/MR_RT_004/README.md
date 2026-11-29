# MR_RT_004 reference package (supplementary tree, MicroRhodoDB v1.7.0)

Expanded Type-I reference tree: the 472 MR_RT_003 tips plus 400 GTDB R232 sequences that represent the Type-I
diversity MR_RT_003 lacks. In v1.7.0 it is a **supplementary** tree (`reference_tree.status = 'supplementary'`):
`record_clade`, function evidence and every `is_current = 1` placement stay on MR_RT_003. Clades on this tree use
the scheme **MR_CLD4**.

## Composition (872 tips)

| tip_role | n | meaning |
|---|---|---|
| cl0.6_representative, anchor_characterized, seed, boundary_schizorhodopsin, outgroup_heliorhodopsin | 472 | MR_RT_003 tips, unchanged |
| env_cl0.6_representative | 400 | GTDB R232 Type-I sequences (frozen scorer `typeI_detected_070`, PF01036 coverage >= 0.8) clustered with the MR_RT_003 tips at 60% identity / 80% coverage (MMseqs2 -s 7.5); one representative for every cluster without an MR_RT_003 tip |

`tips.tsv` (role, cluster size), `tips_annot.tsv` (MR_RT_003 annotation columns; GTDB tips carry GTDB phylum and
species and the helix-C motif). Source: `envpkg/gtdb_r232/` and `pipeline/env_scan/make_tree_pools.py`.

## Build

1. **Alignment** (`alignment/`): domain-trimmed tips (`tips.dom.faa`), MAFFT 7.526 L-INS-i (`MR_RT_004.msa.faa`),
   ClipKIT 2.14.0 `kpic-smart-gap` (534 of 1,014 columns; `MR_RT_004.trim.faa`, column log `.trim.faa.log`).
   Same recipe as MR_RT_003 (`pipeline/v150/build_tree.sh`; kpic-smart-gap reproduces MR_RT_003's column mask).
2. **Tree** (`tree/`): IQ-TREE 2.3.6, ModelFinder (BIC, -mset LG,WAG,JTT,Q.pfam) selected **Q.pfam+F+R9**, UFBoot2 1000
   + SH-aLRT 1000, three independent searches. Numbered by log-likelihood, as for MR_RT_003:

   | run | seed | log-likelihood | note |
   |---|---|---|---|
   | run1 (release tree) | 1603 | -343372.73 | fixed model |
   | run2 | 1601 | -343475.45 | ModelFinder run; one heliorhodopsin outgroup tip (A0AAE0BL41) groups with a long-branched amoebozoan tip (SH-aLRT 0 / UFBoot 15) |
   | run3 | 1602 | -343409.56 | fixed model |

   Pairwise RF (`ml3.rfdist`, of 1,738 possible bipartitions): run1-run2 360 (0.21), run1-run3 302 (0.17),
   run2-run3 378 (0.22); MR_RT_003: 0.08-0.13. The search surface is rougher with 872 tips; clades are stable (below).
3. **Clades** (`clades/`): the unchanged MR_CLD3 rule (`pipeline/v150/define_clades.py` via
   `pipeline/env_scan/define_clades_mr004.py`): UFBoot >= 95, SH-aLRT >= 80, 5-100 ingroup tips, top-down, outgroup
   rooting. 27 level-1 clades (791 tips), 69 subclades / backbone groups, 66 backbone tips.
   Robustness at the primary setting (`clade_robustness_grid.tsv`, `clade_stability_primary.tsv`): ARI vs run1
   0.983 (run2) and 0.987 (run3); median best Jaccard 1.0; 21-24 of 27 clades recovered exactly, 26 of 27 at
   Jaccard >= 0.8; midpoint rooting gives the same clades. Least stable: MR_CLD4_021 (Jaccard 0.19 in run3) and
   MR_CLD4_019 (0.54 in run2).
4. **Placement of release records** (`placement/`): the 4,996 release records that are not tips, EPA-ng 0.3.8
   --filter-max 7 under Q.pfam+F+R9 (run1 branch lengths) and LG+G4 / LG+R4 (branch lengths re-estimated on run1),
   `pipeline/v150/placement_assign.py` with the MR_CLD4 tip table (`pipeline/env_scan/place_records_mr004.sh`).
   EPA-ng model strings from `iqtree_to_raxml_model.py` with IQ-TREE 2.3.6 `model/modelprotein.cpp`
   (copy in `placement/model/`). Primary: 3,627 assigned, 808 distant_assigned, 441 heliorhodopsin outgroup,
   114 unassigned, 6 tentative. Same clade among assigned: 0.9993 (LG+G4), 0.9986 (LG+R4).
5. **Database tables** (`tree_meta.tsv`, `tree_tables/`, `clades/*_db.tsv`, `clades/crosswalk_mr_cld3.tsv`,
   `placement/placements_release_records.tsv`): `pipeline/env_scan/make_mr004_tables.py`; read by
   `pipeline/v170/build_v170.py`. `tree_edge.edge_id` = jplace edge number of the primary placement.

## MR_CLD4 against MR_CLD3

14 of 17 MR_CLD3 clades keep their reference tips together; MR_CLD3_007 and MR_CLD3_009 split into three MR_CLD4
clades each, MR_CLD3_014 and MR_CLD3_017 into two. Five MR_CLD4 clades contain no tip of an MR_CLD3 clade:

| clade | MR_RT_003 tips | reading |
|---|---|---|
| MR_CLD4_005 | 1 backbone tip (A0A517QXI7, E1 green-light proteorhodopsin, *Stratiformator vulcanicus*) | known lineage resolved by 142 GTDB species |
| MR_CLD4_006 | 5 backbone tips incl. B1YFV8 (ESR, E1 outward H+ pump) | ESR-like DTK pumps resolved by 144 GTDB species |
| MR_CLD4_004 | 1 backbone tip (Phaeocystis globosa virus rhodopsin, E4) | weak: candidate-level scores, few high-quality genomes |
| MR_CLD4_007 | none | Verrucomicrobiota DTK rhodopsins, 27 GTDB species |
| MR_CLD4_026 | none | Thermoleophilia / Saccharimonadia DTG rhodopsins, 110 GTDB species |

Clade names, naming bases and basis types are curation decisions (`curation/v170/`, rule CLD4N), drafted by
`pipeline/v170/draft_decisions_v170.py` from this package; `MR_CLD4_clades_db.tsv` leaves the three fields empty.
`clades/MR_CLD4_env_lineage_checks.tsv` / `_proteins.tsv` hold the artefact checks of the five clades above
(`pipeline/env_scan/novel_clade_checks.py`). MR_CLD3_016 (Chlorophyte DTD pumps) becomes subclade MR_CLD4_019.01;
the backbone group MR_CLD3_B01 (haloarchaeal bacteriorhodopsins) becomes subclade MR_CLD4_021.02; MR_CLD3_B02
equals the backbone group MR_CLD4_B04.

## Integrity

Every file is checksummed in `SHA256SUMS` (paths relative to this directory):
`shasum -a 256 -c SHA256SUMS` from inside `refpkg/MR_RT_004/`.
