# pipeline/v210 — rhodopsin domains for v2.1.0

Steps for the next release that changes science (docs/adr/0006). None is applied to a published release.

| Step | Script | Writes |
|---|---|---|
| Domains of every record | `record_domain.py` | `record_domain` in the build copy of the next release, after its version is set; refuses a database unless every version it names is after 2.0.1 |
| Review against a release | `record_domain.py --report DIR` | `record_domain.tsv` with `record_domain.manifest.json`, `multi_domain.tsv`, `merged_domain.tsv`, `lysine_missed.tsv` (read-only) |
| Heliorhodopsin lysine rule | `heliorhodopsin_rule.py` | unsigned curation decisions (`curation_v201_signed.tsv` format); reads the lysine from `record_domain` only, and only from a `record_domain.tsv` its manifest shows is complete for the release (release, record and domain counts, SHA-256) |
| Trim for the next tree | `domain_trim_v210.py` | trimmed FASTA and coordinates; `--all-domains` gives tandem domains their own tips |
| Next reference tree, MR_RT_005 | `assemble_tips_v210.py`, then `build_tree_v210.sh` | the MR_RT_003 tips without `tree_exclusions_v210.tsv` (471); alignment, the ML tree and two replicate searches by the MR_RT_003 recipe |
| Clades on it, MR_CLD5 | `define_clades_v210.py` | clades, subclades, tips, per-clade stability and the rooted tree. A branch counts if it passes UFBoot >= 95 and SH-aLRT >= 80 together in at least two of the three searches, with support looked up by bipartition (see below) |
| EPA-ng model strings | `epa_model_v210.py` | the IQ-TREE model written so that EPA-ng places with it, and a likelihood check of that |
| Placement of every record | `place_records_v210.sh` | `mr_rt_005_placements_all_models.tsv` and the model-sensitivity table; stops if the likelihood check fails |
| Reference package | `make_refpkg_v210.py` | `refpkg/MR_RT_005`: alignment, trees, clades, placements, tree tables and checksums |
| Function calls on MR_CLD5 | `function_calls_v210.py` (run by the build) | the E2, E3 and consensus changes that follow from the new clades; `hits` writes `curation/v210/e2_hits_v210.tsv` |
| Build v2.1.0 | `build_v210.py` (`snakemake -c 4 all_v210 --config v210_release_date=YYYY-MM-DD`) | v2.1.0 core and audit files from the published v2.0.1 pair, the signed decisions, `record_domain` and MR_RT_005 (`reference_tree_v210.py`) |

The domain logic is `tools/rhodopsin_domains.py`; identification runs a frozen copy of it. Data dictionary entries
for `record_domain` are in `curation/v210/`.

Review against v2.0.1 (HMMER 3.4, the `mrdb` environment):

```sh
python pipeline/v210/record_domain.py --db microrhododb_v2.0.1.sqlite --hmm-dir refpkg/MR_RT_003/hmm --report out/
python pipeline/v210/heliorhodopsin_rule.py --db microrhododb_v2.0.1.sqlite \
    --record-domain out/record_domain.tsv --out out/proposed_heliorhodopsin.tsv
```

The curation review of this dry run (2026-12-19) produced the signed decisions in
`curation/v210/curation_v210_signed.tsv` (193 field decisions for 51 records, three of them gene-model
flags added after `gene_model_checks_v210.md`), the new vocabulary in
`curation/v210/definitions_v210.tsv`, and three rules now in the code:

- the PF18761 overlap exception (`tools/rhodopsin_domains.py`), which reads MRDB005067, MRDB005070 and
  MRDB005071 as one domain each;
- the call domain (`rhodopsin_domains.call_domain`, `record_domain.is_call_domain`): the best domain of the primary
  model with a retinal lysine, so MRDB001935's call comes from domain 2 (K603);
- curated retinal sites (`curation/v210/retinal_site_exceptions_v210.tsv`, `record_domain.site_source`), for
  MRDB005113's K329 beyond its PF18761 hit.

With them, the review of v2.0.1 gives 5,303 domains for 5,299 records:

- 55 records whose domain HMMER reports in pieces, so the v1.5 trim cut it short. Five are tree tips:
  MRDB001738, MRDB001873, MRDB002740 and the outgroup tips MRDB004909 and MRDB005063.
- 4 records with two domains: MRDB001935 (call domain 2), whose deposited model joins two adjacent genes; MRDB003333,
  whose domains are 98.7% identical over 155 residues (a duplication or an assembly error); and MRDB001872 and
  MRDB002741, which carry an exact internal repeat (flag `internal_partial_repeat`).
- 21 records the release calls lysine-less that have a lysine at the retinal site of a domain (`lysine_missed.tsv`):
  16 whose site is in a later piece of a split domain, which a single hmmalign path does not reach (7
  `typeI_candidate_unresolved`, 3 `decoy_or_rejected`, 6 heliorhodopsins, MRDB005189 among them), 4 more whose
  lysine is in a second domain or a merged PF18761 piece (MRDB001935, MRDB005067, MRDB005070, MRDB005071), and
  MRDB005113 by its curated site. The signed decisions correct them.
- 28 heliorhodopsins without a retinal lysine in any PF18761 domain. The signed decisions move 7 to
  `boundary_family` (`heliorhodopsin_retinal_site_lacking_homolog`) and 21 to `decoy_or_rejected`. MRDB005035 is a
  tip of MR_RT_003 and MR_RT_004; the next trees leave it out of the outgroup.

## Clades and placement on MR_RT_005

Clade rule, chosen on 2026-12-20 after two outside reviews and after the results of the alternatives were seen (one
search, mean UFBoot, all three searches): both cutoffs in at least two of the three searches. It gives 18 clades with 418
of the 457 ingroup tips, and two backbone groups of 4 tips, one of them bacteriorhodopsin's. 13 of the 17 MR_CLD3 clades
keep their exact tips. Five clades (MR_CLD5_005, 012, 014, 017, 018) and the bacteriorhodopsin group pass in two searches
only; `searches_passed`, `ufboot_searches` and `sh_alrt_searches` show it. Names, approved on 2026-12-20:
`curation/v210/clade_names_v210.tsv`. Decision record: `docs/adr/0007`.

Errors found in released work while doing this. The released files and scripts stay as they are:

- MR_CLD3_017 and MR_CLD4_019 were released with the support of a neighbouring branch (`define_clades.py` rerooting);
  with their own support they do not pass.
- 12 of the 27 MR_CLD4 stability values stand beside the wrong clade (`pipeline/env_scan/make_mr004_tables.py` joins
  by row position). The stability table here carries the clade ID.
- The MR_RT_003 and MR_RT_004 placements did not use the model of the tree: EPA-ng 0.3.8 flattens `+FC` frequencies by
  counting gaps, and ignores free-rate weights when it places a query (`epa_model_v210.py`). On MR_RT_003 the effect is
  small: the published string gives all 4,837 published placements again, the corrected one changes 50 clade
  assignments. All 50 are records crossing the pendant cutoff in or out of MR_CLD3_017, with function call
  `insufficient`; none moves to another clade. On MR_RT_004 it changes 23:
  20 at the pendant cutoff and 3 that fall just below the 0.90 placement weight. Approved note for the release:
  `curation/v210/corrections_to_published_clades.md`.

Placement of the v2.0.1 records (2026-12-20): 4,833 placed, 466 are tips. 4,014 records have a clade (4,020 on
MR_RT_003), and 29 of the 2,619 core members have none (56 before). No record moves between clades other than by the
splits: MR_CLD3_009 into 010 and B01, MR_CLD3_017 into 007 and 009. The two LG models never give a record another clade.
The pendant cutoff of 1.0 still fits: no core member exceeds it (largest value 0.78). Over all placed members the 99th
percentile is 0.57, and seven exceed it: four architecture-supported and three curated members, the same seven as on
MR_RT_003.

## Building v2.1.0

`build_v210.py` verifies the published v2.0.1 checksums, copies both files, applies the 193 signed decisions (each only
if the current value equals its recorded old value), adds MR_RT_005 with its clades and record clades, the
new vocabulary and status definitions and the `record_domain` table, and keeps v1.7.0 exact: a compatibility-view cell a decision changes keeps its v1.7.0 value as a
source-entry override, and a reconstructed v1.7.0 cell keeps it in `audit.value_history` (a new flag row is marked
absent from v1.7.0 in `audit.v170_row_change`). `tests/test_v210_release.py` checks the result; on 2026-12-20:

- all 193 decisions applied, and no other cell of those tables changed except the function calls below; status counts
  2,619 core members, 373 architecture-supported members, 4 curated members, 214 / 273 / 856 candidates (plain / architecture-supported / unresolved), 487 boundary,
  353 heliorhodopsins, 120 rejected;
- `record_domain`: 5,303 domains; the records credited with a lysine are exactly those whose call domain has one;
- one current clade row per record: 4,014 with a clade, and 29 core members without one. No Type-I member or candidate is
  placed in the heliorhodopsin outgroup any more (49 were on MR_RT_003), so `placement_qc_flag` is empty on MR_RT_005;
- function calls: 17 records change level and none changes class. Ten DTE pumps of *Microbacteriaceae* go from E4 to E3,
  because proteorhodopsins now include them, and two *Exiguobacterium* pumps from E4 to E2 by B1YFV8 at 97% identity. The
  E3 basis names the MR_CLD5 clade. All 14 E2 calls in the former MR_CLD3_017 stand. Five more go from E4 to
  E3 because the published clade function was wrong, not because of the clades: 97 records in a subclade without a function
  lacked the function of their clade (`function_calls_v210.py`);
- calls kept against the plain rule: four more *Exiguobacterium* pumps stay E4 by their signed rule (DTK_EsR_group). Their
  clade now confirms the class, but their motif reads sensory-like, and the conflict rule would have withdrawn the call.
  MRDB001935 stays unresolved, as the decisions left it;
- every v1.7.0 compatibility view unchanged, and all 100 v1.7.0 objects rebuilt exactly from the new pair;
- the build is deterministic (the same SHA-256 from the script and from the Snakefile target).

Not part of this build, and needed before v2.1.0 can be published:

- the published identification bundle for v2.1.0. `tools/build_identify_bundle.py` builds it from the core file with the
  current calls, the curated retinal sites and `refpkg/MR_RT_005`, the canonical tree the core names. Build and pin the final
  one from the released core. `tests/test_identify_bundle_v2.py` identifies every record against a trial bundle
  (`MRDB_IDENTIFY_GATE=1`): on 2026-12-20 all 5,299 got their clade and subclade of the release;
- the website export, which still reads MR_RT_003;
- the Python package (`src/microrhododb/api.py` accepts schema v200.1 only), a Parquet rule for v2.1.0 in the Snakefile,
  `tools/build_download_archives.py` (packs MR_RT_003), `tests/test_sequences_fasta_v200.py` (v2.0.1 counts) and the main
  README;
- the release step: date, notes, FASTA, Parquet, website export, API version (MAINTENANCE.md).

The gene-model checks of MRDB001935, MRDB003109 and MRDB005189 are done (`curation/v210/gene_model_checks_v210.md`): the
lysines and the signed statuses hold, the deposited gene models are wrong, and the records carry a gene-model flag.
