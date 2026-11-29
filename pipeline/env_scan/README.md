# Environmental genome scan (GTDB R232 + MGnify catalogues)

Searches prokaryotic genome sets that are not in the UniProtKB-derived corpus for Type-I rhodopsins and
heliorhodopsins. It runs as a **separate analysis layer**: nothing here changes a release database or its counts.

## Inputs (on the Slurm server `campus-server-via-intel`, read in place, never modified)

| Set | Path | Content |
|---|---|---|
| GTDB R232 | `/home/mselab/licj/project/c-deglycosylation-clusters/genome-sets/gtdb-r232/` | 199,923 species representatives, 618,638,921 proteins (`staged/proteins.faa`, from `gtdb_proteins_aa_reps_r232.tar.gz`, MD5 verified in `VERIFY.json`); metadata, taxonomy, `bac120`/`ar53` trees, `habitat-table.tsv` |
| MGnify | `/home/mselab/licj/project/c-deglycosylation-clusters/genome-sets/mgnify/` | Species-representative proteins of 9 gut/rumen catalogues + soil v1.0 (QC: completeness >= 90, contamination <= 5; `STAGED-MGNIFY.json`) |

## Search

- Profiles (`rhodo7.hmm`, 7 models): PF01036.25, PF18761.8 and the five family HMMs of the v1.6.2 scorer
  (bestrhodopsin, MerMAID, schizorhodopsin, viral rhodopsin, xenorhodopsin). SHA-256
  `a65116a4af56cdb992d9dd94776b6588a24630a756aa2712f4985e23fd4d02e1`.
- HMMER 3.4 `hmmsearch -E 1e-3 --domE 1e-3 -Z 618638921`: a permissive prefilter. The fixed `-Z` makes E-values
  comparable across GTDB chunks and MGnify catalogues. Pfam GA cutoffs (PF01036 24.6, PF18761 26.7 bits) and the
  frozen scorer (`tools/mrdb_search.py`) are applied downstream.
- The family HMMs have no GA lines. The bestrhodopsin model (1,206 positions) also covers the bestrophin domain, so
  hits to it without a PF01036/PF18761 domain are expected to be bestrophins.

## Running

```bash
W=/home/mselab/licj/project/microrhododb-envscan          # server work dir: hmm/, scripts/, gtdb/, mgnify/, logs/
python3 $W/scripts/make_chunks.py <gtdb proteins.faa> 64 $W/gtdb_chunks.tsv   # byte ranges starting at '>'
sbatch $W/scripts/scan_gtdb_chunk.slurm                     # array 1-64, 16 at a time
sbatch --array=1-9 $W/scripts/scan_mgnify.slurm             # lines of $W/mgnify_catalogues.txt; soil = line 10
```

Each task writes `<name>.tbl`, `.domtbl`, `.ids`, `.hits.faa` and a `.done` line (counts, seconds, host); a task with
a `.done` file is skipped on resubmission. A catalogue not yet listed in `STAGED-MGNIFY.json` is refused.

## Downstream (local, mrdb env; outputs in `work/env_scan/`, git-ignored)

| Step | Script | Output |
|---|---|---|
| Collect prefilter hits, GA cutoffs, dedupe vs release | `collect_hits.py` | `gtdb_only/`, `mgnify_only/` |
| Frozen scorer | `tools/mrdb_search.py` | `gtdb_only/scored.tsv` |
| Join taxonomy, CheckM2, habitat; prevalence | `annotate_gtdb.py` | `gtdb_annot/` |
| EPA-ng placement on MR_RT_003 (primary model) | `place_env.sh` | `place/` |
| Clade summary of placements | `summarise_placement.py` | `gtdb_annot/clade_summary.tsv` etc. |
| Presence/absence signal on GTDB species trees | `species_tree_signal.py` | `species/` |
| Tip sets: expanded Type-I tree, heliorhodopsin tree | `make_tree_pools.py`, `make_tip_taxonomy.py` | `trees/*_tips.tsv` |
| Tree build (MAFFT L-INS-i, ClipKIT kpic-smart-gap, IQ-TREE 2.3.6 MFP + UFBoot/SH-aLRT) | `build_tree.sh` | `trees/typeI/MR_RT_004x.*`, `trees/helio/MR_HT_001.*` |
| Clades, MR_CLD3 monophyly, phylum/domain incongruence | `gene_tree_analysis.py` | `trees/*/<prefix>_clades.tsv` etc. |
| Placement on a new tree (all GTDB heliorhodopsins on MR_HT_001) | `place_on_tree.sh` | `trees/helio_place/` |
| Placement-model sensitivity on MR_RT_003 (LG+G4, LG+R4) | `place_sensitivity.sh` | `place/env_sens_*` |
| Replicate searches (seeds 1602, 1603) and MR_CLD4 clades with the unchanged v1.5 rule | `define_clades_mr004.py` | `refpkg/MR_RT_004/clades/` |
| Artefact checks of the clades without an MR_CLD3 member | `novel_clade_checks.py` | `trees/novel_clades_mr_cld4_*` |
| Release-record placement on MR_RT_004 (3 models) | `place_records_mr004.sh` | `refpkg/MR_RT_004/placement/` |
| Database-format MR_RT_004 tables | `make_mr004_tables.py` | `refpkg/MR_RT_004/` |
| Frozen scan package (inputs of v1.7.0 and MicroRhodoDB-Env) | `make_envpkg.py` | `envpkg/gtdb_r232/` |
| MGnify gene coordinates (server: hit proteins of non-weak class, reps GFF) | `mgnify_hit_genes.py` | `mgnify_only/mgnify_hit_genes.tsv` |
| MGnify placement of sequences new to GTDB and the release (MR_RT_003 3 models; MR_HT_001) | `place_env.sh`, `place_sensitivity.sh`, `place_on_tree.sh` | `mgnify_only/place_rt003/`, `mgnify_only/place_ht001/` |
| Frozen MGnify package (catalogue metadata, scanned genome lists `mgnify/<cat>.files` and `.done` copied to `mgnify_only/mgnify_meta/`, `mgnify_only/scanned/`) | `make_envpkg_mgnify.py` | `envpkg/mgnify/` |
| v1.7.0 build / Env v0.1.0 / v0.2.0 builds | `pipeline/v170/build_v170.py`, `pipeline/envdb/build_envdb.py` | `snakemake -c 1 all_v170`, `all_envdb_v010`, `all_envdb_v020` |

Notes: the EPA-ng model string for MR_RT_003 is rebuilt from IQ-TREE 2.3.6 `model/modelprotein.cpp` (kept as
`work/env_scan/place/model/modelprotein_iqtree2.3.6.cpp`, SHA-256 2d568ee0...9901) because the refpkg copy is
abbreviated. In the first search of the expanded tree (MR_RT_004x = MR_RT_004 run2) one heliorhodopsin outgroup tip
(A0AAE0BL41) groups with a long-branched amoebozoan tip (SH-aLRT 0, UFBoot 15); the release tree (run1) has a
monophyletic outgroup; the soil catalogue is submitted by
`scripts/submit_soil_when_staged.sh` on the login node once STAGED-MGNIFY.json lists it.
