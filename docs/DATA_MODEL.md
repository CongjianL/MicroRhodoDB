# MicroRhodoDB Data Model, v2 (schema `v200.1`; `v210.1` from v2.1.0)

> **Status: implemented for v2.0.0; v2.0.1 is a correction release with the same schema. v2.1.0 has schema
> `v210.1` (section 2), and v2.2.0 keeps it.** v1.x releases keep the schema in `docs/DATA_MODEL_v1.md`. The decision
> and its alternatives are in `docs/adr/0005-a-record-is-one-unique-sequence.md`; terms are in `GLOSSARY.md`.

## 1. Principles

- **A record is one unique sequence.** It has one MRDB accession (`mrdb_acc`, `MRDB` + 6 digits, unchanged from v1.x)
  and every call is made once per record. A **source entry** is one UniProtKB protein whose sequence is a record's
  sequence; it carries what differs between proteins: organism, cross-references, PDB and AlphaFold DB links, tree
  tips.
- **Two files per release.** `microrhododb_v2.2.0.sqlite` (core) holds current facts. `microrhododb_v2.2.0_audit.sqlite`
  (audit) holds superseded values, legacy tables, curation decisions and validation results, with the same keys, so
  `ATTACH 'microrhododb_v2.2.0_audit.sqlite' AS audit` joins them.
- **Declared structure.** Every table is `STRICT`, has a primary key, and declares its foreign keys. Flags are
  `INTEGER` 0/1 with a `CHECK`. Names are `snake_case`; no column carries a release suffix.
- **Controlled values are listed.** Membership status, function class and evidence level have definition tables that
  are foreign-key targets. Every other controlled column lists its values in `vocabulary`.
- **Base facts are tables, aggregates are views.** A count or summary of other tables is a view. A frozen computed
  result that a call depends on (membership score, clade-function consensus, family-HMM flag) is a table, with its
  parameters in `build_provenance`.
- **Parquet exports** of the core tables ship beside the SQLite files; they are derived and never authoritative.

## 2. How v2.0.0 is derived from v1.7.0

v2.0.0 changes no science. `pipeline/v200/` reads the v1.7.0 database (and any signed curation file) and writes both
files deterministically.

- **Record-level value rule.** Where the source entries of one record carry different values for a record-level
  field in v1.7.0, the record takes the value of its representative source entry
  (`mrdb_accession.representative_source_acc`). Fields affected in v1.7.0: membership `status_reason` (5 records),
  `retinal_site_residue`, `covers_TM7`, `nearest_fulllength_homolog`, `homolog_identity`, `provisional_inference`
  (2 each), function `basis` (21), `override_rule` and `call_conflict_exact` (14), clade source and LWR (20),
  redundancy clusters (1-2 per level).
- **Evidence-level exception.** In 9 records one entry is E1 (`experimental:this_protein`) and another E2 by identical
  transfer. The record takes the E1 call (`evidence_level`, `basis`, `exp_class`, `e2_ref`, `e2_identity` of the E1
  entry), whichever entry is the representative.
- **Nothing is dropped.** Per-entry values that differ from the record's go to `compat_entry_v1` (core) when a
  compatibility view needs them, otherwise to `entry_divergence` (audit).


**v2.0.1.** `pipeline/v201/build_v201.py` copies the v2.0.0 core and audit files (SHA-256 checked) and applies the
signed decisions in `curation/v201/`. Each decision changes one record value only if the current value equals the
recorded old value; the decision is added to `curation_decision` with release `2.0.1`. When a corrected value is
shown by a v1.7.0 compatibility view, `compat_entry_v1.overrides` keeps each source entry's v1.7.0 value, so the
views and the v1.7.0 reconstruction do not change. The schema, row counts and every other value stay as in v2.0.0.

**v2.1.0 (schema `v210.1`).** `pipeline/v210/build_v210.py` copies the v2.0.1 files and applies the signed
decisions in `curation/v210/`. It adds the table `record_domain` (3.2), the tree MR_RT_005 with the MR_CLD5 clades (3.5) and four
columns of `clade`. The v1.7.0 views and the v1.7.0 reconstruction do not change.

**v2.2.0 (schema `v210.1`).** `pipeline/v220/build_v220.py` copies the v2.1.0 files, applies the signed decisions in
`curation/v220/` and adds their evidence rows. Signed evidence edits (`evidence_edits_v220_signed.tsv`) change existing
measurement, citation, source-entry and PDB rows; each is recorded in `curation_decision` with release `2.2.0`, and a v1.7.0
row an edit removes is kept in `v170_row_change`, so the v1.7.0 reconstruction does not change. Calls that no decision sets
are those of the v2.1.0 rules on the new E1 records. The schema does not change.

Signed exceptions to the stored definitions (`evidence_level_definition` keeps the v2.1.0 text, which the rules follow):
12 counted records that are not Type-I members carry a signed E1 or E2 call; the E5 text "assigned to candidate records by
policy" describes the rules, which give E2-E4 to members only. Two of them are E2 by signed exception, not by the transfer
rule: MRDB000043 (its whole sequence matches residues 11-219 of MRDB000057, below the coverage cut-off; decision
V220-C3-222) and MRDB004541 (its first 300 residues equal MRDB001984; neither has a clade; V220-C3-214).

## 3. Core file

### 3.1 Records and source entries

| Table | Key | Content | From v1.7.0 |
|---|---|---|---|
| `record` | `mrdb_acc` | `sequence_sha256` (unique), `sequence`, `length`, `representative_source_acc` → `source_entry`, `first_release`, `is_engineered`, `wild_type_acc` → `source_entry` | `mrdb_accession`, `protein`, `function_evidence` |
| `source_entry` | `source_acc` | `mrdb_acc` → `record`, `source_database`, `source_release`, `protein_name`, `organism`, `taxid` → `taxon`, `reviewed`, `is_seed`, `pfam`, `kegg`, `refseq`, `is_partial`, `provenance_note` | `protein`, `sequence_source`, `accession_map` |
| `accession_registry` | (`accession`, `release_added`) | every accession ever issued (MRDB and source), `kind`, `status` (current / retired), `replaced_by` | `accession_map`, `mrdb_accession` |
| `taxon` | `taxid` | `tax_domain`, `lineage` (NCBI) | `protein` |
| `taxon_gtdb` | `taxid` | GTDB release, ranks d-s, `gtdb_taxonomy`, `agreement`, `n_genomes`, `match_level` (the mapping depends only on the NCBI taxid) | `gtdb_taxonomy` |

### 3.2 Calls (one row per record)

| Table | Key | Content | From v1.7.0 |
|---|---|---|---|
| `membership` | `mrdb_acc` | `membership_status` → `status_definition`, `boundary_subtype`, `status_reason`, `membership_score`, `architecture_class`, `arch_route`, `retinal_site_residue`, `covers_tm7`, `nearest_fulllength_homolog`, `homolog_identity`, `provisional_inference` | `membership` |
| `function_call` | `mrdb_acc` | `func_class` → `func_class_definition`, `evidence_level` → `evidence_level_definition`, `basis`, `helixc_motif`, `motif_class`, `exp_class`, `e2_ref`, `e2_identity`, `clade_function`, `override_rule`, `call_conflict`, `call_conflict_exact`, `call_conflict_detail` | `function_evidence` |
| `record_qc` | `mrdb_acc` | `hmm_cov`, `has_retinal_lysine`, `complete_core`, `arch_primary` | `qc_feature` |
| `record_architecture_flag` | (`mrdb_acc`, `flag`) | one row per architecture flag | `protein_architecture_flag` |
| `cluster_membership` | (`mrdb_acc`, `level`) | `level` in `std_90`, `intermediate`, `backbone`; `cluster_id`, `is_representative`. The v1 `exact_nr` level is the record itself and is not repeated. | `redundancy` |
| `novel_family_flag` | `mrdb_acc` | `novel_family_hit`, `family_evalue`, `family_bits`, `pf01036_bits` | `novel_family_flag` |
| `record_domain` (from v2.1.0) | (`mrdb_acc`, `domain_index`) | every PF01036 / PF18761 domain of the record, with HMMER's pieces merged: `model`, envelope and model coordinates, `hmm_cov`, `bits`, `best_i_evalue`, `n_pieces`, `is_primary`, `is_call_domain`, `retinal_site_residue`, `retinal_site_position`, `site_source` (docs/adr/0006) | new |

The helix-C motif stays a stored attribute of the function call in v2.0.0: the stored residues (3.4) do not include
bR position 96, so it cannot yet be derived from them.

### 3.3 Experimental evidence

| Table | Key | Content | From v1.7.0 |
|---|---|---|---|
| `characterized_entry` | `source_acc` | the source entry that was assayed: `protein_label`, `exp_class`, `exp_class_basis`, `mapping_identity`, `e1_eligible`, `e1_exclusion_reason`, `curation_note` | `characterized_protein`, `tier_a_evidence` |
| `measurement` | `measurement_id` | `source_acc` → `characterized_entry`, `property` (function class, transported ion, transport direction, λmax, photocycle, structure-function assay), `value_text`, `value_num`, `unit`, `conditions`, `assay_type`, `evidence_basis`, `snippet` | `characterized_protein`, `tier_a_evidence`, `tier_a_assertion` |
| `publication` | `publication_id` | `doi`, `pmid`, `title`, `journal`, `year` (current, checked values only) | `publication` |
| `measurement_publication` | (`measurement_id`, `publication_id`) | `link_role`, `verdict`, `snippet`, `snippet_verified`, `is_active`, `counts_as_support`, `curator_decision`, `curator_note`, `decided_by`, `decided_at`, `caveat` | `assertion_publication` |
| `seed` | `source_acc` | the 15 seed entries with `subfamily`, `func_class` | `seed` |

### 3.4 Residues and structures

| Table | Key | Content | From v1.7.0 |
|---|---|---|---|
| `residue_feature` | (`mrdb_acc`, `ref_system`, `ref_position`) | `ref_system` = `BR`; `residue`, `seq_position`, `pf01036_match_state`; the 20 retinal-pocket positions | `retinal_pocket` |
| `afdb_model` | `source_acc` | `model_id`, `status`, `version`, `global_plddt`, `seq_match`, `seq_start`, `seq_end`, `model_url`, `model_created` (AlphaFold DB models are per UniProtKB protein) | `afdb_model` |
| `afdb_residue_plddt` | (`source_acc`, `ref_position`) | pLDDT of the pocket residues in that entry's model | `retinal_pocket` |
| `pdb_structure` | `pdb_id` | `method`, `resolution`, `title`, `ligands`, `has_retinal`, `year` | `pdb_structure` |
| `source_entry_pdb` | (`source_acc`, `pdb_id`) | PDB links | `protein_pdb` |
| `predicted_structure` | (`mrdb_acc`, `method`) | `mean_plddt`, `pdb_file`, `note` | `predicted_structure` |

### 3.5 Phylogeny

| Table | Key | Content | From v1.7.0 |
|---|---|---|---|
| `tree` | `tree_id` | MR_RT_003 (canonical up to v2.0.1), MR_RT_004 (supplementary) and, from v2.1.0, MR_RT_005 (canonical; MR_RT_003 is then `superseded`): method, model, log-likelihood, checksum, role | `reference_tree` |
| `tree_node`, `tree_edge` | `node_id` / `edge_id` | nodes and edges of every tree; a tip node names its `source_acc` | `tree_node`, `tree_edge` |
| `clade` | `clade_id` | `tree_id`, `scheme` (MR_CLD3, MR_CLD4; from v2.1.0 MR_CLD5), `level`, `parent_clade_id`, `name`, `naming_basis`, `name_basis_type`, `ufboot`, `sh_alrt`, stability (`jaccard_run2`, `jaccard_run3`, `jaccard_midpoint_rooting`, `min_cross_replicate_jaccard`); from v2.1.0 `jaccard_run1` and the support in each search (`searches_passed`, `ufboot_searches`, `sh_alrt_searches`) | `clade` |
| `clade_tip` | (`tree_id`, `source_acc`) | `clade_id`, `subclade_id` | `clade_tip` |
| `clade_assignment` | (`mrdb_acc`, `tree_id`, `model`) | `basis` (`reference_tip`, `placement`, `outgroup_tip`), `clade_id`, `subclade_id`, `clade_lwr`, `subclade_lwr`, `best_edge`, `best_lwr`, `best_pendant`, `n_credible95`, `lwr_weighted_pendant`, `clade_call`, `subclade_call`, `placement_qc`, `clade_call_qc`, `placement_qc_flag`, `is_current` | `placement`, `record_clade` |
| `clade_function_consensus` | (`level`, `group_id`) | E1 consensus per clade and subclade | `clade_function_consensus` |
| `clade_crosswalk` | (`clade_id`, `scheme`, `other_id`) | overlap between clade schemes | `clade_crosswalk` |

MR_RT_001 and MR_RT_002, their placements and MR_CLD/MR_CLD2 clades go to the audit file. The audit table `placement` holds
only those two trees, all with `is_current = 0`. Its data dictionary still describes MR_RT_003 as the current placement; that
text is from v1.x, and current placements are in the core table `clade_assignment`.

For a record's clade, read `clade_assignment` with `is_current = 1`: one row per record on the canonical tree (MR_RT_005 from
v2.1.0, docs/adr/0007). On MR_RT_005 `clade_id` holds only a usable clade, and the `placement_*` columns the raw group. The
compatibility views keep the MR_CLD3 clades of v1.7.0.

From v2.1.0 some tables hold the clades of several schemes, so filter by scheme before counting:

- `clade_function_consensus`: the current rows are `group_id LIKE 'MR_CLD5%'`. They count records; the MR_CLD3 rows beside
  them count source entries.
- `clade_crosswalk`: `n_shared` counts records for `scheme = 'MR_CLD5'` and source entries for the other schemes.
- `v_clade_counts.n_e1` includes engineered constructs; `clade_function_consensus.n_e1` does not.
- `clade_tip`: a backbone group is the tip's `clade_id` on MR_RT_005, but its `subclade_id` on MR_RT_003 and MR_RT_004.

### 3.6 Novel-family watchlist

Sequences outside the corpus; they are not records and never enter counts.

| Table | Key | From v1.7.0 |
|---|---|---|
| `watchlist_candidate` | (`family`, `source_db`, `query_accession`) | `novel_family_candidate` |
| `foldseek_query` | `query_id` | `foldseek_query` |
| `foldseek_hit` | `target_id` | `foldseek_hit` |

### 3.7 Genome context

Same layout as MicroRhodoDB-Env v0.3.0 (section 7).

| Table | Key | Content | From v1.7.0 |
|---|---|---|---|
| `occurrence` | (`genome_collection`, `protein_id`) | `mrdb_acc` → `record`, `genome_accession` → `genome`, contig, gene number, start, end, strand, partial flag, edge distance, `match_basis` | `genome_occurrence` |
| `genome` | (`genome_collection`, `genome_accession`) | GTDB taxonomy and ranks, genome type, CheckM2 completeness and contamination, `is_high_quality`, habitat keyword, `n_typeI`, `n_helio`, `n_other` | `species_rhodopsin_profile`, `genome_occurrence` |
| `scan_parameter` | (`genome_collection`, `key`) | scan settings | `env_scan_parameter` |

### 3.8 Definitions and provenance

| Table | Key | Content |
|---|---|---|
| `status_definition` | `status` | group, member/candidate flags, definition |
| `func_class_definition` | `func_class` | definition |
| `evidence_level_definition` | `evidence_level` | E1-E5 definitions |
| `vocabulary` | (`table_name`, `column_name`, `value`) | every other controlled value with its definition |
| `release_metadata` | `key` | release identity, schema revision, base release, source releases |
| `build_provenance` | `table_name` | build record per core table, with the release that last changed it (v1.x rows go to audit) |
| `data_dictionary` | (`object_name`, `column_name`) | every table, view and column of both files |
| `compat_entry_v1` | `source_acc` | per-entry v1.7.0 values the compatibility views need and v2 tables do not hold: `func_class_v14`, `e1_representative`, `exact_duplicate_of`, and the entry's own value wherever it differs from its record's. Deprecated with the compatibility views. |

## 4. Views

**Derived views** (current): `structure` (per source entry, from `source_entry_pdb` and `pdb_structure`),
`retinal_pocket_summary` (from `residue_feature` and `afdb_residue_plddt`), `v_prevalence_phylum` (from `genome`),
`v_record_counts` (records and source entries, counted and engineered), clade tip and record counts.

**Compatibility views** (deprecated): `v_master`, `v_counted`, `v_typeI_member`, `v_typeI_candidate`,
`v_boundary_family`, `v_heliorhodopsin`, `v_engineered`, `v_call_conflict`, `v_record_clade_mr_cld4`. Each has the
v1.7.0 columns and one row per source entry and returns exactly the v1.7.0 rows. They read `compat_entry_v1` for
per-entry values, so the 9 E1/E2 records still show E2 for the entry that was not assayed.

## 5. Audit file

| Table | Content | From v1.7.0 |
|---|---|---|
| `value_history` | (`table_name`, `key`, `field`, `release`, `value`): every superseded value, including the 37 release-suffixed columns (`func_class_v14`, `basis_v150`, `v160_change` ...) and `membership.module` | columns across tables |
| `entry_divergence` | (`source_acc`, `table_name`, `field`, `value`): per-entry v1.7.0 values that differ from the record's and are not in `compat_entry_v1` | per-entry tables |
| `curation_decision` | one table for all signed decisions with `release`, `decision_id`, `object`, `field`, `old_value`, `new_value`, `rule`, `rationale`, `decided_by`, `decided_at` | `curation_v160_decision` ... `curation_v170_decision`, `curator_spotcheck_decision` |
| `publication_check` | Crossref verification of each publication and its v1.5 values | `publication` |
| legacy tables | the 17 `legacy_*` tables, `citation`, MR_RT_001/002 trees, placements and MR_CLD/MR_CLD2 clades, v1.x `build_provenance` rows, the v1 `exact_nr` cluster ids | as named |
| validation | `benchmark_v2`, `external_validation*`, `holdout*`, `loco_validation`, `loco_validation_record`, `audit_blind`, `audit_agreement`, `motif_benchmark`, `spectral_audit`, `tier_a_holdout` | as named |
| analysis outputs | `route3_candidate_support`, `placement_model_sensitivity`, `clade_robustness`, `extension_delta`, `qc_feature_tool`, `foldseek_funnel`, `novel_family_funnel` | as named |

The LOCO and blind-audit results that explain the evidence levels are in the audit file; the README points there.

## 6. Release checks

1. **Lossless:** every v1.7.0 table and view is rebuilt as a query over core and audit, and its row hashes equal
   v1.7.0's.
2. **Compatibility:** each compatibility view equals its v1.7.0 view row for row.
3. **Structure:** `PRAGMA foreign_key_check` and `integrity_check` are clean in both files, every table is `STRICT`,
   and every controlled value is in its definition table or `vocabulary`.
4. **Counts:** in v2.0.0, 5,299 records (5,293 counted, 6 engineered) and 5,466 source entries (5,460 counted); every count
   in the release notes is a query on `v_record_counts`. In v2.2.0 a signed decision marks a seventh record engineered:
   5,292 counted records and 5,459 counted source entries.
5. **Dictionary:** `data_dictionary` describes 100% of tables, views and columns in both files.
6. **Deterministic:** two builds give byte-identical files and SHA-256.

## 7. MicroRhodoDB-Env v0.3.0

Content identical to v0.2.0, released together with v2.0.0. `env_sequence` becomes `env_record` (key `env_acc`,
`MRDBE` accessions, unique `seq_sha256`), `env_protein` becomes `occurrence` and `env_genome` becomes `genome`, with
declared keys and the same column conventions as the core file. Environmental records are not records: they have no
membership status or evidence level and never enter MicroRhodoDB counts. Attaching both files joins them on
`sequence_sha256` / `seq_sha256`. The same lossless check runs against v0.2.0.

## 8. Counts crosswalk (v1.7.0 → v2.0.0)

| | v1.7.0 wording | v2.0.0 |
|---|---|---|
| All | 5,466 records | 5,299 records; 5,466 source entries |
| Counted | 5,460 records | 5,293 records; 5,460 source entries |
| Engineered | 6 records | 6 records; 6 source entries |
| E1 | per UniProtKB entry | per record; 9 records gain E1 at record level, the entry-level view is unchanged |

## B1 notes

- **Evidence.** There are nine mixed E1/E2 records and nine E2 entries on those records. Seven of the published
  representatives already carry E1. Only MRDB001659 and MRDB001838 change relative to their representatives.
  The five evidence fields follow the E1 entry, using the representative if it is already E1. The remaining
  function fields follow the representative. Two mixed records have two E1 entries with identical evidence fields.
- **Taxonomy and accessions.** NCBI taxid 45668 has both a Bacillales and a Caryophanales lineage. The first accession
  by sort order supplies the taxon baseline and `source_entry.lineage_override` retains the other lineage.
  The accession registries contain only current accessions and no successor data. The six source accessions marked
  `demoted_or_merged` by the UniProtKB harvest still appear as current in the release registry.
- **Structures.** The frozen fusion annotations, coverage of 4,886 source entries and chosen representative PDB
  have no source in the normalized PDB links. `source_entry_structure` retains those facts. The derived view
  computes counts and resolution from the links and prefers the published representative at tied best resolution
  (which preserves 8R98 for A0ABF7PQ05). `source_entry.pdb_crossrefs` preserves the raw cross-references, including
  the unlinked 6NWF reference for A0A6I8WFQ3. The pocket view uses the historical score order and rounding.
- **Phylogeny.** Node IDs and edge IDs repeat across trees, so each primary key includes `tree_id`. The 404 external
  tip rows keep their original `tip_accession` and appear in `clade_tip`. Their node's source-entry foreign key is
  NULL. Backbone, outgroup and empty-string labels are kept separately from clade foreign keys. Curated MR_RT_003
  clade/subclade calls can differ from raw placement calls for the same entry, so `clade_assignment` keeps both.
  Placement data follow the published representative where available, with no sibling placement promoted to fill a gap.
  The crosswalk retains MR_CLD2 and MicRhoDE IDs as text and links targets in the core when present.
- **Clade and definition counts.** `v_clade_counts.n_tips` reproduces all 145 published tip counts. Record and E1
  counts use the current unique-sequence calls. The stored v1 status, function and clade counts describe earlier
  populations or source-entry assignments. The frozen inputs to `clade_function_consensus` stay with that computation.
- **Measurements.** All 262 publication links keep their assertion IDs, including 178 IDs absent from
  `tier_a_assertion`. The linked text supplies those measurement assertions. Link-level evidence basis and four
  differing assertion strings are retained on `measurement_publication`. Quantitative λmax observations keep their
  conditions and source PMIDs. Seed class `insufficient_data` is a seed vocabulary value.
- **Watchlist and genome context.** Ten watchlist keys repeat because one query can yield multiple targets. The
  primary key also includes the published target `identifier`. Four Foldseek hits carry the no-hit label
  `none(E<=1e-3)`, preserved separately from the nearest-record foreign key. Occurrence partial codes are all
  `00` and become `is_partial=0`. The existing `contig_n_genes` stays on the occurrence.

## B2 notes

- **Reconstruction inventory.** The frozen file contains 90 SQLite tables including `sqlite_sequence` and 11 views.
  The check compares the 89 published tables and all 11 views, with exact column order and row multiplicity.
  `v170_column` preserves the published spellings and ordering. Archive columns use lower-case names.
  `legacy_release_metadata` and `legacy_data_dictionary` preserve the historical objects that share names with
  current audit metadata. The check restores v1 capitalization where needed.
- **Compatibility.** The nine deprecated views read the core facts for each source entry. `compat_entry_v1`
  holds three retired fields and sparse overrides for 46 source entries. A missing override takes the projected
  value, while an explicit JSON null restores a published SQL NULL. Derived current views retain snake_case names.
- **Typed history and entry differences.** The 37 release-suffixed columns are indexed in `value_history`, with
  their original storage classes and NULLs. The superseded membership module is in
  `legacy_membership_v14.module` in the input and is also indexed there. Values outside the current schema,
  including old definition and clade counts, are retained against the original row key. `entry_divergence`
  includes the tree and model in its placement row key. `v170_row_change` records the 120 placements available
  only for a sibling entry, 30 extra rows produced by projecting a representative placement to a sibling and
  one extra projected architecture flag. These row changes affect v1 reconstruction.
- **Legacy keys.** Frozen archival tables keep their declared or observed natural keys when they are non-null
  and unique. The external-validation and holdout operating-point tables have 24 and 72 NULL thresholds,
  respectively. Those two tables use an integer key assigned in published logical key order. Numeric archival
  fields documented as 0/1 flags use checked integers. Frozen text flags retain their original storage class.
- **Curation and evidence.** One table holds 1,151 decisions across the five source tables. Spot-check row IDs
  are namespaced under 1.5.0. The v1.6.0 group targets are stored as object labels with the original
  `source_acc` cells in history. Crossref evidence and the v1.5 bibliography columns are in
  `publication_check`. `tier_a_context` keeps the published evidence references, assay context and notes,
  with remaining assertion fields recoverable via the core measurement or history.
- **Cross-file references.** The archived `MR_CLD_*` and `MR_CLD2_*` values resolve in the legacy phylogeny
  namespace. `outgroup_heliorhodopsin` and the empty clade label are published sentinels. The 160
  out-of-corpus entries in `benchmark_v2` and `holdout_assignment` are from four legacy groups
  (`N1_animal_typeII_opsin`, `N3_nonopsin_7TM_GPCR`, `N4_fragment_synthetic`, and
  `N5_frameshift_synthetic`). The 105 non-corpus accessions in `legacy_external_validation_v14` are its
  frozen independent validation set. The v1.6.0 group labels use semicolon-separated accessions, `*`,
  `[129 MRDB accessions]`, or `[12 rows]`, `[16 rows]`, `[49 rows]`, `[51 rows]`, `[57 rows]` and
  `[58 rows]`. The original publication replacement lists use semicolon-separated IDs and each ID resolves.

## B3 notes

- **Env build.** `rebuild_env_v030` opens the configured `env020_db` read-only after checking its pinned
  SHA-256. It writes one STRICT SQLite file using schema revision `env030.1`. The migration preserves
  the accessions, scan calls, placement evidence and genome cohorts. It records the base release and
  checksum alongside the original scan provenance.
- **Env records and occurrences.** `env_record` is keyed by `env_acc` and has a unique `seq_sha256`.
  `occurrence` uses the core's `(genome_collection, protein_id)` key and joins `genome` on
  `(genome_collection, genome_accession)`. The `env_acc` foreign key supplies sequence length, hash
  and `release_mrdb_acc` for the old protein rows. All 1,504 non-null `release_mrdb_acc` values link
  to identical sequences in core v2.0.0. That reference spans files and is checked during release
  testing. Strand and Boolean flags use integers. The Prodigal `partial_code` preserves which
  contig ends are truncated. The original MR_RT_003 placement weights retain their text format.
- **Genome quality.** GTDB R232 uses the core names `checkm2_completeness` and `checkm2_contamination`.
  MGnify uses `catalogue_completeness` and `catalogue_contamination` for values from its catalogue
  metadata. `quality_tool` preserves the published source label for both. `scan_parameter` uses
  `(genome_collection, key)` as in the core.
- **History and compatibility.** `mrdb_annotation_history` keeps 1,504 sets of frozen MicroRhodoDB
  status, clade, function and evidence annotations. `legacy_release_metadata` and
  `legacy_data_dictionary` retain the exact v0.2.0 metadata. The three deprecated views preserve
  their published column names and order. The lossless tests reconstruct all six published tables
  and three views as SQL queries over the Env file and compare row multiplicities, with exact numeric
  equality across SQLite INTEGER and REAL storage classes. The current dictionary covers every
  table, view and column, including the history tables.
- **Parquet.** `parquet_v200` exports one file per core table and verifies the schema, row count
  and values against SQLite. It maps INTEGER to int64, REAL to float64, TEXT to UTF-8 strings and
  BLOB to binary. It preserves declared nullability and primary-key order, writes fixed 65,536-row
  batches with Zstandard level 3, and adds no timestamps. `MANIFEST.tsv` gives the file name, row
  count and SHA-256 in file name order. A second export checks byte reproducibility by SHA-256.
- **Workflow.** Run `snakemake -s workflow/Snakefile -c 4 --use-conda all_v200` from the repository
  root. Supply `--config v170_db=… env020_db=…` when the frozen inputs are outside the checkout.
  The Parquet rule uses its own conda-forge environment with Python 3.11 and PyArrow 19.0.1. The Env
  and core SQLite builds and their tests use the workflow's main environment.
- **Verified build.** Env v0.3.0 contains 23,834 records, 25,429 occurrences and 218,953 genomes.
  All nine published v0.2.0 objects reproduced exactly. The Env file is 107,700,224 bytes and its
  SHA-256 is `e7f9c1fc67e8bcfd152c72272a70cfbe44f577c98cc39b3e2c21106f82dc46a3`.
  The 45 Parquet files contain 511,019 rows and total 11,668,507 bytes. Including the manifest, the
  export totals 11,672,672 bytes.
