# MicroRhodoDB v1.7.0 - genome context and a supplementary tree

**Release date:** 2026-11-30

**Released 2026-11-30** (GitHub Release `v1.7.0`; schema `v170.1`). The 87 curation decisions are signed by the curator
(CongJian Li, 2026-11-29) in `curation/v170/curation_v170_signed.tsv`, signed from the reviewed draft
`curation_v170_draft.tsv`. The databases of v1.7.0 and MicroRhodoDB-Env v0.1.0 and v0.2.0 are attached to the Release;
`BINARIES.md` lists them with their checksums. No Zenodo deposit has been made.

## What changes

v1.7.0 adds genome context from GTDB R232 and a larger supplementary reference tree. **Membership, function
evidence, the scorer, MR_RT_003, its placements, record_clade and every count stay as in v1.6.2** (`v_master` and
`v_counted` are identical; tested).

| New object | Content |
|---|---|
| `genome_occurrence` | 1,544 GTDB R232 proteins identical in sequence to 1,504 release accessions, in 1,110 species-representative genomes; contig coordinates, Prodigal flags, GTDB taxonomy, CheckM2 |
| `species_rhodopsin_profile` | 199,923 GTDB R232 species representatives: taxonomy, genome type and quality, habitat keyword, counts of Type-I rhodopsins (13,147 species), heliorhodopsins (7,834) and other family hits |
| `v_prevalence_phylum` | prevalence per phylum among 124,672 high-quality genomes (CheckM2 >= 90% complete, <= 5% contaminated) |
| `env_scan_parameter` | how the scan was run (HMMER prefilter, frozen scorer, thresholds, software, input checksums) |
| MR_RT_004 (`reference_tree`, `tree_node`, `tree_edge`, `clade`, `clade_tip`, `clade_robustness`, `clade_crosswalk`, `placement`) | supplementary 872-tip tree (MR_RT_003's 472 tips + 400 GTDB representatives), 27 level-1 MR_CLD4 clades and 69 subclades, placements of the 4,996 non-tip release records under three models (track `supplementary_MR_RT_004`, `is_current = 0`) |
| `v_record_clade_mr_cld4` | each record's MR_CLD4 clade next to its canonical MR_CLD3 clade |
| `curation_v170_decision` | DOC1 (2) and CLD4N (85) decisions |

## Corrections (DOC1)

- `reference_tree.note` of MR_RT_003 said "ClipKIT kpic-gappy". The shipped column mask is reproduced exactly by
  `kpic-smart-gap` (453 of 773 columns; kpic-gappy keeps 308), which is also what `pipeline/v150/build_tree.sh` runs.
  `refpkg/MR_RT_003/README.md` has the same error and is not yet changed.
- `clade.naming_basis` of MR_CLD3_007 listed an actinorhodopsin among its E1 members; the only actinorhodopsin record,
  KrActR (A6W8Z2), is E4. The basis now says so.

## MR_RT_004 in brief

- IQ-TREE 2.3.6, Q.pfam+F+R9 (ModelFinder), UFBoot 1000 + SH-aLRT 1000, three searches; run1 (best log-likelihood,
  -343372.73) is the release tree. RF between searches 0.17-0.22 (MR_RT_003: 0.08-0.13).
- MR_CLD4 clades are stable: ARI 0.98-0.99 against the other searches, median best Jaccard 1.0, 26 of 27 clades at
  Jaccard >= 0.8; midpoint rooting gives the same clades.
- Placement of release records: 3,627 assigned (MR_RT_003: 3,296), same clade among assigned 0.999 under LG+G4 and
  LG+R4.
- 14 of 17 MR_CLD3 clades stay together. MR_CLD3_007 splits into Na+/Cl- pumps and cryorhodopsins (MR_CLD4_010),
  Actinomycetota DTE pumps (011) and xanthorhodopsins (012); MR_CLD3_009 into cyanobacterial Cl- importers (024),
  xenorhodopsins / ASR (025) and DTG pumps (027); MR_CLD3_017 into NOP-1/LR-type (018) and CarO-type + green-algal
  pumps (019); MR_CLD3_014 into two Sar groups (016, 017). MR_CLD3_011 and the backbone group MR_CLD3_B01 merge into
  MR_CLD4_021 (haloarchaeal bacteriorhodopsins; least stable clade, min Jaccard 0.19); MR_CLD3_016 becomes subclade
  MR_CLD4_019.01; MR_CLD3_B02 equals backbone group MR_CLD4_B04.
- Names, naming bases and basis types of 29 MR_CLD4 groups are curation decisions (CLD4N), drafted reproducibly by
  `pipeline/v170/draft_decisions_v170.py`; MR_CLD4_004 is left unnamed (weak support).
- Five MR_CLD4 clades hold no MR_CLD3 clade member:
  - MR_CLD4_005 and MR_CLD4_006 resolve MR_RT_003 backbone records with E1 members: the *Stratiformator vulcanicus*
    green-light proteorhodopsin (A0A517QXI7) and ESR (B1YFV8);
  - MR_CLD4_004 holds one backbone record (Phaeocystis globosa virus rhodopsin), is weak and stays unnamed;
  - MR_CLD4_007 (Verrucomicrobiota DTK) and MR_CLD4_026 (Thermoleophilia / Saccharimonadia DTG) contain no
    MR_RT_003 tip at all.
  All five are recovered in all three searches; their GTDB proteins all carry the retinal lysine and a complete
  PF01036 domain; about half come from high-quality genomes.

## Companion database

The 22,290 GTDB sequences that are not in MicroRhodoDB are in **MicroRhodoDB-Env v0.1.0** (separate file; accessions
MRDBE#######), scored with the frozen scorer: 12,581 typeI_member_like, 505 typeI_candidate_like, 8,430
heliorhodopsin_like, 706 boundary_or_unresolved_like, 68 below threshold / not rhodopsin; 1,504 sequences link to
their MicroRhodoDB record.

**MicroRhodoDB-Env v0.2.0** adds the MGnify catalogues as a second source (`envpkg/mgnify/`). MicroRhodoDB v1.7.0
itself stays GTDB-only.
- **Genomes scanned:** 19,030 species representatives from 10 catalogues: soil v1.0 (8,273), human-gut v3.0 (4,597),
  mouse-gut, cow-rumen, chicken-gut, sheep-rumen, pig-gut, honeybee-gut, non-model-fish-gut and zebrafish-fecal.
  Only genomes staged at completeness >= 90 and contamination <= 5 were scanned, so every MGnify genome counts as
  high quality, and MGnify prevalence describes that subset, not the whole catalogue.
- **Hits:** 672 proteins (97 Type-I, 547 heliorhodopsins, 28 other). Of their sequences, 632 are also in GTDB R232 and
  keep the GTDB row, scores and placements. The MGnify scorer run gives the same results for them; the build checks
  this.
- **New sequences:** 40, found in neither GTDB nor MicroRhodoDB, now MRDBE0023795-MRDBE0023834. All v0.1.0 accessions
  are kept. They comprise:
  - 8 typeI_member_like, 1 typeI_candidate_like and 1 boundary sequence, placed on MR_RT_003: 9 assigned,
    1 unassigned;
  - 30 heliorhodopsin_like, placed on MR_HT_001: 5 assigned, 25 unassigned.
- **Soil:** 66 of 8,273 soil genomes carry a Type-I rhodopsin and 505 a heliorhodopsin.
- **Coordinates and taxonomy:** gene coordinates come from each representative's GFF. Taxonomy is the GTDB-Tk lineage
  in the catalogue metadata, which may use a GTDB release other than R232.
- **Totals:** 23,834 sequences, 25,429 proteins, 218,953 genomes. `env_genome.source_collection` and
  `v_env_prevalence_phylum` keep the collections apart. Compare prevalence within a collection, not across them: the
  QC and habitat rules differ.

## Rebuild

```bash
snakemake -c 1 all_v170          # v1.6.2 + envpkg/gtdb_r232 + refpkg/MR_RT_004 + curation/v170 -> work/v170_rebuild/
snakemake -c 1 all_envdb_v010    # MicroRhodoDB-Env v0.1.0 -> work/envdb_v010_rebuild/
snakemake -c 1 all_envdb_v020    # MicroRhodoDB-Env v0.2.0 (GTDB + MGnify; keeps v0.1.0 accessions) -> work/envdb_v020_rebuild/
```

All three rebuild byte-identically:
- v1.7.0: sha256 06d2bd8b...0974 (signed decisions; 107,900,928 bytes).
- Env v0.1.0 RC: 55382366...7349, in the multi-source schema shared with v0.2.0 (`source_collection`, `completeness`,
  `quality_tool`, `collections`).
- Env v0.2.0 RC: 6272b17e...e961.

The genome scan, trees and placements behind the packages were run outside the workflow
(`pipeline/env_scan/README.md`).

## Known limits

- Habitat:
  - GTDB habitat is keyword-based and unknown for about 80% of genomes;
  - MGnify habitat is the catalogue biome (human_gut, soil, otherwise animal_gut).
- GTDB covers prokaryotes only; eukaryotic diversity is unchanged.
- Presence in a genome is counted at the scorer's discovery threshold (0.70), below the membership threshold (0.86).
- Schizorhodopsin policy (curator decision, 2026-11-29): schizorhodopsins stay a boundary family in MicroRhodoDB
  membership. In the genome context they count as Type-I: the 93 GTDB schizorhodopsin sequences (MR_CLD4_001) pass
  the Type-I discovery threshold and count in `species_rhodopsin_profile.n_typeI` and as typeI_* in
  MicroRhodoDB-Env. To count without them, exclude MR_CLD4_001 (93 sequences), or use the broader filter
  `novel_family_hit = 'schizorhodopsin'` (108 GTDB sequences); the two filters are not the same set.
