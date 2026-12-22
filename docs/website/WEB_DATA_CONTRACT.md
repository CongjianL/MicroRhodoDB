# MicroRhodoDB website 2.0: static data contract (dataset v1.6.0)

Status: PR-0, corrected after owner review (CONDITIONAL PASS; see `WEB_BASELINE_AUDIT.md` sections 8-9); implemented in PR-1 by `tools/export_web_data.py`. **Normative payload shapes are the JSON Schema `web/src/data/schemas/web-data.schema.json`** (and the TypeScript types generated from it, `web/src/data/types.ts`); where the prose of sections 3-8 differs, section 10 lists the as-built deviations and the schema wins.
This document covers the topics that plan section 15 assigns to `WEB_DATA_CONTRACT.md`, `PDB_STRUCTURE_MAPPING.md`, `PHYLOGENY_DISPLAY_SPEC.md` and `EVIDENCE_AND_STATISTICS_DENOMINATORS.md`. They are consolidated here (sections 6-8) and may be split later. All counts quoted are from `baseline/pr0_db_audit.json`.

## 1. Principles

1. **Single source.** Every value shown by the website comes from:
   - the official v1.6.0 SQLite file, opened read-only, SHA-256 `379a2543...dce17f`
   - the files in `refpkg/MR_RT_003/` and the two ESMCFold2 files in `releases/v1.0/structures/` (byte-identical copies only)

   The browser does no scientific aggregation. Every count shown is precomputed by the exporter, and its SQL is recorded.
2. **Fail closed.** If the DB is missing or its SHA-256 differs, the exporter exits non-zero with `BLOCKED_DATA_SOURCE`. It never reads `site/data.js` as a data source. `site/data.js` is used only as a regression oracle in tests.
3. **No invention.** The exporter emits PDB IDs only from `protein_pdb`, functions only from `v_master` / `function_evidence`, and topology only from the treefile. Missing values stay missing, with an explicit reason.
4. **Determinism.** The same inputs and the same exporter commit produce byte-identical outputs: sorted keys, stable row order (`mrdb_acc, source_acc`), fixed float formatting and **no wall-clock timestamps in any exported file** (there is no `built_at_utc`). Provenance is carried by content-derived values only: the input SHA-256 values, the exporter git commit and a `git_dirty` flag. `export_manifest.json` lists every other output file with its SHA-256, byte size and record count; it is itself deterministic, so two runs must produce byte-identical `export_manifest.json` files. Build time, if wanted, belongs in CI logs, not in the data.
5. **Release-scoped URLs.** All payloads live under `data/v1.6.0/`. The frontend reads `data/current.json` → `{ "dataset_release": "1.6.0", "path": "data/v1.6.0/" }`, and caches are keyed by release so versions cannot mix.

## 2. Missing-value conventions

The DB uses `NULL`, `''` and sometimes literal strings with different meanings. The exporter normalizes them as follows:

| JSON form | Meaning | Example |
|---|---|---|
| `null` | Not available in the source DB for this record | `afdb_global_plddt` when `afdb_model.status='no_model'` |
| explicit enum value | A state that the DB encodes implicitly | `clade_state: "outgroup_reference_tip"` instead of `clade_id: NULL` |
| `"not_applicable"` (only in enum-typed fields) | The property does not exist for this object | resolution of a solution-NMR entry |
| field absent | Never used for payload fields. Schemas mark every field as required, with nullability declared | |

`''` from the DB is never emitted. Each column that contains `''` gets a rule in the exporter's column map, and the rule is tested.

UI copy maps these to "Not available" / "Not applicable" / "Not reported" (plan 3.3).

## 3. Layout

```text
data/
  current.json
  v1.6.0/
    manifest.json            # provenance, schema version, headline counts (section 4.1)
    summary.json             # all metrics with denominators + SQL ids (section 8)
    records-index.json       # columnar, 5,466 rows, lightweight Browse/search fields (4.3)
    accessions.json          # source_acc -> mrdb_acc, representatives (4.4)
    records/MRDB000001.json  # 5,299 files: MRDB entry with all source records (4.5)
    sequences/corpus.fasta   # 5,466 sequences, header ">source_acc mrdb_acc"; lazy (Search, bulk FASTA)
    structures-index.json    # pdb_id -> metadata + [source_acc]; AFDB/predicted summary (6)
    structures/predicted/    # A0A9X2L7U0_esmfold.pdb, B0R633_esmfold.pdb: byte copies from releases/v1.0/structures/ (6)
    evidence-index.json      # per E-level / function basis / conflict / curated lists (8)
    clades.json              # 19 level-1 entries (17 clades + 2 backbone groups) + 30 subclades (7)
    phylogeny/
      MR_RT_003.rooted.treefile   # byte copy, SHA-256 c5619697...d5ded9aef
      tips.json                   # 472 tips (7.2)
      clade_tips.json             # tip -> clade/subclade/backbone membership (7.2)
      robustness.json             # clade_robustness (54 rows) + per-clade Jaccard columns
      tree_stats.json             # node census: 472 tips, 471 internal (incl. root), 469 support labels (7.1)
      preview.svg                 # static homepage preview drawn from the same Newick (no phylotree on Home)
    publications.json        # 121 publications + 255 active links (inactive links excluded; see 4.6)
    watchlist.json           # 181 novel_family_candidate + funnel; never merged with records (4.7)
    export_manifest.json     # sha256 + bytes + row counts for every file above (not itself); no timestamps
```

Estimated sizes (raw):
- `records-index.json`: about 0.8-1.2 MB columnar. It is loaded by Browse only.
- `corpus.fasta`: about 1.9 MB.
- Record files: 1-60 KB each. P02945 is the largest because of 174 PDB entries.

Home loads only `current.json`, `manifest.json`, `summary.json` and `preview.svg`. **PR-2 as built:** Home draws the preview from the Newick itself and also loads `clades.json`, `phylogeny/tips.json`, `phylogeny/MR_RT_003.rooted.treefile` and `vocabulary.json` (about 186 KiB raw / 25 KiB gzip of data in total); it still never loads `records-index.json`, `accessions.json`, record files or sequences. See section 11.

## 4. Payload contracts

### 4.1 `manifest.json`

```ts
interface Manifest {
  schema_version: "1.1.0";              // "1.0.0" in PR-1; additive 1.1.0 in PR-2 (section 11)
  dataset_release: "1.6.0";
  website_version: string;               // e.g. "2.0.0-pr2"
  source_db: { file: "microrhododb_v1.6.0.sqlite"; sha256: string; opened_read_only: true };
  refpkg: { id: "MR_RT_003"; rooted_treefile_sha256: string; rooted_treefile_md5: string;
            db_treefile_md5: string; db_treefile_md5_refers_to: "run1.treefile" };
  exporter: { path: "tools/export_web_data.py"; git_commit: string; git_dirty: boolean; python: string };
  counts: { records: 5466; counted: 5460; mrdb_accessions: 5299; tree_tips: 472; level1_clades: 17;
            backbone_groups: 2; pdb_links: 472; pdb_entries: 438; publications: 121; active_links: 255; watchlist: 181 };
}
```

The literal numbers are validator expectations for v1.6.0, held in a test fixture. The UI never hard-codes them. It reads them from `summary.json`.

### 4.2 Enumerations (closed sets; validators reject anything else)

| Enum | Values (v1.6.0) | Source |
|---|---|---|
| `membership_status` (9) | `typeI_member_core`, `typeI_member_architecture_supported`, `typeI_member_curated`, `typeI_candidate`, `typeI_candidate_architecture_supported`, `typeI_candidate_unresolved`, `boundary_family`, `heliorhodopsin`, `decoy_or_rejected` | `status_definition` |
| `membership_group` | `member`, `candidate`, `boundary`, `outgroup`, `rejected` | `status_definition.status_group` |
| `evidence_level` | `E1`-`E5` | `v_master` |
| `func_class` (11) | `proton_pump`, `proton_pump_inward`, `anion_pump`, `sodium_pump`, `light_gated_channel`, `sensory`, `sensory_like`, `enzyme_rhodopsin`, `photoreceptor_unassigned`, `unassigned`, `unresolved` | `func_class_definition` |
| `tax_domain` | `Archaea`, `Bacteria`, `Eukaryota`, `null` (192 counted records) | `v_master` |
| `clade_state` | `confident`, `tentative`, `reference_tip_unclustered`, `outgroup_reference_tip`, `outgroup_placed`, `unassigned`, `distant` | Derived (section 7.3) |
| `link_role` | `support`, `compilation`, `context`, `conflicting_evidence`, `unresolvable_not_counted` | `assertion_publication` (active rows) |
| `afdb_status` | `ok`, `no_model` | `afdb_model.status` |
| `pdb_method` | `X-RAY DIFFRACTION`, `ELECTRON MICROSCOPY`, `SOLUTION NMR`, `ELECTRON CRYSTALLOGRAPHY` | `pdb_structure.method` |

### 4.3 `records-index.json` (Browse, universal search)

This is a columnar object, `{columns: string[], rows: any[][]}`, with one row per source record (5,466). The order is `mrdb_acc, source_acc`.

| Field | Type | Source |
|---|---|---|
| `mrdb_acc` | `string` `^MRDB\d{6}$` | `v_master` |
| `source_acc` | `string` (unique) | `v_master` |
| `is_mrdb_representative` | `boolean` | `source_acc = mrdb_accession.representative_source_acc` |
| `protein_name`, `organism` | `string` | `v_master` |
| `tax_domain` | enum or `null` | `v_master` |
| `length` | `int` | `v_master` |
| `membership_status` | enum | `v_master` |
| `membership_score` | `number` or `null` | `v_master` (shown separately from status) |
| `func_class` | enum | `v_master` |
| `evidence_level` | enum | `v_master` |
| `call_conflict` | `boolean` | `v_master` (468 true) |
| `is_engineered` | `boolean` | `v_master` |
| `counts_eligible` | `boolean` | `v_master` |
| `clade_state` | enum | Section 7.3 |
| `clade_id` | `string` or `null` | Confident clade only |
| `tentative_clade_id` | `string` or `null` | `v_master` (720 set) |
| `n_pdb` | `int` | `COUNT(DISTINCT pdb_id)` from `protein_pdb` for this `source_acc` |
| `has_afdb` | `boolean` | `afdb_model.status='ok'` |
| `helixC_motif` | `string` or `null` | `v_master` |
| `novel_family_flag` | `string` or `null` | `novel_family_flag.novel_family_hit` |

Browse "Experimental PDB" counts **source-level** links. The record page also shows the MRDB-level union and states which one is shown.

### 4.4 `accessions.json`

```ts
{ by_source: Record<string, string>;                 // 5,466 entries, source_acc -> mrdb_acc
  by_mrdb: Record<string, { representative_source_acc: string; sources: string[] /* sorted, repr first */;
                            sequence_sha256: string; first_release: string }> }   // 5,299 entries
```

Routing rules:
- `#/record/<MRDB>` focuses `representative_source_acc`.
- `#/record/<source_acc>` focuses that source and shows its MRDB siblings.
- An unknown ID shows a Not-found state.

These match the legacy `site/app.js` behavior, which the existing permalinks rely on.

### 4.5 `records/<MRDB>.json` (Protein Entry)

```ts
interface MrdbEntry {
  mrdb_acc: string; dataset_release: "1.6.0";
  representative_source_acc: string; n_source_records: number;
  pdb_union: string[];                                // distinct PDB IDs over all sources (MRDB000001: 175)
  sources: SourceRecord[];                            // representative first, then by source_acc
}
interface SourceRecord {
  // identity
  source_acc: string; source_database: "UniProt"; reviewed: boolean | null;
  protein_name: string; organism: string; organism_id: number | null; tax_domain: TaxDomain | null;
  gtdb: { taxonomy: string | null; agreement: string | null; match_level: string | null; release: string | null };
  length: number; sequence: string;                   // from protein.sequence
  exact_duplicate_of: string | null;
  // membership (kept separate from evidence)
  membership: { status: MembershipStatus; group: MembershipGroup; score: number | null;
                status_reason: string | null; boundary_subtype: string | null;
                curated_override: { rule: string | null; rationale: string | null } | null };  // only for typeI_member_curated
  // function and evidence
  function: { func_class: FuncClass; func_class_v14: string | null; evidence_level: "E1"|"E2"|"E3"|"E4"|"E5";
              function_basis: string | null; e1_representative: string | null;
              e2_ref: string | null; e2_identity: number | null; override_rule: string | null;
              call_conflict: boolean; call_conflict_detail: string | null };
  engineering: { is_engineered: boolean; wild_type_acc: string | null; counts_eligible: boolean };
  motifs: { helixC_motif: string | null; motif_class: string | null; retinal_site_residue: string | null;
            pocket_string_br: string | null; pocket_mean_plddt: number | null };
  architecture: { arch_primary: string | null; fusion_type: string | null; fusion_partner_domains: string | null;
                  flags: string[] } | null;              // null when no `structure` row (580 records)
  phylogeny: { clade_state: CladeState; clade_id: string | null; subclade_id: string | null;
               tentative_clade_id: string | null; clade_lwr: number | null; placement_call: string | null;
               is_reference_tip: boolean; tip_role: string | null };
  structures: { experimental: PdbLink[]; afdb: AfdbModel | null; predicted: PredictedModel[] };
  publications: PubLink[];                             // active links only, ordered support > compilation > context > other
}
interface PdbLink { pdb_id: string; method: PdbMethod; resolution_A: number | "not_applicable" | null;
                    title: string; ligands: string[]; has_retinal: boolean; year: number;
                    is_rep: boolean; is_highest_res: boolean; shared_with: string[] }   // other source_acc linked to the same PDB ID
interface AfdbModel { model_id: string | null; status: "ok" | "no_model"; version: number | null;
                      global_plddt: number | null; seq_match: boolean | null;
                      seq_start: number | null; seq_end: number | null; model_url: string | null }
interface PredictedModel { method: string;            // "ESMCFold2 (full)"
                          mean_plddt: number;        // 0-100 (DB predicted_structure.mean_plddt)
                          file: string;              // export path, e.g. "structures/predicted/B0R633_esmfold.pdb"
                          source_path: string;       // "releases/v1.0/structures/B0R633_esmfold.pdb" (resolved from DB pdb_file)
                          sha256: string;            // equals the frozen manifest and the copied file
                          bytes: number;
                          bfactor_scale: "fraction_0_1"; // per-residue pLDDT stored in B-factor as 0-1
                          note: string | null }
interface PubLink { publication_id: string; doi: string | null; pmid: string | null; title: string; journal: string | null;
                    year: number | null; link_role: LinkRole; counts_as_support: boolean; verdict: string;
                    caveat: string | null; evidence_basis: string | null }
```

The column-to-field map and the SQL for every field are written into the exporter and covered by golden tests against SQLite (section 9).

### 4.6 Publications

`publications.json` holds the 121 `publication` rows and the 255 active `assertion_publication` rows, with `link_role`, `counts_as_support`, `verdict` and `caveat`.
- The 7 inactive rows (`is_active=0`: 6 `not_supported`, 1 `verified_with_correction`) are not shown as support.
- They are kept in the export for audit but are filtered by default.
- Only `counts_as_support=1` rows (141) may be described as supporting evidence.

### 4.7 Watchlist isolation

`watchlist.json` = the 181 `novel_family_candidate` rows (viral_rhodopsin 138, structure_only 23, schizorhodopsin 12, bestrhodopsin 5, MerMAID 3) plus `novel_family_funnel`. Rules:
- No watchlist ID may appear in `accessions.json`. This was checked against the DB: 0 overlaps.
- No membership, evidence or function fields are attached to watchlist entries.
- The 786 `foldseek_hit` rows are not exported in PR-1. A caveat is shown: Foldseek returns at most 1,000 hits per query and database, and 9 of 10 queries hit that cap.

## 5. Sequence search contract (unchanged semantics)

The search runs in a Web Worker, reads `sequences/corpus.fasta`, and keeps exactly the legacy parameters:
- 3-mer prefilter retaining 300 candidates
- Smith-Waterman with BLOSUM62, gap open 11, gap extend 1
- top 10 hits

Golden cases are generated with the legacy `site/app.js` on the 12 CLI queries plus P02945, and the new worker must reproduce the scores and hit order. The UI labels this "similarity search over prefiltered candidates, not a membership classifier" and points to `tools/mrdb_search.py`.

## 6. Experimental and predicted structures (PDB_STRUCTURE_MAPPING)

Source SQL (authoritative). It is one link per row, and the per-record list is the array of rows for that `source_acc`:

```sql
SELECT pp.source_acc, pp.pdb_id, ps.method, ps.resolution, ps.title, ps.ligands, ps.has_retinal, ps.year
FROM protein_pdb pp JOIN pdb_structure ps ON ps.pdb_id = pp.pdb_id   -- 0 unmatched ids, so INNER = LEFT
ORDER BY pp.source_acc, pp.pdb_id;
```

Rules:
- Experimental presence = at least one `protein_pdb` row. It is **not** `structure.has_experimental_structure`, because A0A2R4S913 has PDB links but no `structure` row.
- `is_rep` / `is_highest_res` flags come from `structure.rep_pdb_id` / `highest_res_pdb_id`. If either one is ever outside the linked set, the exporter fails with `STRUCTURE_SOURCE_ANOMALY`. It does not rewrite the value. In v1.6.0 there are 0 such cases.
- `ligands` is split on `;`. RET presence is `has_retinal` from the DB. It is not inferred from the ligand string.
- Resolution `NULL` with method `SOLUTION NMR` → `"not_applicable"`. Resolution `NULL` with any other method → `null` ("Not reported").
- **No chain or residue mapping** between a PDB entry and the UniProt sequence is claimed in v2.0. Bacteriorhodopsin reference numbering is shown only where the DB provides it (`pocket_string_br`, helix-C motif).
- AFDB model: `afdb_model` only. The record shows status, version, global pLDDT, `seq_match`, residue range and `model_url`. A `no_model` record shows "No AlphaFold DB model".
- Predicted models (`predicted_structure`, 2 rows, ESMCFold2 (full), A0A9X2L7U0 and B0R633) are shown in a separate "Other predicted models" block and are loadable in Mol*.
  - Path resolution: the DB `pdb_file` (`structures/<acc>_esmfold.pdb`) is relative to the historical release directory. The exporter globs `releases/*/<pdb_file>` and requires **exactly one** match (today `releases/v1.0/`); zero or several matches fail with `STRUCTURE_SOURCE_ANOMALY`.
  - The file's SHA-256 must equal the frozen manifest (`3089c414...198a` and `e6edb539...a4b4`); otherwise the export fails.
  - The file is byte-copied to `data/v1.6.0/structures/predicted/<acc>_esmfold.pdb`; the original is opened read-only and never modified.
  - Labelling: "Predicted model (ESMCFold2), not experimental". B-factors hold pLDDT as a 0-1 fraction.
- Mol* viewer:
  - Lazily imported on the structure tab only.
  - Experimental structures load from `https://models.rcsb.org/v1/<id>/full?encoding=bcif`, falling back to `https://files.rcsb.org/download/<ID>.cif`.
  - AFDB structures load from `model_url`.
  - On failure, an error state is shown with direct links. The rest of the page keeps working.

`structures-index.json`:

```ts
{ pdb: Record<string, PdbMeta & { source_accs: string[] }>;       // 438 keys
  coverage: { pdb_source_records: 66; pdb_mrdb_entries: 58; afdb_ok: 4397; afdb_only: 4336; neither: 1064 } }
```

These counts are recomputed at export time and validated, not typed in.

**Structure-integrity gate (PR-1 G1, blocking):** for every `source_acc`, `set(record.structures.experimental[].pdb_id)` must equal the set from `protein_pdb` in SQLite. `n_pdb` must equal the size of that set. `pdb_union` must equal the union over sources. All 5,466 records are checked, not a sample.

## 7. Phylogeny and clades (PHYLOGENY_DISPLAY_SPEC)

### 7.1 Tree

- The Newick is the rooted file, byte-copied and verified by SHA-256. The root is the heliorhodopsin outgroup.
- Node census of the rooted file: 472 tips, **471 internal nodes including the root**, **469 genuine support labels**. The 2 unlabelled internal nodes are the root and a non-root 25-tip node (the former top node of `run1.treefile`); both root children are labelled (corrected in PR-1; `WEB_BASELINE_AUDIT.md` section 10.1). DB `tree_node` stores the unrooted `run1` topology (470 internal nodes, the same 469-label multiset).
- **Support provenance.** On 17 of 470 non-root internal nodes the rooted file attaches a label to a different bipartition than IQ-TREE `run1.treefile` (rerooting moved node-attached labels; `WEB_BASELINE_AUDIT.md` section 10.2). The exporter therefore also emits `phylogeny/support_audit.json` (keyed by first/last tip in Newick order) and `tree_stats.json` → `support_audit`. Which label is displayed is an owner decision for PR-4; until then no UI may present a rooted-file label on a disagreeing node without the audit caveat. **Decided in PR-4 (section 12.2): the website displays the IQ-TREE run1 label of the same bipartition on every node; rooted-file labels are audit fields only.**
- A label is shown as statistical support **only** if it is a Newick internal-node label matching `^\d+(\.\d+)?/\d+(\.\d+)?$`; it is exported unchanged and displayed as "SH-aLRT x / UFBoot y". Unlabelled nodes show no support. Parser-generated names (phylotree 2.6.0 names the root `"root"`, which is why the PoC counted 470 "named" internal nodes) are never displayed as support. `phylogeny/tree_stats.json` records 471 / 469 / 2 and the tests check it.
- Topology and branch lengths are never edited in the browser. Collapsing a clade is a display-only operation.

### 7.2 Tips and clade membership

`tips.json` has 472 entries:

```ts
{ tip: string; tip_role: "cl0.6_representative"|"anchor_characterized"|"seed"|"outgroup_heliorhodopsin"|"boundary_schizorhodopsin";
  in_corpus: boolean; mrdb_acc: string | null;          // false/null for QBQ84355, QBQ84358
  level1: string | null; subclade: string | null; backbone_group: "MR_CLD3_B01"|"MR_CLD3_B02"|null }
```

Membership is built from `clade_tip` (457 rows) and `tips.tsv`:
- `level1` = `clade_tip.clade_id` when it matches `MR_CLD3_0\d\d`
- `backbone_unassigned` → `level1 = null`, and `backbone_group = subclade_id` if it is B01/B02
- The 15 outgroup tips have no `clade_tip` row → `level1 = null`, `tip_role = outgroup_heliorhodopsin`

Validators require:
- 472 tips
- 422 tips in the 17 level-1 clades
- 8 tips in backbone groups
- 27 unclustered backbone tips
- 15 outgroup tips

### 7.3 Records vs tips (placement is not a tip)

`clade_state` per source record:

| clade_state | Rule (applied in order) | PR-0 count (all records) |
|---|---|---|
| `outgroup_reference_tip` | No `record_clade` row (the 15 heliorhodopsin outgroup tips) | 15 |
| `confident` | `v_master.clade_id` non-empty | 4,139 |
| `tentative` | `clade_id` empty and `tentative_clade_id` set | 720 |
| `reference_tip_unclustered` | `record_clade.source='reference_tip'`, no level-1 clade (backbone tips) | 27 |
| `outgroup_placed` | current `placement.clade_call='outgroup_heliorhodopsin'` | 456 |
| `unassigned` | current `placement.clade_call='unassigned'` | 105 |
| `distant` | current `placement.clade_call='tentative'` with no `tentative_clade_id` (`placement_call='distant_tentative'`) | 4 |
| **Total** | | **5,466** |

The PR-0 counts come from a read-only probe. The exporter recomputes them and checks the sum.

Display rules:
- Placed records (`record_clade.source='placement'`, 4,996) are never drawn as tips.
- The tree may show them only as an aggregated "N placed records" annotation on a clade, with a link to filtered Browse.
- PR-4 amendment (owner decision, section 12.3): for one record at a time (`#/phylogeny?placement=MRDB…`) the explorer may highlight the record's current `placement.best_edge` reference branch. No tip or branch is added and no position along the branch is drawn.
- Only `placement.is_current=1` (MR_RT_003) is used.

### 7.4 `clades.json`

There are 19 level-1 entries, each with `kind: "clade" | "backbone_group"`, and 30 level-2 subclades.

Level-1 fields from `clade`:
- `name`, `naming_basis`, `n_tips`, `ufboot`, `sh_alrt`
- the `dominant_*` columns
- `e1_classes_tips`, `n_records_assigned`, `n_E1`
- `consensus_status`, `e1_function_consensus` (v1.6.0 recomputed, plan 8.3)
- `jaccard_run2/3`, `jaccard_midpoint_rooting`, `min_cross_replicate_jaccard`
- confident and tentative record counts (computed)

UI copy: "17 level-1 clades and 2 backbone groups". A robustness caveat is shown when `min_cross_replicate_jaccard < 0.8` or `consensus_status='mixed'` (MR_CLD3_017: mixed, Jaccard 0.52). The threshold is a display rule. It is not a scientific reclassification.

## 8. Statistics and denominators (EVIDENCE_AND_STATISTICS_DENOMINATORS)

Each metric in `summary.json` has the form:

```ts
{ id: string; label: string; value: number; denominator: { id: "all_records"|"counted_records"|"mrdb_accessions"|"tree_tips"|"pdb_entries"|"watchlist"; value: number };
  inclusion: { engineered: "included"|"excluded"; watchlist: "excluded" }; sql: string; dataset_release: "1.6.0" }
```

Default denominators:
- Membership composition: all 5,466 records (plan 10.1).
- Evidence composition: counted records (5,460, engineered excluded), with a toggle for the 5,466 total. Example: E1 = 88 counted / 91 total.
- Function and taxonomy: counted records.
- Structure coverage: source records and MRDB entries, reported separately.
- E1-E5 are labeled evidence types, never probabilities. Membership status and evidence level are never combined into one scale.

## 9. Validation required in PR-1 (Gate G1)

1. The `source_acc` set equals `v_master`: 5,466, no additions or omissions. `mrdb_acc` values number 5,299. Counted records number 5,460.
2. `accessions.json` equals `accession_map` row for row. The representatives equal `mrdb_accession`.
3. The structure-integrity gate (section 6) passes on all records. PDB metadata equals `pdb_structure`.
4. The 472 tips, the 7.2 tallies, `clade_state` summing to 5,466, and the 19 + 30 clade rows all match the DB and refpkg.
5. Every `summary.json` value is recomputed independently in pytest from SQLite. Section 1.3 baselines are fixtures.
6. Every legacy `site/data.js` column that maps to the new export (39) agrees cell by cell under the exact rules of section 9.1. This is a regression oracle, read only in tests.
7. The watchlist and the corpus are disjoint.
8. JSON Schema validation runs on every payload. A second export (same inputs, same commit) into a fresh directory reproduces every output file, including `export_manifest.json`, byte for byte. No exported file contains a wall-clock timestamp.
9. Frozen files (`releases/**`, `refpkg/MR_RT_003/**`) are unchanged against `baseline/frozen_sha256_fab9182.txt`, and the DB SHA-256 is unchanged after export.

### 9.1 Legacy oracle: exact allowed transformations

Default rule: **strict equality of value and type** (string = string, int = int). This applies without exception to accession identifiers (`mrdb_acc`, `source_acc`, `wild_type_acc`, `exact_duplicate_of`, `e1_representative`, `e2_ref`, `afdb_model_id`), categorical assignments (`membership_status`, `func_class`, `func_class_v14`, `evidence_level`, `motif_class`, `tax_domain`, clade and subclade IDs and names) and scientifically discrete fields (`length`, `retinal_site_residue`, `helixC_motif`, `pocket_string_br`, `call_conflict_detail`, `function_basis`, `status_reason`, `override_rule`, `novel_family_flag`, `gtdb_taxonomy`, `protein_name`, `organism`). There is no numeric tolerance and no generic blank/NULL equivalence.

The only permitted transformations between the legacy value `L` and the new export value `N`:

| # | Columns | Rule |
|---|---|---|
| T1 | `membership_score` (k=3), `afdb_global_plddt` (k=1), `e2_identity` (k=3) | `L == float(numpy.round(N, k))` (legacy used pandas `Series.round`; for `e2_identity` the DB value is first coerced with `float()`). `N` is the full-precision DB value. `L is None` iff `N is None` |
| T2 | 0/1 integer flags: `call_conflict`, `is_engineered`, `counts_eligible`, `reviewed`, `is_mrdb_representative` | `L in (0, 1)` and `bool(L) == N` when the new field is boolean; otherwise strict |
| T3 | `clade_id`, `subclade_id` (the only columns where the DB holds `''`: 1,312 and 1,741 cells) | `L == ''` iff `N is None`; non-empty values strictly equal |
| T4 | `clade_confidence` (legacy-only) vs new `clade_state` | `confident`→`confident`, `tentative`→`tentative`, `none`→ any of `outgroup_reference_tip`, `reference_tip_unclustered`, `outgroup_placed`, `unassigned`, `distant` |
| T5 | `is_mrdb_representative` | `L == int(source_acc == mrdb_accession.representative_source_acc)` and equals the new `is_representative` |
| T6 | Row order | Legacy order is `ORDER BY mrdb_acc, source_acc`; records are matched by `source_acc`, and the set must be equal |
| T7 | Publications | Legacy `pubs[source_acc]` lists equal the new active links in order (`source_acc`, `counts_as_support DESC`, `year`), with `pmid` as the string of the integer and `year` as int |

Any other difference fails the test. PR-0a strict check: 0 mismatched cells (`baseline/pr0a_corrections.json`).

## 10. PR-1 as-built deviations from the PR-0 prose

All deviations are additive or make a type explicit; none changes a scientific value. Each is enforced by the schema and by `tests/test_web_export.py`.

| Area | PR-0 prose | As built (PR-1) | Reason |
|---|---|---|---|
| Empty strings | generic missing-value rules | `EMPTY_STRING_RULES` in the exporter lists every DB column holding `''`: `v_master.clade_id`/`subclade_id` → `null` (meaning carried by `clade_state`), `pdb_structure.ligands` → `[]`, `structure.fusion_partner_domains` → `null`, `clade_function_consensus.E1_classes` → `null`. Any other `''` aborts the export (`CONTRACT_VIOLATION`); no exported JSON contains `""` | fail closed |
| `PdbLink.year` | text | integer parsed from `pdb_structure.year` | typed |
| `PdbLink` / `PdbIndexEntry` | — | `ligands` is a list split on `;`; NMR `resolution_A` = `"not_applicable"`; `is_rep`, `is_highest_res` from `structure.rep_pdb_id` / `highest_res_pdb_id` (`false` when a PDB-linked record has no `structure` row); `shared_with` = other source accessions linked to the same PDB ID | explicit |
| `gtdb.agreement` | string | number (DB REAL) | typed |
| `architecture` | nullable | always an object with `has_structure_row` | records without a `structure` row are explicit |
| `membership.curated_override` | free text | `{rationale: membership.status_reason, source}` for the 4 `typeI_member_curated` records; `function.override_rule` stays as in the DB (null for these 4) | no invention |
| Publication order | by role | `counts_as_support DESC, year, publication_id, assertion_id` (legacy order plus deterministic tie-breaks) | determinism; legacy oracle T7 compares per-source multisets and the (support, year) key order |
| `LinkRole` enum | active roles | adds `dropped`, `replaced`, used only in `publications.json` → `inactive_links` (7 links, never support) | audit trail |
| Record fields | — | added `release_added`, `is_current`, `lineage`, `novel_family_flag` object (`hit`, bits, e-value), `phylogeny.placement` object, `clade_function_source`, `function.v160_change`, `call_conflict_exact`, `exp_class`, `clade_function` | complete v_master/DB coverage |
| UniProt cross-reference strings | — | `protein.pdb`/`kegg`/`refseq` are **not** exported; PDB IDs come only from `protein_pdb` | principle 3 |
| Floats | "fixed formatting" | full-precision DB value, Python `repr` (shortest round-trip); rounding is a display concern | lossless, deterministic |
| New files | — | `phylogeny/support_audit.json`, `phylogeny/tree_stats.json` (support census and audit counts), `phylogeny/preview.svg` | section 7.1 |
| `export_manifest.json` | — | every other file under the output root (path, sha256, bytes, records), exporter commit and `git_dirty`, DB SHA-256; no timestamps | principle 4 |
| Exit codes | `BLOCKED_DATA_SOURCE` | 2 `BLOCKED_DATA_SOURCE` (DB missing/SHA mismatch, refpkg input mismatch), 3 `STRUCTURE_SOURCE_ANOMALY` (predicted file not uniquely resolved or SHA mismatch), 4 `CONTRACT_VIOLATION` (any invariant, including refusing to replace a directory that is not a previous export) | fail closed |

## 11. Schema 1.1.0 (PR-2, additive)

PR-2 needed three things the 1.0.0 export did not provide. All changes are additive; no 1.0.0 field changed name,
type or value, and no scientific value changed. `tests/test_web_export.py` (33 tests) and the JSON Schema enforce them.

| Area | 1.0.0 | 1.1.0 | Reason |
|---|---|---|---|
| `records-index.json` columns | 25 | 46: 21 columns appended after the 1.0.0 columns, same order: `membership_group`, `retinal_site_residue`, `function_basis`, `func_class_v14`, `motif_class`, `call_conflict_detail`, `wild_type_acc`, `exact_duplicate_of`, `e1_representative`, `clade_name`, `tentative_clade_name`, `gtdb_taxonomy`, `afdb_model_id`, `afdb_global_plddt`, `e2_ref`, `e2_identity`, `override_rule`, `pocket_string_br`, `status_reason`, `lineage`, `pdb_ids` (list of source-level PDB IDs) | Browse must filter on and export every legacy TSV field (39 legacy columns) without fetching 5,299 record files. Values are identical to the record files, full precision (`test_records_index_v11_columns_cover_legacy_tsv`) |
| `clades.json` → `level1[].support_audit` | `db_label`, `rooted_file_label`, `iqtree_run1_label`, `db_matches_iqtree_run1` | adds `iqtree_run1_sh_alrt`, `iqtree_run1_ufboot` (numbers parsed from the run1 label of the same bipartition) and `iqtree_run1_meets_support_thresholds` | The UI displays corrected support from numbers, never from the rooted-file labels; the threshold flag is computed once in the exporter |
| `clades.json` top level | — | `clade_rule` (the MR_CLD3 rule copied from `pipeline/v150/define_clades.py` PRIMARY/SUB and `refpkg/MR_RT_003/README.md` item 4: level-1 5-100 tips, subclade 3-40 tips, SH-aLRT >= 80 and UFBoot >= 95, both inclusive) and `support_display` (which field to show and why) | Reporting only. The rule is never used to redefine or reclassify clades. With it, exactly one level-1 clade fails: MR_CLD3_017, run1 SH-aLRT 50.3 / UFBoot 72 (frozen DB label 100/100), retained as a legacy v1.6.0 assignment |
| New file `vocabulary.json` | — | `membership_status` (9 rows from `status_definition`: status, group, is_member, is_candidate, v1.4 label, definition), `func_class` (11 rows from `func_class_definition`), `evidence_level` (E1-E5 parsed from `data_dictionary` `function_evidence.evidence_level`, with the source text), `clade_state` (7 exporter definitions, section 7.3), `evidence_note` | Labels and definitions shown in the UI come from the DB, not from UI literals. Counts are omitted (they live in `summary.json`) |
| `manifest.website_version` | `2.0.0-pr1` | `2.0.0-pr2` | Release label |

Not changed: record files, `accessions.json`, `summary.json` metrics and distributions, sequences, structures,
publications, watchlist, phylogeny files, `export_manifest.json` format, determinism rules, exit codes.

## 12. Schema 1.2.0 (PR-4, additive)

PR-4 (Phylogeny & Clade Explorer) needed the full node table of the rooted tree with corrected support, the mapping
from DB edges to rooted branches, and per-clade display aids. All changes are additive; no 1.1.0 field changed name,
type or value, and no scientific value changed. No inference was run and no clade was re-derived.
`tests/test_web_phylogeny.py` (gate G4, 21 tests, independent Newick parser and bipartition code),
`tests/test_web_export.py` (33 tests) and the JSON Schema enforce them.

### 12.1 New and extended files

| File / field | Content | Source |
|---|---|---|
| `phylogeny/explorer.json` | `nodes[]` (471 internal nodes incl. root, in rooted preorder over all 943 nodes: `pre`, `internal_index`, `parent`, `length`, `n_tips`, `first_tip`, `last_tip`, `is_root`, `rooted_label`, `run1_label`, `sh_alrt`, `ufboot`, `label_agrees`, `root_split_shared`, `support_displayed`, `is_outgroup_root_child`, `clade_mrca[]`, `subclade_mrca[]`); `tips{}` (472, keyed by accession: `pre`, `length`, `mrdb_acc`, `in_corpus`, `tip_role`, `level1`, `subclade`, `backbone_group`, `unclustered_backbone`, `organism`, `protein_name`, `tax_domain`, `phylum`, `helixC_motif`, `func_class`, `evidence_level`, `clade_state`, `func_class_v14`, `subfamily_v14`, `annotation_source`); `edge_map{}` (941 DB `tree_edge.edge_id` → rooted preorder indices); `root_split`; `meta` (tree id, method, model, run1 log-likelihood, rooting, tip-role counts, file SHA-256s, display rules, placement status counts, DB edge-length deviation) | frozen rooted treefile (topology, lengths), `run1.treefile` (support), `tips.tsv`, `tips_annot.tsv`, `MR_CLD3_tips.tsv`, DB `tree_node`/`tree_edge`/`placement`, `v_master` |
| `phylogeny/run1.treefile` | byte copy of `refpkg/MR_RT_003/tree/run1.treefile` (SHA-256 `a7fe22920c6d663a8eeee04678ae5a336760c7d38b0ea4bd9af1f37a8913db0e`, also in `explorer.json` → `meta.support_source`; byte equality is tested) | refpkg |
| `phylogeny/MR_RT_003.rooted.run1-support.DERIVED.nwk` | the frozen rooted Newick with internal-node labels replaced by the run1 label of the same bipartition. Topology, tip names, tip order and every branch-length string are copied byte-for-byte; the root and the ingroup root child are unlabelled. 17 labels differ from the frozen file | derived; never authoritative |
| `phylogeny/MR_RT_003.rooted.run1-support.DERIVED.README.txt` | what the derived file is, why, the rules, both source SHA-256s, its own SHA-256 and the 17 changed nodes | derived |
| `clades.json` → `level1[]` and `subclades[]` | `mrca_node` (preorder index of the MRCA of the frozen tip set; the exporter fails if the tip set is not a clade of the rooted tree), `placement_counts` (`basis` + counts of current placements by `clade_call_qc`, or by `subclade_call` for subclades and backbone groups), `n_reference_tips_in_corpus` | DB `placement`, refpkg TSVs |
| `clades.json` → `level1[]` only | `e1_anchors[]` (E1 records with `v_master.clade_id` = this group; reference tips first, then MRDB accession), `representatives[]` (up to 12; deterministic rule in top-level `representative_rule`; display aid only) | `v_master`, `tips.tsv` |
| `manifest.website_version` | `2.0.0-pr4` | release label |

The refpkg input list now includes `tips_annot.tsv` (checked against the treefile tip set and `tips.tsv` roles).

### 12.2 Support decision (owner-approved)

- Displayed support for an internal node = the SH-aLRT/UFBoot label of the **same bipartition** in IQ-TREE
  `run1.treefile` (the release tree before rerooting). Topology and branch lengths are those of the frozen rooted file.
- On 17 of 470 non-root internal nodes the frozen rooted-file label belongs to a neighbouring bipartition (a one-step
  shift along the path from the outgroup root to the former run1 top node). These labels are kept as audit fields
  (`rooted_label`, `label_agrees = false`) and are never displayed as support.
- The two root branches form one unrooted bipartition (DB edge `E0397`). Its run1 label (98.8/100) is displayed once,
  on the outgroup root child (`support_displayed`); the ingroup root child and the root show no support.
- MR_CLD3_017 (MRCA preorder 744, internal index 372, 100 tips): run1 SH-aLRT 50.3 / UFBoot 72, below the
  SH-aLRT >= 80 / UFBoot >= 95 rule. The frozen DB and rooted-file label 100/100 is unchanged and shown as an audit
  field. Membership is retained as a legacy v1.6.0 assignment; the rule is reported, never applied.
- All 30 subclades meet the rule under run1 support (minimum SH-aLRT 82.2, MR_CLD3_009.01; minimum UFBoot 96,
  MR_CLD3_006.02).

### 12.3 Placements on the explorer

- `edge_map` maps every DB `tree_edge.edge_id` (= jplace `edge_num` on unrooted run1) to the rooted node(s) whose
  parent branch has the same bipartition: 941 entries, 0 missing, exactly one (the root split) mapping to two branches.
- A placement is displayed only as the highlight of its `best_edge` branch, with its stored statuses unchanged
  (`clade_call_qc`, `subclade_call`). The position along the branch (`distal_length`) is not stored in v1.6.0 and is
  never drawn. Placements are never added as tips.
- DB `tree_edge.length` differs from the frozen/run1 branch lengths by up to 0.0039705737
  (`meta.db_edge_length_max_abs_diff`); DB lengths are not used for display.

Not changed: record files, `accessions.json`, `records-index.json`, `summary.json`, `vocabulary.json`, sequences,
structures, publications, watchlist, the existing phylogeny files, `export_manifest.json` format, determinism rules,
exit codes.

## 13. Schema 1.3.0 (PR-4a, additive)

PR-4 showed `placement_counts` on clade pages next to "records assigned". For subclades and backbone groups the
placement counts grouped by `subclade_call` mixed placements that passed pendant QC with placements that did not, so a
reader could take, for example, 480 placements in MR_CLD3_017.02 for 480 members (the formal count is 311). PR-4a adds
the formal assignment counts, the breakdown by call and QC, and the backbone placement-only records. All changes are
additive; no 1.2.0 field changed name, type or value (the old `placement_counts.counts` is kept), and no scientific value
changed. `tests/test_web_pr4a.py` recomputes everything from the read-only DB.

### 13.1 Formal assignment rule (restated from `pipeline/v150/record_clades.py`)

A record's clade (`record_clade` / `v_master.clade_id`) is either reference-tip membership, or a current MR_RT_003
placement whose `clade_call` is `assigned` (LWR >= 0.9) **and** whose `placement_qc` is `ok` (LWR-weighted pendant <= 1.0,
`PENDANT_MAX` in `placement_assign.py`). Subclades use `subclade_call` the same way. A backbone subclade call (B01/B02)
without a level-1 clade becomes the record's level-1 group. A placement with call `assigned` but
`placement_qc = long_pendant` is a placement only: at level 1 it is the tentative record (`clade_call_qc =
distant_assigned`, `tentative_clade_id`); for subclades and backbone groups it has no formal assignment.

### 13.2 New fields

| File / field | Content |
|---|---|
| `clades.json` → `level1[]`, `subclades[]` → `assignment_counts` | `basis`, `reference_tips`, `placements` (call assigned and QC ok), `total` (= `v_master` rows with this `clade_id`, or `subclade_id` for subclades), `placements_assigned_call_failing_qc` |
| `… → placement_counts.call_field` | `clade_call` (level-1 clades) or `subclade_call` (subclades, backbone groups) |
| `… → placement_counts.by_call_and_qc` | `{call: {placement_qc: n}}` over current placements in the group |
| `… → placement_only_records` | backbone groups: list of placements with `subclade_call = assigned` that fail pendant QC (`source_acc`, `mrdb_acc`, `subclade_call`, `clade_call_qc`, `placement_qc`, `lwr_weighted_pendant`, `best_lwr`, `subclade_lwr`, `clade_state`); `null` for every other group |
| `clades.json` → `level1[].e1_anchors[]`, `representatives[]` → `is_engineered` | `v_master.is_engineered`, so the UI can say why an E1 record is not counted |
| `manifest.website_version` | `2.0.0-pr4a` |

The exporter fails if, for any group, the formal tip count differs from `n_reference_tips_in_corpus` or the formal
placement count differs from the number of placements with call `assigned` and `placement_qc = ok`.

### 13.3 The two reconciliations PR-4 left open

- **Backbone groups, 97 placements vs 94 formal placement assignments.** 97 current placements have `subclade_id`
  B01 (93) or B02 (4); all have `subclade_call = assigned` and `clade_call_qc = unassigned`. 94 pass pendant QC
  (B01 93, B02 1: A0A2P6NRH4) and are formal assignments. The other 3 (B02: A0A2P6MQ02 / MRDB002347, A0A2P6NAG6 /
  MRDB002348, A0A2P6NFX8 / MRDB002350; LWR-weighted pendants 1.734, 1.424, 2.111) are `long_pendant` and have no
  record clade (`clade_state = unassigned`). They are listed on the B02 page as placement-only records; no assignment
  is invented. Formal totals: B01 97 = 4 tips + 93; B02 5 = 4 tips + 1.
- **MR_CLD3_009, 12 E1 source records vs 11 counted.** All 12 have `v_master.clade_id = MR_CLD3_009` and
  `evidence_level = E1`; A0A8X6EH36 (MRDB003178) is an engineered construct (`is_engineered = 1`,
  `counts_eligible = 0`) and is excluded from `clade.n_E1` = 11, like every engineered construct in official counts.
  Every other group has as many E1 records as its `n_E1`.

Not changed: record files, `accessions.json`, `records-index.json`, `summary.json`, `vocabulary.json`, sequences,
structures, publications, watchlist, phylogeny files, `export_manifest.json` format, file count (5,317 exported files
plus the manifest), determinism rules, exit codes.

## 14. Schema 1.4.0 (PR-5, additive)

PR-5 adds the data behind the Statistics, Evidence, Downloads, Methods and Citation pages. All changes are additive:
no 1.3.0 field changed name, type or value, no metric or distribution value changed, and no classification, function,
clade or membership score changed. Compared with the PR-4a export, exactly one file was added (`downloads.json`) and four
files changed only by additions or version strings (`summary.json`, `evidence-index.json`, `manifest.json`,
`export_manifest.json`; the derived-tree README now says schema 1.4.0). `tests/test_web_pr5.py` replays every stored SQL
against the read-only DB.

### 14.1 New fields

| File / field | Content |
|---|---|
| `summary.json` → `metrics[]` | `members_candidates` (4,468), `clade_confident_members_candidates` (3,821), `records_with_afdb_counted` (4,391), `records_with_pdb_counted` (61), `novel_family_flag`, `foldseek_hits` (786) |
| `summary.json` → `distributions[]` | `membership_status_counted`, `ncbi_phylum_counted`, `motif_class_counted`, `helixC_motif_counted`, `length_bin_counted` (25-residue bins), `function_basis_category_counted`, `clade_state_members_candidates` |
| `summary.json` → `distributions[].derivation` | Optional. Present only when the stored SQL returns raw input that is reduced in Python; currently only `ncbi_phylum_counted` (phylum = the lineage name tagged `(phylum)`; `null` = no phylum-ranked taxon) |
| `summary.json` → `crosstabs[]` (new key) | `evidence_by_membership_group_counted`, `evidence_by_basis_category_counted`: `{id, label, row_field, col_field, sql, cells[{row, col, value}], total, denominator, dataset_release}`; each sums to `counted_records` (5,460) |
| `evidence-index.json` → `validation` | The stored LOCO / audit tables shown on the Evidence and Methods pages |
| `downloads.json` (new file) | `release` (tag, URL, `release_date`, `license` exactly as stored), `release_files[]` (39: path, sha256, bytes, `in_git_at_tag`, URL, distribution; only the SQLite DB is not in git), `refpkg_files[]` (37, from `refpkg/MR_RT_003/SHA256SUMS`), `repository_documents[]`, `website_derived[]`, `citation` (parsed from `CITATION.cff`; `doi` is null), `maintenance_placeholders[]`, `release_history[]`, `version_note` |
| `manifest.website_version` | `2.0.0-pr5` |

The exporter fails if any distribution or crosstab does not sum to its denominator or a crosstab has an `UNMAPPED` key.
`export_manifest.json` is linked from Downloads but never loaded by the browser.

### 14.2 Licence and date fields are copied, not reconciled

`release.license` is the stored string "CC BY 4.0 (data); MIT (code)". `release.release_date` (DB metadata) and
`CITATION.cff` `date-released` are shown with their sources; the website does not pick one. (Superseded for
v2.0.0 by section 18: the release date is `CITATION.cff` `date-released` and the DB date is `database_built`.)

Resolved 2026-10-24 (MD-1, MD-2 in `release_blockers.json`): `LICENSE` now states CC BY 4.0 for data and MIT for
code, and `CITATION.cff` `date-released` was corrected from 2026-10-09 to 2026-10-10, so the two dates agree.

## 15. PR-5a corrections (no schema or data change)

PR-5a changes no exported file, schema version, metric, distribution, denominator, evidence definition or membership
classification. It corrects how the website links statistics and search results to Browse, and how statistics are
reconciled.

- **Browse population `group=member_candidate`.** New Browse group value "Members + candidates" = records whose
  `membership_group` is `member` or `candidate` (4,468 with `eng=1`). It exists so that the
  `clade_state_members_candidates` statistic (denominator `members_candidates`) has an exact Browse equivalent.
- **Drilldown rule** (`web/src/lib/drilldown.ts`). A Statistics or Home link opens Browse with the category filter AND
  the population of the statistic's own `denominator.id`: `all_records` -> `group=all&eng=1`; `counted_records` ->
  `group=all` (engineered hidden; equals `counts_eligible = 1`); `members_candidates` -> `group=member_candidate&eng=1`.
  Any other denominator, or a filter that would leave the population, produces no link.
- **Search -> Browse** (`browseOptions` in `web/src/features/search/textSearch.ts`). Clade, subclade, PDB, motif and
  function queries map to their structured Browse filters (`clade`, `clade`+`tent`, `sub`, `pdbid`, `motif`, `func`);
  the Browse free-text filter is offered last. Each option is evaluated with the real Browse filter and compared with
  the complete set of text-search hits; "the same records" is stated only when the accession sets are identical.
  For MR_CLD3_017: formal assignments 1,646 (not the same set); including tentative placements 2,243 = the search set.
- **Keyed reconciliation** (`web/scripts/summary_reconcile.py`, browser `reconcile()` in `web/src/lib/stats.ts`).
  Distributions and crosstabs are compared as complete keyed mappings (null category included, duplicate keys
  rejected, keys present on one side only rejected even with value 0). 57 items are SQL-replayed (34 metrics,
  21 distributions incl. `ncbi_phylum_counted` with its stored derivation regex, 2 crosstabs) and 1 item (`tip_role`,
  no SQL) is derived independently from `refpkg/MR_RT_003/tips.tsv`.
- **Drilldown golden.** `tests/data/web_drilldown_golden_v160.json` (453 sets: n and SHA-256 of sorted source
  accessions) is generated from the frozen SQLite by `web/scripts/pr5a_drilldown_golden.py`.

## 16. Habitat sidecar (PR-7c.2, additive; core schema stays 1.4.0)

PR-7c.2 adds `data/v1.6.0/habitat/` (5,301 files) and changes no other exported file. For the same repository
state, a `--no-habitat` export is byte-identical to the output of the 361039e exporter, and the default export
differs from it only by the new `habitat/` files and by `export_manifest.json`, which lists them. (As before,
exports made at different commits differ in their commit-dependent fields: the exporter fields of `manifest.json`
and the commit-pinned URLs in `downloads.json`.) The sidecar has its own schema,
`web/src/data/schemas/habitat.schema.json` (habitat schema 1.0.0), with generated types in
`web/src/data/habitatTypes.ts`.

- **Source.** `tools/habitat_export/build.py`, called by the exporter, reads only the accepted PR-7c.1a tables in
  `docs/website/pr7c1/` (record availability, evidence, coverage summary, retrieval manifest, literature evidence).
  Their SHA-256 values are pinned in `tools/habitat_export/contract.json`; a missing or changed input stops the export
  with `BLOCKED_HABITAT_SOURCE` (exit code 5). The SQLite database and the network are not used. Habitat data are
  displayed, not reclassified: grades, statuses, flags and values are copied verbatim.
- **Files.** `habitat/records/<MRDB>.json` (one per MRDB accession; one entry per source record, representative
  first), `habitat/summary.json` (release-level counts with explicit denominators, cross-checked against the audit
  coverage summary) and `habitat/manifest.json` (audit id/version/commit, pinned input hashes, cache hash, evidence-ID
  rules, SHA-256 and size of every other habitat file).
- **Items.** Only display roles are exported, in four groups: `physical` (MIxS env_*, isolation source, non-standard
  habitat fields, literature isolate and rejected statements), `host` (host, host detail), `collection` (geography,
  date, depth, material, environmental-sample flags) and `organism_context` (organism-level literature context).
  Each item keeps its evidence ID, evidence source, entity accession, field, role, value status, verbatim value,
  OLS-verified ENVO IDs and provenance URLs. A null item value means the field is present with an empty string
  (principle: no empty strings are exported).
- **Quarantine.** An item whose value carries an ENVO ID that OLS did not find, or a bare digit string in a MIxS
  env_* role, has `quarantine` set and is never linked as an ontology term (14 items, 7 records).
- **No sample link.** `sample_link = "none"` (18 records, `db_chain_status = NO_LINK`) means no INSDC or sample record
  could be checked; missingness is then `no_traceable_sample_link`, never "not reported in the linked sample records".
- **Evidence IDs.** All HE and HL identifiers are recomputed during export (rules in `habitat/manifest.json` and
  `docs/website/pr7c1/habitat_field_dictionary.md` section 3, including the literal `None` rule for null fields).
- **Loading.** The website fetches one habitat file per record view, lazily; no other page requests `habitat/`.

## 17. Dataset v2.0.0 (PR C part 2; no payload shape change, schema stays 1.4.0)

The website moves to dataset release v2.0.0 (`data/v2.0.0/`). Payload shapes are unchanged; `const` values move
from `1.7.0` to `2.0.0`, and `vocabulary.json` `evidence_level_source.table` is now `evidence_level_definition`.

- **Inputs.** The core file `releases/v2.0.0/db/microrhododb_v2.0.0.sqlite` (SHA-256 `ba05fcac...6cca`) and the
  audit file `microrhododb_v2.0.0_audit.sqlite` (`dbcb1e8e...c14d`), both read-only and checksum-verified; the audit
  file is passed explicitly (`--audit`, `MRDB_AUDIT200` or `MRDB_AUDIT`, default beside the core file) and must name
  the core file's SHA-256 in its `release_metadata`. The exporter reads core tables directly (`record`,
  `source_entry`, `membership`, `function_call`, `clade_assignment`, `measurement_publication`, `source_entry_pdb`,
  ...); it reads no compatibility view or table (`v_master`, `v_counted`, `v_typeI_*`, `compat_entry_v1`, ...).
  Audit-only data shown on the site: superseded per-entry values (`value_history`, e.g. `func_class_v14`), the blind
  audit and LOCO tables, clade robustness and the novel-family funnel.
- **Counting unit.** A record is one unique sequence (MRDB accession). Every statistic in `summary.json` counts
  records: 5,299 records, 5,293 counted. The metrics `source_entries` (5,466) and `source_entries_counted` (5,460)
  give the UniProtKB source-entry counts beside them. `records-index.json` keeps one row per source entry (5,466);
  all rows of a record carry the record's calls, and `is_mrdb_representative` marks the one row per record that the
  record-level recounts use.
- **Drilldowns.** Statistics, Home and clade links open Browse with `unique=1` (representative source entry of each
  record), so a link opens exactly the counted records. Without `unique=1`, Browse lists source entries.
- **Record filters in Browse.** With `unique=1` each row stands for its record, so the PDB, PDB-ID, AlphaFold DB
  and publication filters match when any source entry of the record has the link (58 records with a PDB entry,
  4,293 with an AlphaFold DB model, as on Statistics). Without `unique=1` they test the source entry itself. The
  Evidence page explorer and conflict list likewise show one row per record (representative source entry), with
  the publications of all its source entries.
  In record mode the PDB, AlphaFold DB and publication cells and sorting use the same record-level union and name
  the source entries that hold the links; the TSV keeps the representative's per-entry columns and appends
  `record_n_pdb`, `record_pdb_ids`, `record_pdb_sources`, `record_has_afdb`, `record_afdb_sources`,
  `record_n_support_links` and `record_support_sources`.
- **Clades.** `clades.json` `n_E1` counts counted E1 records formally assigned to the group (engineered constructs
  excluded; MR_CLD3_009 = 10, MR_CLD3_009.02 = 5). `representatives` lists each record at most once.
  `e1_classes_records` is the frozen consensus breakdown (`clade_function_consensus.e1_classes`, or the explicit
  value in `audit.value_history`), equal to v1.7.0 for all 49 groups (30 with a breakdown, 19 null).
- **Record pages.** The function call, membership and clade assignment are shown as the record's (one call per
  record, ADR 0005), with the assayed source entry named next to an E1 basis. The phylogeny section shows the
  record's assignment (via a placement, or via the representative's reference tip) apart from whether the selected
  source entry is itself a tip; placement claims appear only when the record has a placement.
- **Policy text.** `evidence-index.json` `function_conflict_rule` / `engineered_policy` and `watchlist.json`
  `caveat` are the frozen v1.6.0 release-metadata strings (`audit.legacy_release_metadata`, release `1.6.0`), as
  the v1.x exporter read them; pages quote them as historical text next to a plain summary.
- **Per-entry pointers.** `exact_duplicate_of` (the representative, for non-representative entries) and
  `e1_representative` (the representative if it was assayed, otherwise the first assayed source entry) are derived
  from the record; v1.7.0 stored them per entry.
- **Frozen computations.** `clade_function_consensus.n_E1` counts E1 source entries (v1.6.0 computation); the clade
  page shows it as "E1 source entries (consensus)" next to the record count.
- **Downloads.** `downloads.json` `release_files` lists the seven v2.0.0 release assets pinned in BINARIES.md, in
  table order: the sequences FASTA (`tools/export_sequences_fasta.py`, one entry per record), the core and audit
  files, the Parquet archive, both data dictionaries and Env v0.3.0. The Database section offers all seven; the website
  does not read the Env file.
- **Identification** stays on v1.7.0 (bundle, reference sets, HMMs, server health and verdict files).
- **Crosswalk.** Every value that differs from the v1.7.0 site is explained by the record unit or by the record-level
  E1 call of MRDB001659 and MRDB001838 (ADR 0005). Per-entry differences are listed in
  `tests/data/web_record_changes_v200.json`, recomputed by `web/scripts/record_changes_v200.py`.

## 18. Schema 1.5.0: release date and database build date (PR C, additive)

v2.0.0 is dated by its publication day, not by the day its database was built. The core file is unchanged: its
`release_metadata.release_date` (2026-12-13) is the build date, and no SHA-256 pin changes.

- **`release_date`** in `manifest.json` and `downloads.json` `release` is `CITATION.cff` `date-released`, the
  publication day. Home, the footer, About, Citation, browse selection manifests and Downloads show it.
- **`database_built`** (new, required, `YYYY-MM-DD`) in `manifest.json` and `downloads.json` `release` is the core
  file's `release_metadata.release_date`. The footer (under Source DB) and About (Release provenance, Source
  database) show it as "Database built 2026-12-13".
- **Rule.** The exporter fails if either date is not a real `YYYY-MM-DD` date or if `date-released` is earlier than
  `database_built`. It does not decide whether the release is published. Until publication, `CITATION.cff` keeps
  the build date as a placeholder, and release gate MD-2 blocks production until `CITATION.cff`, `.zenodo.json`,
  the `CHANGELOG.md` entry and the GitHub Release (`published_at`, UTC) name the same day. MD-2 never reads the
  database date. The publication-day steps are in MAINTENANCE.md (Release date).
- **Version.** The schema rejects unknown fields (`additionalProperties: false`), so adding `database_built` bumps
  `schema_version` from 1.4.0 to 1.5.0 (`current.json`, `summary.json`, `manifest.json`, `export_manifest.json`,
  `web/release/release_contract.json`). No other field changes name, type or value; the release-date value
  changes only when `CITATION.cff` `date-released` changes.

## 19. Dataset v2.0.1 (correction release; no payload shape change, schema stays 1.5.0)

The website moves to dataset release v2.0.1 (`data/v2.0.1/`); the website version is also 2.0.1. Payload shapes are
unchanged; `const` values move from `2.0.0` to `2.0.1`.

- **Inputs.** `releases/v2.0.1/db/microrhododb_v2.0.1.sqlite` (SHA-256 `b035905c...4a3`) and
  `microrhododb_v2.0.1_audit.sqlite` (`ad4cbfc8...11f`), read-only and checksum-verified, as in section 17.
- **Data.** One value changes (decision V201-001): MRDB001838's `function.call_conflict_detail` reads
  `action=flag_only_E1`, on the record page, in Browse and in the exports. The v1.7.0 -> v2 record-change set
  (`tests/data/web_record_changes_v200.json`) moves that one cell from A0A411LJN5 to A0A0C9NB29, explained by the
  signed decision.
- **Downloads.** `release_files` lists the seven v2.0.1 release assets pinned in BINARIES.md: the data dictionaries
  are `data_dictionary_v201.tsv` and `data_dictionary_audit_v201.tsv`, and Env v0.3.0 is attached to the v2.0.1
  Release as well.

## 20. Dataset v2.1.0 (reference tree MR_RT_005; schema 1.6.0)

The website moves to dataset release v2.1.0 (`data/v2.1.0/`); the website version is also 2.1.0.

- **Inputs.** `releases/v2.1.0/db/microrhododb_v2.1.0.sqlite` (SHA-256 `f915f77e...d46`) and
  `microrhododb_v2.1.0_audit.sqlite` (`3856cb15...46e`), read-only and checksum-verified, and `refpkg/MR_RT_005/`.
- **Tree.** `phylogeny/` holds MR_RT_005 (`MR_RT_005.rooted.treefile`, `run1.treefile`, `explorer.json`). Every support label
  of the rooted file is the run1 value of its branch, so the derived Newick and its README are no longer exported.
- **Clades.** `clades.json` holds the MR_CLD5 clades. The clade rule needs both cutoffs in at least two of three searches
  (`support_thresholds.n_searches`, `min_searches`). `support_audit` gains `ufboot_searches` and `sh_alrt_searches` (run1, run2,
  run3; null where the search lacks the branch), `searches_passed` and `meets_clade_rule`. Backbone groups have their own
  clade call, like clades.
- **Earlier clades.** `clades.json` `published` lists the 49 MR_CLD3 clades with the MR_CLD5 clades that hold their records now
  (counted in `clade_assignment` and checked against `clade_crosswalk`). A subclade's records that are now in a level-1 clade or
  backbone group and in no subclade count under that group: 22 of the 25 records of MR_CLD3_009.01 are now MR_CLD5_B01.
  `#/clade/<MR_CLD3 id>` shows that list, and text search and `#/phylogeny?clade=` link to it. Browse filters accept MR_CLD5 clades only.
- **Reference tips.** `e1_anchors` and `representatives` gain `reference_tip`: the source entry of the record that is a tip. For
  five records it is not the representative (halorhodopsin, sensory rhodopsin II and *Anabaena* sensory rhodopsin among them).
- **Identification** uses the v2.1.0 bundle, so its placements are drawn on the tree of this site. The server must serve v2.1.0
  (`IDENTIFY_RELEASE`); verdict files made against another release are refused. The structure files and detection profiles are
  still those of v1.7.0.
- **Record changes.** `tests/data/web_record_changes_v200.json` lists every cell that differs from v1.7.0, each explained by a
  signed decision, the new tree (checked against the files of `refpkg/MR_RT_005`) or the function rules.
- **Downloads.** `release_files` lists the seven v2.1.0 release assets pinned in BINARIES.md.

## 21. Dataset v2.2.0 (corrected function calls; schema 1.6.0)

The website moves to dataset release v2.2.0 (`data/v2.2.0/`); the website version is also 2.2.0. The schema and the tree,
clades and membership of v2.1.0 do not change.

- **Inputs.** `releases/v2.2.0/db/microrhododb_v2.2.0.sqlite` (103,870,464 bytes, SHA-256 `c1f31709...4f24`) and
  `microrhododb_v2.2.0_audit.sqlite` (20,975,616 bytes, `8796cc0a...3f01`), read-only and checksum-verified (the full values
  are in `web/release/release_contract.json`), and `refpkg/MR_RT_005/`.
- **Publications.** A publication added after v2.1.0 has no row in `audit.publication_check`; its `doi_corrected` and
  `verdict_summary` are null, as for the 49 earlier publications without a verdict.
- **Identification** uses the v2.2.0 bundle; the server must serve v2.2.0 (`IDENTIFY_RELEASE`).
- **Record changes.** `tests/data/web_record_changes_v200.json` also explains the v2.2.0 changes: signed decisions of
  records and of source entries (protein names), `counts_eligible` from a signed `is_engineered`, and calls the function rules
  give on the new E1 records. Only an unsigned call of a Type-I member can follow the rules. An E2 call follows the release's
  transfer rule on the frozen hits (`curation/v220/e2_hits_v220.tsv`): its donor is the best hit by bit score among the E1
  records of the same clade at 90% identity or more and 80% coverage of both sequences, all of one class; the class, helix-C
  motif, identity and basis are the donor's and the hit's. An E3 call has no such donor, empty E2 fields and its clade's
  consensus. The conflict flag and detail are those of the v1.6.0 conflict rule on the new call.
- **Downloads.** `release_files` lists the seven v2.2.0 release assets pinned in BINARIES.md. The MR_RT_005 reference
  package links to the v2.1.0 Release, which holds it.
