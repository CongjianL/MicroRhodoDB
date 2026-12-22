# Changelog

All notable changes to MicroRhodoDB. Release entries summarize the immutable
release artifacts under `releases/`; see `docs/RELEASE_HISTORY.md` for the
architectural narrative and per-release `RELEASE_NOTES`/`report_*.md` for full
detail.

## [2.2.0] - 2026-12-22

Corrected function calls. v2.2.0 is built from the unchanged v2.1.0 files (`pipeline/v220/`, Snakefile target `all_v220`);
the schema `v210.1` is unchanged. Records, membership, the reference tree MR_RT_005 and the clades are those of v2.1.0,
except that MRDB002830 is now marked as engineered.

### Function calls

- 536 signed decisions in four sets (`curation/v220/curation_v220_signed.tsv`) set or fix the call of 131 records.
  - V220-C1 corrects 16 records, most of them in MR_CLD5_B01, whose v1.4 labels (proton pump, channel) had no support:
    - MRDB002277 (RmHR) and MRDB000326 (R28HR2) are E1 anion pumps, and MRDB002882 (MrHR T74D, engineered) is an E1 proton pump.
      Their papers and measurements are added.
    - Six TSD/TSA records are anion pumps at E4 by a curated rule. The rule takes its class from the clade, so the calls do not rise
      to E3. One of them, TcaR (MRDB001825), rises to E1 in V220-C3, so five remain at E4.
    - Five records with untested motifs (TSL, TSI, SSI, ASL) are now unresolved. MRDB002737 loses a rule meant for Bacteroidota.
    - MRDB002830 (MrHR N63A/P118A) is marked as engineered.
  - V220-C2 corrects 61 records of other clades, most of them in MR_CLD5_010.01:
    - 24 DTG/DTS records are proton pumps at E4 by a curated rule, limited to the branch that holds the tested pumps SpaR, PspR
      and PvR. Most had been called channels.
    - 32 records are now unresolved: relatives without a tested protein or with an untested motif. They include the 18 relatives of
      the reported sodium pump MpR, and MRDB002386, a proteorhodopsin relative with a chloride-pump motif.
    - MRDB000548 (CfRhPDE1) and MRDB000547 (CfRhPDE4, weak light control) are E1 enzyme rhodopsins. Three fungal records with an
      intact cyclase domain are enzyme rhodopsins at E3 (MRDB000151, MRDB000544, MRDB001525).
    - CfRhPDE2 (MRDB000549) is recorded as tested without activity.
  - V220-C3 is the function literature review of 2026-12-22. 417 papers on the characterized records were read, and 116
    rows of its decision sheet were accepted (10 are on hold). It sets the call of 55 records: 44 become E1 on their own
    papers and measurements; 7 become E2 (four from E1, one from E3, two from E5); one E1 call drops to E3 and three
    to E5. MRDB003608 (KCR1 C110A, engineered) drops from E1 to E5, because the wild-type measurements it rested on now belong to MRDB003606. TcaR (MRDB001825) rises from the
    group-rule E4 to E1. MRDB004541 and MRDB000043 are E2 by signed decision.
  - V220-C4 keeps MRDB001089 at its v2.1.0 call (unresolved, E5). The rules would give it E2 from CarO (Q70LL3, now E1) at
    0.905 identity, but its helix-C motif (--D) differs from CarO's (DTD); as for MRDB003411 in v1.6.2, the signed
    ruling `e2_motif_mismatch_v162` declines the transfer.
- Signed experimental calls may stand on records that are not Type-I members: 12 counted non-members carry E1 or E2
  (10 Type-I candidates, among them channelrhodopsins and Cyclop, and the heliorhodopsins MRDB004910 and MRDB005087).
  The rules still give E2-E4 only to members, and membership does not change with evidence.
- 294 signed evidence edits (`curation/v220/evidence_edits_v220_signed.tsv`) correct existing evidence rows: values,
  the protein a measurement belongs to, 25 citations that test nothing (now context, `counts_as_support` 0) and PDB
  links with their representative structure. Each applies only if the row still holds its old value.
- Evidence: 166 publications (121 in v2.1.0), 724 measurements (626), 178 characterized source entries (107) and two
  new PDB entries (8GI8, 3A7K). The experimental class `ion_channel` (a channel whose ion was not resolved) calls
  `light_gated_channel`.
- The unchanged rules follow the new E1 records: 236 calls that no decision names change level. 194 proton pumps of
  MR_CLD5_009 go from E4 to E3, because tested Geodermatophilaceae pumps give the clade a proton-pump consensus.
  39 records rise to E2 (29 from E4, 8 from E3, 2 from E5) and three E2 calls whose donor is gone fall back to E3.
  16 E2 calls keep their level and take a new donor, the best qualifying hit by bit score among the E1 records (six at
  higher identity, ten at lower).
  MR_CLD5_010.01 loses its proton-pump consensus, because SlGHR is an anion pump; no call changes level by it.
- In all, 366 records change their call (338 their level, 95 their class): 130 by signed decisions and 236 by the rules
  (the 131st signed call, MRDB001089, keeps its call). Of the 5,292 counted records, 117 are E1, 139
  E2, 1,318 E3, 711 E4 and 3,007 E5 (v2.1.0: 76, 100, 1,147, 985 and 2,985). 490 records carry a function-call
  conflict (466).
- MRDB002830 is engineered and no longer counted: 5,292 counted records represent 5,459 source entries.
- The v1.7.0 tables are still rebuilt exactly (100/100); rows the evidence edits remove are kept in the audit file.
  `tests/test_v220_release.py` checks the build. The target also exports Parquet.

### Identification

- `mrdb-identify` 2.2.0 identifies against v2.2.0 by default and pins its bundle; `--release v2.1.0` still gives the
  v2.1.0 verdicts. The reference sets are exported for v2.2.0: E1 has 117 records (76), E2 256 (176), E3 1,574
  (1,323), E4 2,285 (2,308) and E5 5,172 (5,173; MRDB002830 is engineered).
- A function hint is given only to a Type-I member, as the release's E2 rule requires: a query identical to a member
  record, or one the frozen scorer puts in a member category (score at least 0.86, retinal lysine, complete core). Up to
  2.1.0 every detected Type-I query (score 0.70 or more) placed in a clade could get one, candidates included. Other
  queries are still detected and placed; their hint note is `not_a_member`. Verdict files use schema 1.3.0, which
  websites before 2.2.0 refuse.

### Python API

- `microrhododb` 2.2.0 reads the v2.2.0 files by default and still opens v2.0.x and v2.1.0 files.

### Website

- The website and the identification server serve v2.2.0. Downloads offers the v2.2.0 files, identification bundle and
  reference sets; the MR_RT_005 reference package stays on the v2.1.0 Release.

## [2.1.0] - 2026-12-20

First v2 release that changes science. It is built from the unchanged v2.0.1 files (`pipeline/v210/`, schema `v210.1`).

### Identification

- `mrdb-identify` 2.1.0 identifies against v2.1.0 by default and pins its bundle. The website, the server and the image use
  it too, and the website draws placements on its tree again. `--release v1.7.0` still gives the v1.7.0 verdicts.
  The reference sets are exported for v2.1.0: E2 has 176 records (174 before), E3 1,323 (1,306) and E5 5,173 (5,191).
- A v2 release folder is read without `--db`: the audit file beside the core file is skipped and the frozen v1.7.0 scorer
  is used. A database given without `--release` is read as its own release.
- The reported rhodopsin domain is the whole domain where HMMER reports it in pieces (`tools/rhodopsin_domains.py`,
  ADR 0006); before, it was the best piece. `domain_start`, `domain_end`, `domain_score`, `domain_coverage` and the
  retinal lysine describe that domain. The query alignment aligns the whole protein as before, and only the selected
  domain when the protein has another domain of the same model, so a tandem query's alignment is no longer empty; a
  nearest record identical to the query gets the same row.
- Identification reads v2 core files and bundles built from them: the current calls, not the v1.7.0 compatibility
  views, and the curated retinal sites of `record_domain`. These bundles have format 1.1.0, which earlier package
  versions refuse. The v1.7.0 bundle is byte-identical.
- The website marks a reported heliorhodopsin lysine as checked (from v2.1) and labels its PF18761 site, noting
  when the lysine lies in another domain of the query.
- Nearest records and TM helices are found from the query's rhodopsin domain (+/- 15 residues) instead of the whole
  protein. A fusion partner no longer adds hits or helices, and the server's 1,500-residue TM limit now applies to
  the domain, so long fusion proteins get a prediction. Verdicts against v1.7.0 are unchanged.
- Queries are placed on the canonical tree of the release they are identified against: MR_RT_003 with MR_CLD3 clades up to
  v2.0.1, MR_RT_005 with MR_CLD5 clades from v2.1.0. The bundle ships that tree's package, and a database is refused with
  another one. Against the v2.1.0 bundle, all 5,299 records get their clade and subclade of the release. Verdicts
  against v1.7.0 are unchanged, and its bundle is byte-identical.
- Against releases from v2.1.0 on, placement trims to the merged domain, the helix-C motif and E1 neighbours read the
  domain, and a heliorhodopsin needs a lysine at the retinal site of some domain (`run.domain_rules`).

### Reference tree and clades

- New canonical tree MR_RT_005 (471 tips, `refpkg/MR_RT_005/`) with 18 clades and two backbone groups, MR_CLD5. A clade
  needs UFBoot >= 95 and SH-aLRT >= 80 in at least two of three searches (ADR 0007). 14 groups keep their tips and names;
  the fungal rhodopsins (MR_CLD3_017) and the xenorhodopsin group (MR_CLD3_009) are split, proteorhodopsins gain seven
  tips, MR_CLD3_014 loses its three tips that are not dinoflagellates, and MR_CLD3_B02 (four tips) is no longer a group.
  4,014 records have a clade (4,020 before), and 29 of 2,619 core members have none (56 before).
- `clade_assignment.is_current` now marks MR_RT_005. `clade` has new columns for the support in each search, and
  `clade_crosswalk` links MR_CLD3 to MR_CLD5. MR_RT_003 and the v1.7.0 compatibility views are unchanged.
- Function calls: 17 records change level and none changes class. 12 follow from the new clades (10 from E4 to E3, 2 from
  E4 to E2). Five go from E4 to E3 because 97 records in a subclade without a function now take the function of their clade,
  as the rule says; v1.6.0 to v2.0.1 left it empty.
- Corrections to the published clades, approved for the release notes
  (`curation/v210/corrections_to_published_clades.md`): two clades released with a neighbour's support, 12 stability values
  beside the wrong clade, placements that did not use the model of the tree, and the missing clade functions.

### Database

- `pipeline/v210/`: a `record_domain` table with every domain of every record and its retinal-site residue, a trim
  that keeps the pieces of a domain, and the heliorhodopsin lysine rule as unsigned curation decisions. On v2.0.1,
  with the rules of the curation review: 55 records have a domain in pieces (5 tree tips), 4 have two domains
  (MRDB001935's lysine is only in the second), 21 records called lysine-less have a retinal lysine, and 28
  heliorhodopsins have none.
- `curation/v210/`: 193 signed field decisions for 51 records, 190 of them from the curation review of that dry run (ten Type-I
  promotions, MRDB001935 a member through its second domain, 7 heliorhodopsin relatives without the lysine to a new
  boundary subtype, 21 to `decoy_or_rejected`), their vocabulary, and a curated retinal site for MRDB005113. The code
  adds the PF18761 overlap exception, the call domain and curated sites to `record_domain`, and from v2.1
  identification credits the lysine read from a query's domains, so queries score as the corrected records.
- `pipeline/v210/build_v210.py` (Snakefile target `all_v210`) builds the v2.1.0 core and audit files from the published
  v2.0.1 pair, the signed decisions and `record_domain`, keeping the v1.7.0 compatibility views and all 100 v1.7.0
  objects exact; `tests/test_v210_release.py` checks it. The target also exports Parquet.
- Gene-model checks of MRDB001935, MRDB003109 and MRDB005189 (`curation/v210/gene_model_checks_v210.md`): the three
  retinal lysines are genuine and the signed statuses hold, but the deposited gene models are wrong. MRDB001935 joins
  two adjacent genes and is not a natural tandem protein. Signed decisions flag the records (`gene_model_fusion`,
  `gene_model_missing_exon`), and the sequences stay out of the next trees.

### Python API

- `microrhododb` 2.1.0 reads the v2.1.0 files by default and still opens v2.0.x files (schemas `v200.1` and `v210.1`).

### Website

- The website serves v2.1.0 on MR_RT_005. Each clade shows its support in the three tree searches. The address of an
  MR_CLD3 clade shows which clades hold its records now.
- Identification uses v2.1.0, and placements are drawn on MR_RT_005. Verdict files made against another release are refused.
- Downloads offers the MR_RT_005 reference package and the v2.1.0 identification bundle and reference sets.

## [2.0.1] - 2026-12-17

### Database

Correction release, built from the unchanged v2.0.0 core and audit files and the signed decision in
`curation/v201/` (`pipeline/v201/`, `snakemake -c 1 all_v201`). Schema `v200.1` is unchanged.

- V201-001: MRDB001838 is E1, and its `function_call.call_conflict_detail` now reads
  `v14=proton_pump; motif=sensory_like; action=flag_only_E1`. v2.0.0 had taken the detail from its E2
  representative A0A0C9NB29; the conflict fields now come from the source entry that supplies the evidence, like
  the evidence fields. `call_conflict` and `call_conflict_exact` do not change. The decision is in
  `curation_decision` (release 2.0.1) in the audit file.
- No other value changes: records, source entries, calls, evidence levels, function classes and clades are those of
  v2.0.0, and every v2.0.0 view returns the same rows. The v1.7.0 tables are still rebuilt exactly (100/100).
- Release files: core and audit SQLite, sequences FASTA (byte-identical to v2.0.0 apart from its name), Parquet
  archive, both data dictionaries and MicroRhodoDB-Env v0.3.0 (unchanged; also attached to this Release).

### Python API

- `microrhododb` 2.0.1 reads the v2.0.1 files by default; the API itself is unchanged.

### Website

- The website serves v2.0.1. Downloads offers MicroRhodoDB-Env v0.3.0 ("Environmental database") after the two
  data dictionaries. The website still does not read the Env file.
- README describes Env v0.3.0 and how it is built.

## [2.0.0] - 2026-12-17

### Database

v2.0.0 changes the data model, not the science. It is built from the unchanged v1.7.0 database by a
deterministic transform (`pipeline/v200/`, ADR 0005, `docs/DATA_MODEL.md`).

- A record is one unique sequence with its MRDB accession. There are 5,299 records; 5,293 are counted (the 6
  engineered constructs are excluded). They represent 5,466 UniProtKB source entries, of which 5,460 are counted.
- Membership, function and evidence level, clade, residues and redundancy are stated once per record. Organism,
  cross-references, PDB and AlphaFold DB links and reference-tree tips stay with each source entry.
- In 9 records one source entry was assayed (E1) and an identical one had a transferred call. Each of these
  records is E1, and the assayed source entry stays recorded with its measurement. In 7 of them the
  representative source entry was already E1, so only MRDB001659 and MRDB001838 change; no record's function
  class changes. Counted E1 records: 76.
- Each release ships as two SQLite files. The core file holds current facts, with declared primary and foreign
  keys and `STRICT` tables. The audit file holds superseded values, legacy tables, curation decisions and
  validation results. Every v1.7.0 table can be rebuilt from the two files.
- Release files: core and audit SQLite, a sequences FASTA (one entry per record), a Parquet archive of the core
  file and data dictionaries for both files (BINARIES.md).
- MicroRhodoDB-Env v0.3.0 holds the same content as v0.2.0 in the new layout: 23,834 environmental records,
  25,429 occurrences and 218,953 genomes. All six published v0.2.0 tables and three views are reproduced exactly.
  Environmental records never enter MicroRhodoDB counts.
- Known issue (fixed in 2.0.1): MRDB001838 is E1, but its `call_conflict_detail` still reads `flag_only_E2`,
  carried over from v1.7.0.

### Website

- The website serves dataset v2.0.0 (`data/v2.0.0/`). The exporter reads the v2.0.0 core tables and, for
  superseded values and validation results, the audit file; it reads no compatibility view.
- Statistics count records (unique sequences): 5,299 records and 5,293 counted records, with the 5,466 and
  5,460 UniProtKB source entries shown beside them. Every number that differs from the v1.7.0 site follows
  from that unit or from the record-level E1 call of MRDB001659 and MRDB001838 (ADR 0005).
- Browse and record pages keep every source entry. Statistics, Home and clade links open Browse with
  `unique=1`, one representative source entry per record, so a link opens exactly the counted records.
- Clade pages count E1 records; the frozen function consensus still counts E1 source entries and is labelled so.
- Downloads offer a sequences FASTA (one entry per record, with its source entries in the header), the core and
  audit SQLite files, the Parquet archive and both data dictionaries from the v2.0.0 Release and its mirror, and
  `pip install microrhododb==2.0.0`. `tools/export_sequences_fasta.py` writes the FASTA from the core file and
  `tools/pack_parquet_archive.py` packs the Parquet export, both reproducibly. BINARIES.md pins
  MicroRhodoDB-Env v0.3.0 in place of v0.2.0.
- Identification, its bundle, reference sets and HMMs stay on v1.7.0 and `mrdb-identify` 1.7.3; the Identify
  page says so.
- The website's release date is the publication day, taken from `CITATION.cff` `date-released`. The database
  build date (2026-12-13, `release_metadata.release_date`) is shown separately as "Database built".
  `manifest.json` and `downloads.json` gain `database_built` (data schema 1.5.0). On publication day,
  `CITATION.cff`, `.zenodo.json` and this entry get that date, and the GitHub Release is published the same UTC
  day (MAINTENANCE.md, release date).
- `web/scripts/fetch_release_db.py` defaults to the v2.0.0 Release (`--audit` for the audit file, `--db` to
  verify a local file). CI reports `BLOCKED_DATA_SOURCE` until the v2.0.0 assets are uploaded.

### Python API

The read-only Python API uses the v2.0.0 core file (schema `v200.1`).
A record is one unique sequence with an MRDB accession. A source entry is one
UniProtKB protein. There are 5,299 records, 5,293 counted records and 5,466 source entries.
Use `microrhododb==1.7.3` to read v1.x databases.

`db_path` overrides `MRDB_DB`. The default is `releases/v2.0.0/db/microrhododb_v2.0.0.sqlite`.
For audit queries, pass `audit_path` or set `MRDB_AUDIT`. Both files open read-only.
The `identify` extra still installs `mrdb-identify==1.7.3` and uses the v1.7.0 bundle.

| v1.7 | v2.0 |
| --- | --- |
| `version()`, `release_metadata(release)` | `version()`, `release_metadata()` for the open release |
| `master()` | `records()` for unique sequences, `source_entries()` for UniProtKB proteins |
| `master(include_engineered=False)`, `counted()` | `records(counted=True)` or `counted()` |
| `members()`, `candidates()` | Same names, one row per record |
| `boundary_family()`, `heliorhodopsins()`, `engineered()` | Same names, one row per record |
| `get(acc)` | `get(acc)` returns one record with all its source entries |
| `fasta(accs)` | `fasta(accs)` returns one sequence per MRDB accession |
| `function_evidence()`, `call_conflicts()` | Same names, one row per record |
| `publications(acc)` | `publications(acc)` for active links, `measurements(acc)` for measured properties |
| `data_dictionary()`, `novel_family_candidates()` | Same names, read from the core file |
| `loco_validation()`, `novel_family_funnel()` | Same names, require the audit file |
| `close()` | `close()` or use a context manager |

`records()` filters by `membership_status`, `evidence_level`, `counted` and `engineered`.
`get()` returns a dict with a `source_entries` list, or `None` for an unknown accession.
For measurements and publications, an MRDB accession selects all source entries of
the record. A UniProtKB accession selects just that source entry.

## [1.7.3] - 2026-12-14

- Identification uses a fixed search space of 5,466 proteins for detection and domain trim. The v1.7.0 gate report
  found no detection, verdict, or score-class changes. Expensive analyses run on queries with a rhodopsin domain.
- `mrdb-identify proteome` and the Identify page scan a plain or gzipped protein FASTA. They report identifications
  for proteins with a rhodopsin domain and counts for the whole proteome. Online scans use a separate queue and
  delete the uploaded proteome when the job finishes. The web form also offers file-only results.
- Redesigned the Identify submission form, the Your jobs dashboard and the results tabs for identification jobs.
- Query detail shows the identification steps, placement branches and protein alignment. Verdict JSON includes
  `placement_branches`. The CLI writes `<out>_alignment.faa` when nearest records are searched, with
  `--alignment-out FILE` to choose its path. Online jobs serve the file at `alignment.faa`.
- Standalone `mrdb-identify` 1.7.3 ships the identification CLI and Python API. The query package retains its
  `microrhododb[identify]` install alias and Python import.
- `mrdb-identify` 1.7.3 and `microrhododb` 1.7.3 are on PyPI, published through Trusted Publishing, and
  `ghcr.io/congjianl/mrdb-identify:1.7.3` is on GitHub Container Registry. The service at `microrhododb.org`
  runs 1.7.3 and accepts 2 proteome scans per hour from one address.
- Added a Bioconda recipe that installs `mrdb-identify` with the four pinned tools, and added `mrdb-identify --version`.
- Local and online jobs report ranked nearest records from five cumulative evidence-level reference sets.
  Verdict schema 1.2.0 records search settings, and a separate TSV lists every rank. Downloads offers each set as FASTA.
- Identification reports show the domain, TM helices, retinal Schiff-base lysine, key motif, clade, function hint
  and nearest records. Online jobs use optional CPU TMbed prediction for the first 50 queries with a rhodopsin domain per job
  of up to 1,500 residues per job (`MRDB_TM_MAX`, `MRDB_TM_MAX_LENGTH`; `--tm-max`, `--tm-max-length` locally), and the job time limit is 30 minutes. Local runs can also use TMHMM 2.0.
  The helix count is reported alongside the identification. Verdict schema 1.2.0 and TSV include the new fields.
- Verdict files include query coordinates, tool versions, TM-helix prediction settings and thresholds. Online
  identification jobs expose progress and the stored FASTA, support deletion, and let users skip TM-helix prediction
  or the nearest-record search. The CLI adds `--progress` and `--no-nearest`.

- Identify accepts a FASTA file by drag and drop as well as paste and the file picker. The website no longer opens
  local verdict files (ADR 0002); a local `mrdb-identify` run is read from its TSV, or its JSON in a program.
  Existing `#/identify?tab=local` bookmarks open the submission form.
- Downloads groups the v1.7.0 data, discovery kit, structures and reference tree. It adds a record metadata TSV,
  a structure index, a reproducible archive of experimental structures and a script to fetch linked AlphaFold
  models. Reproducible archives package the detection HMMs and seeds and the full MR_RT_003 reference package.
- Removed the phylogenetic uncertainty notice from the website. Corrected support values remain available in
  the clade and tree views.

## [1.7.2] - 2026-12-09

- The identification service is live at `microrhododb.org`, and `ghcr.io/congjianl/mrdb-identify:1.7.2` is
  available from GitHub Container Registry. The `microrhododb` 1.7.2 wheel and source distribution are on PyPI,
  published through Trusted Publishing. The release tags and checksums for both identification bundles are in `BINARIES.md`.
  The dataset release remains v1.7.0.

### Identification on the website

Step 3 of the identification plan in `docs/adr/0002-online-identification-server.md`.

- **Identify** adds a **Submit sequences** tab and a job page for checking progress and downloading verdicts.
  A saved result link can reopen the verdicts until the job expires.
  **Open local results** reads `verdicts.json` in the browser.
- **Search** adds **Identify this sequence**, which can pass a query to the submission form through tab storage.
  Submitting it requires a separate action.
- Removed: the Colab notebook (ADR 0002).

### Identification server and container image

Step 2 of the identification plan in `docs/adr/0002-online-identification-server.md`.

- **`mrdb-server`** (new `server/` distribution `mrdb-server`, separate from the `microrhododb` package, which has
  no server code or dependencies). An identification job API under `/api/`: `GET /api/health`, `POST /api/jobs`
  (the FASTA as the body, or JSON `{"fasta": ...}`), `GET /api/jobs/{id}` and the job's `verdicts.json` and
  `verdicts.tsv`. Each job runs `python -m microrhododb.identify` against the served identification bundle, one job
  at a time, with a 15-minute timeout; the server identifies nothing itself. Documented in `server/README.md`.
- **Limits.** 500 sequences per job, 30 to 5,000 residues each, 1 MB of FASTA, 10 submissions per hour per client
  address, 20 jobs waiting; all set by environment variables. The FASTA is checked before queueing (the ID rules
  of `mrdb-identify`, amino-acid letters only, nucleotide sequences named as such). Error messages name the
  sequence ID, never the sequence.
- **Retention and privacy.** Jobs are kept on disk and deleted 7 days after submission. Job IDs are random 192-bit
  values; unknown and expired IDs get the same 404, and there is no job list. Request bodies, sequences and query
  IDs are never logged, and Uvicorn's access log is off. `X-Forwarded-For` counts only from the trusted proxy.
  Cross-origin calls are allowed only from the GitHub Pages mirror.
- **Container image** `server/Dockerfile` (linux/amd64, micromamba 2.10.0): `workflow/envs/identify.yml`
  unchanged, the package, the server, and the v1.7.0 bundle installed with `mrdb-identify fetch`. It runs as an
  unprivileged user. Its default command is `mrdb-identify` (local use); `mrdb-server` starts the server.
  `server/compose.yaml` runs it under a minimal init, capped at 2 CPUs (the VM of ADR 0002; `MRDB_CPUS`) and 3 GB,
  behind Caddy 2.11.9 (`server/Caddyfile`: HTTPS, `/api/`, `/downloads/` and the static site; request body limits
  with a JSON 413; an access log of time, address, method, path with job IDs shortened, and status, rotated daily
  and kept 14 days).
- **Tests.** `tests/test_identify_server.py` (a fake runner: every limit, rate limit and proxy rules, also under
  concurrent submissions and over a real Uvicorn, a full queue, the job lifecycle, 404s, expiry, restart recovery,
  stopping a running job on shutdown, IDs, CORS, no query in any log record) and
  `tests/test_identify_server_e2e.py` (a job on the v1.7.0 bundle gives the same verdict file and TSV as
  `mrdb-identify` run directly). CI (`.github/workflows/identify-image.yml`) checks `server/compose.yaml` (`docker
  compose config`) and `server/Caddyfile` (`caddy validate`), builds the image without a bundle and runs the server
  tests inside it. A separate job publishes the bundled image on manual dispatch from main.

### Identification without a repository checkout

Step 1 of the identification plan in `docs/adr/0002-online-identification-server.md` (online server, static site,
local option).

- **Identification bundles.** `tools/build_identify_bundle.py` builds `mrdb-identify-bundle_<tag>.tar.gz` (about 1.4 MB)
  from a release: the 9 scorer files and 8 MR_RT_003 files identification reads, a slim identification database
  (2.9 MB: the `protein`, `v_master`, `record_clade` and `release_metadata` rows it reads, copied unchanged) and a
  manifest with the SHA-256 of every file and of the full release database. The archive is a function of its inputs
  (sorted entries, fixed times and owners). Bundles for v1.7.0 and v1.6.2 are pinned in
  `src/microrhododb/identify/bundles.json`.
- **`mrdb-identify fetch [v1.7.0 ...] [--from PATH] [--list]`** installs bundles into `~/.cache/microrhododb` (or
  `MRDB_CACHE`), from the first download location that has the pinned archive, or from a local copy for machines
  without internet access; an archive whose SHA-256 differs from the pin is refused. A bundle is checked against its
  manifest whenever it is opened.
- **`--release`** takes a release tag (default `v1.7.0`), a bundle directory or a checkout's release directory. In a
  checkout a tag still means the release directory; installed, it means the fetched bundle. `mrdb-identify` warns
  when HMMER, DIAMOND, MAFFT or EPA-ng is not the validated version.
- **No checkout needed.** The frozen scorer modules identification runs are byte-identical copies in
  `src/microrhododb/identify/frozen/` (`tests/test_identify_frozen.py` fails if a copy differs from its original in
  `pipeline/` or `tools/`); the wheel ships them and `bundles.json`. New extra `microrhododb[identify]` (Python
  dependencies; the four tools still come from conda). The verdict file records a git commit only when run from a
  checkout.
- **Verdict schema 1.1.0** adds `bundle` (format version and manifest SHA-256; null from a checkout).
  `database_sha256` still names the full release database, so a file made from a bundle opens on the website like
  one made from a checkout. Every 1.0.0 file is a valid 1.1.0 file and the website reads both.
- **Tests.** A bundle identifies exactly as the checkout (verdicts and verdict file, apart from `bundle`); the slim
  database holds the release rows with their stored types; fetch refuses a wrong checksum, replaces a damaged
  installation and installs from the first working mirror; a wheel installed in a fresh virtual environment fetches
  the v1.7.0 bundle and identifies the test queries outside the repository with the checkout's verdicts
  (`tests/test_identify_bundle.py`, `tests/test_identify_wheel.py`).

### Identification (package 1.7.1; no release database changed)

- **New `microrhododb.identify`, `mrdb-identify` and `identify()`.** One verdict per protein query against the frozen
  release (default v1.7.0): detection at the gated 0.70 threshold (with a note whether the score meets 0.86), classification of
  Type-I queries on MR_RT_003 under the record clade rule (primary model, clade LWR >= 0.9, pendant <= 1.0; reference
  tips by definition; heliorhodopsin-outgroup placements unassigned and flagged), a function hint (nearest E1 record in
  the clade, only if the helix-C motifs are equal; a hypothesis, never an evidence level) and identical release
  records with their curated values. It reads the release and never writes to it
  (`docs/adr/0001-identification-reads-a-frozen-release.md`; terms in the new `GLOSSARY.md`).
- **`tools/mrdb_search.py`** runs on the identify core: all 41 earlier columns are unchanged (tested against its
  output before the change) and the verdict columns are appended. New `--db` option (default `MRDB_DB`, else
  `--release/db`).
- **Placement files for queries.** `refpkg/MR_RT_003/placement_models/model_*.txt` hold only the first 40 and last 60
  characters of the EPA-ng model strings, and the eval trees were not shipped. The primary model string and eval
  tree are regenerated (`model_Q_pfam_F_R9.full.txt`, `eval_Q_pfam_F_R9.treefile`; provenance and checks in
  `placement_models/REGENERATED.md`). The frozen refpkg `README.md` and `SHA256SUMS` are unchanged.
- **Release gate** (`tests/test_identify_release_gate.py`, opt-in `MRDB_IDENTIFY_GATE=1`, about 2 minutes; same result
  on v1.6.2 and v1.7.0): all 5,466 records identified. Scores within 1e-3 of the stored scores (3 records differ by <= 0.0006; none crosses 0.70 or
  0.86); every typeI_member_core record detected as Type-I and every heliorhodopsin as a heliorhodopsin; the record
  clade and subclade reproduced for all 2,974 placed records detected as Type-I except A0AAW1QXR6 (release pendant
  1.0011, at the 1.0 cut-off); the E2 function reproduced as the hint for every E2 call from the same-clade motif
  rule. Not motif-rule calls, listed: A0A0C3UE61 (identical-sequence E2) and A0A7M4DUE4 (engineered construct; its
  motif DSD differs from its reference's TSD, so the hint declines).
- **Verdict file and website page.** `mrdb-identify --json verdicts.json` writes a verdict file (schema
  `web/src/data/schemas/identify-verdict.schema.json` 1.0.0, TypeScript types generated by `web/scripts/schema_to_ts.py`)
  that names the release, the database SHA-256, the package version and the git commit. The new website page
  `#/identify` reads it in the browser (nothing is uploaded; the site has no server) and shows each verdict with links
  to record and clade pages. It refuses, with the reason, a file made against another release or database, of another
  schema version, or that does not match the schema; the reader validates against the schema file itself.
  Tests: writer output validates against the schema and equals the committed fixture
  (`web/tests/fixtures/identify/verdicts_v1.7.0.json`); the TypeScript reader accepts that fixture and refuses the
  cases above (`web/tests/unit/identify.test.ts`); Playwright `web/tests/e2e/identify.spec.ts` (rows and links,
  refusal, no request carries the file).
- **Colab notebook.** The v1.7.1 notebook ran `mrdb-identify` with the pinned environment against the v1.7.0 database
  and offered `verdicts.tsv` and `verdicts.json` for download. The notebook has since been retired.
  `workflow/envs/identify.yml` still serves local identification and the container image.
- `docs/SCIENTIFIC_SCOPE.md` no longer says "not a prediction service"; it states what identification does and that
  releases stay frozen. Package version 1.7.1 (`microrhododb.__version__`): dataset release v1.7.0 plus identification.

Defaults, citation and website move to dataset release v1.7.0 (GitHub Release v1.7.0, DB SHA-256 `06d2bd8b...`). No
release database changed.

- **CLI, Python API and package default to v1.7.0.** `MicroRhodoDB()` opens
  `releases/v1.7.0/db/microrhododb_v1.7.0.sqlite`; `tools/mrdb_search.py`, `tools/helixc_motif.py` and
  `web/scripts/fetch_release_db.py` default to v1.7.0 (the scorer files in `releases/v1.7.0/scorer/` are the v1.6.2
  files, unchanged); package version 1.7.0, `SCHEMA_REVISION` `v170.1`. Earlier releases stay readable with
  `db_path`/`MRDB_DB` or `--release`/`--tag`.
- **Citation:** `CITATION.cff` and `.zenodo.json` cite v1.7.0 (2026-11-30).
- **Website data and app:** `tools/export_web_data.py` exports dataset v1.7.0. Two queries are now restricted to the
  canonical tree, because v1.7.0 adds MR_RT_004 rows to the same tables: `clade_tip` (`tree_id = 'MR_RT_003'`) and
  `clade_robustness` (the MR_RT_003 grid). Compared with the v1.6.2 export, no record file changes; the only data
  changes are the two DOC1 corrections (MR_CLD3_007 naming basis, MR_RT_003 tree note), the licence line (GTDB-derived
  tables CC BY-SA 4.0), the release file list and the citation. The website does not yet show the v1.7.0 genome
  context or MR_RT_004. Schemas, generated types and current-data wording name v1.7.0; the historical
  "v1.6.2 change" row is kept.
- **Release contract and CI:** `web/release/release_contract.json` and the three workflows use the v1.7.0 Release
  asset (107,900,928 bytes). `BINARIES.md` lists the v1.6.0-v1.7.0 databases and MicroRhodoDB-Env v0.1.0 and v0.2.0
  as assets of the v1.7.0 Release.
- **Tests:** expected values moved to v1.7.0 (40 release files, BibTeX key `li_microrhododb_170_2026`). The
  drilldown golden is regenerated as `tests/data/web_drilldown_golden_v170.json`; it differs from the v1.6.2 golden
  only in the database checksum.

## [1.7.0] - 2026-11-30

**Genome context and a supplementary tree.** Built from the immutable v1.6.2 database (opened read-only, SHA-256
checked) plus `envpkg/gtdb_r232`, `refpkg/MR_RT_004` and `curation/v170/` (87 decisions, signed 2026-11-29).
Membership, function evidence, the scorer, MR_RT_003, its placements, `record_clade` and every count are unchanged
(`v_master` and `v_counted` identical; tested). Release artifact: `releases/v1.7.0/` (schema `v170.1`). Rebuild with
`snakemake -c 1 all_v170` (byte-identical). The databases are attached to the GitHub Release v1.7.0. Full detail:
`releases/v1.7.0/RELEASE_NOTES_v1.7.0.md`.

- **Genome context (GTDB R232):** `genome_occurrence` (1,544 GTDB proteins identical to 1,504 release accessions),
  `species_rhodopsin_profile` (199,923 species representatives; 13,147 with a Type-I rhodopsin, 7,834 with a
  heliorhodopsin), `v_prevalence_phylum` (124,672 high-quality genomes) and `env_scan_parameter`.
- **MR_RT_004:** a supplementary 872-tip tree (MR_RT_003 + 400 GTDB representatives), 27 level-1 MR_CLD4 clades and 69
  subclades, placements of the 4,996 non-tip release records under three models (`is_current = 0`), and
  `v_record_clade_mr_cld4`.
- **Decisions:** CLD4N (85) names the MR_CLD4 groups; MR_CLD4_004 stays unnamed. DOC1 (2) corrects the MR_RT_003
  note (ClipKIT `kpic-smart-gap`, not `kpic-gappy`) and the MR_CLD3_007 naming basis (the actinorhodopsin KrActR is E4).
- **Schizorhodopsin policy (curator):** boundary family in membership; counted as Type-I in the genome context.
- **MicroRhodoDB-Env v0.1.0 and v0.2.0**, a separate companion database: 23,794 GTDB R232 sequences, then 23,834
  with ten MGnify catalogues (v0.1.0 accessions kept). Not part of membership or counts.
- New `pipeline/env_scan/`, `pipeline/v170/`, `pipeline/envdb/`, `tests/test_v170_release.py`,
  `tests/test_envdb_v010.py`, `tests/test_envdb_v020.py` and the Snakefile targets `all_v170`, `all_envdb_v010`,
  `all_envdb_v020`.

### Repository changes between v1.6.2 and v1.7.0 (no release database changed)

Defaults, citation and website move to dataset release v1.6.2 (GitHub Release v1.6.2, DB SHA-256 `7f2bf0c7...`). No
release database changed.

- **CLI, Python API and package default to v1.6.2.** `MicroRhodoDB()` opens
  `releases/v1.6.2/db/microrhododb_v1.6.2.sqlite`; `tools/mrdb_search.py`, `tools/helixc_motif.py` and
  `web/scripts/fetch_release_db.py` default to v1.6.2; package version 1.6.2, `SCHEMA_REVISION` `v162.1`. Earlier
  releases stay readable with `db_path`/`MRDB_DB` or `--release`/`--tag`.
- **Citation:** `CITATION.cff` and `.zenodo.json` cite v1.6.2 (2026-11-25).
- **Website data and app:** `tools/export_web_data.py` exports dataset v1.6.2, with `function.v162_change` and
  `phylogeny.placement_qc_flag` per record. The new function basis `e2_motif_mismatch:` is its own category. Schemas
  and generated types are updated. The record page shows the v1.6.2 change and the placement QC flag. Current-data
  wording names v1.6.2; the historical "v1.6.1 function change" row is kept.
- **Fix: the website's LOCO table was empty since v1.6.1.** The exporter selected `loco_validation` rows by the dataset
  release (`release_set = '1.6.1'`), but the LOCO benchmark is stored under `release_set = '1.6.0'`. It now selects
  `LOCO_RELEASE_SET = "1.6.0"` (21 rows), and the schema pins `loco.release_set` to 1.6.0.
- **Release contract and CI:** `web/release/release_contract.json` and the three workflows use the v1.6.2 Release
  asset. `BINARIES.md` lists the v1.6.0, v1.6.1 and v1.6.2 databases as assets of the v1.6.2 Release.
- **Tests:** expected values moved to v1.6.2 (counted E2 110, 38 release files, `v_master` 36 columns, conflict
  actions `flag_only_E1` 16 / `flag_only_E2` 8). The legacy-oracle comparisons (Python and TypeScript) allow exactly
  the cells changed by the signed v1.6.1 and v1.6.2 decisions. The drilldown golden is regenerated for v1.6.2. The
  null-category mutation test now uses `motif_class_counted`, because every record has a helix-C motif since v1.6.2.
- **Known issue, still open:** A0A0C3UE61 carries its twin's `action=flag_only_E1` conflict detail (noted for v1.6.1).
  It was not part of the v1.6.2 decisions.

## [1.6.2] - 2026-11-25

**Construction-review correction release.** Built from the immutable v1.6.1 database (opened read-only, SHA-256
checked) plus `curation/v162/`: 270 field changes on 157 records, three decisions approved on 2026-11-25. The corpus,
scorer, thresholds, tree, placements, clade assignments and membership statuses are unchanged. Release artifact:
`releases/v1.6.2/` (schema `v162.1`). Rebuild with `snakemake -c 1 all_v162` (94/94 objects identical). The database
is attached to the GitHub Release v1.6.2; the defaults moved to v1.6.2 afterwards (see the repository changes under [1.7.0]). Full detail:
`releases/v1.6.2/RELEASE_NOTES_v1.6.2.md`.

- **MOTIF1:** helix-C motif and `motif_class` for the 105 UniProtKB 2026_03 records that had none, from
  `tools/helixc_motif.py`. The conflict rule then flags PaR A0ACE3JIR6 (E1, flag-only); no call changes.
- **PLACE1:** new `record_clade.placement_qc_flag`, also in `v_master`, for the 51 Type-I records placed in the
  heliorhodopsin outgroup on MR_RT_003: 26 `mr_rt_003_sampling_gap`, 16 `model_sensitive`, 9
  `consistent_outgroup_placement`.
- **E2M1:** an E2 call is kept only when its helix-C motif equals the E1 reference's. A0AAE0MU22 (DTD vs NOP-1 DTE)
  goes from E2 `photoreceptor_unassigned` to E5 `unresolved`.
- Counted E1-E5 change from 88/111/1,143/1,045/3,073 to 88/110/1,143/1,045/3,074. 480 records carry a call-conflict
  flag, as before.
- New `pipeline/v162/` (decisions, build, export, release assembly), `tests/test_v162_release.py` and the Snakefile
  target `all_v162`.

### Repository changes between v1.6.1 and v1.6.2 (no release database changed)

- **Construction review checks** (`pipeline/construction_review/`, `tests/test_construction_review.py`). They are
  read-only checks of v1.6.1 and their results are in `pipeline/construction_review/README.md`:
  - The helix-C motif is re-derived from sequence. It matches the stored motif and class for 5,361/5,361
    UniProtKB 2026_02 records. The 105 UniProtKB 2026_03 records have no stored motif.
  - Membership-scorer specificity is reported on the negatives that reach the score: external 30/30, clade-root
    holdout 39/45 at 0.70.
  - 51 Type-I records are placed in the heliorhodopsin outgroup on MR_RT_003.
  - One E2 transfer crosses a helix-C motif difference.
- **New `tools/helixc_motif.py`.** It reads the BR D85/T89/D96 motif and its class from an hmmalign alignment
  against PF01036, the same way the scorer reads K216. **`tools/mrdb_search.py`** now reports `helixC_motif` and
  `motif_class` for each query (empty without a PF01036/PF18761 hit). The scorer and its outputs are unchanged.
- **Docs no longer point to recovery material that is not in the repository.** `pipeline/legacy_notebook_code/`,
  `pipeline/transcript_evidence/`, `pipeline/recovery_probes.py`, `data/preserved_inputs/`,
  `notebooks/legacy_execution_trace/` and `workspaces/hpc/` belonged to the pre-publication working copy, and the
  public history starts at v1.6.0. They are now marked as absent. `docs/repository_inventory.tsv` gains an
  `in_public_repository` column: 273 of 377 listed paths are absent.
- **Thresholds and evidence levels described correctly.** `docs/SCIENTIFIC_SCOPE.md` and `docs/ARCHITECTURE.md`
  no longer list 0.90 as the `confirmed_type_I` threshold. That category is high-confidence plus a PDB
  cross-reference, and 8 of its 58 records score below 0.90. The README explains that 2,373 of the 3,073 E5
  records are E5 because they are not members.

- **Python API and CLI default to v1.6.1.** `MicroRhodoDB()` opens `releases/v1.6.1/db/microrhododb_v1.6.1.sqlite`
  and `tools/mrdb_search.py` uses `releases/v1.6.1` unless told otherwise; package version 1.6.1.
  `release_metadata()` without an argument now returns the opened database's own release. v1.6.0 stays readable
  with `db_path`/`MRDB_DB` or `--release releases/v1.6.0`.
- **Reproducibility statements corrected.** README, `workflow/README.md`, `.zenodo.json` and
  `docs/LEGACY_AND_MISSING_COMPONENTS.md` no longer say the v1.5.0 database is shipped: the v1.6.0 rebuild needs it
  and it is not published. The v1.6.1 rebuild (`all_v161`, from the published v1.6.0 database) is documented.
- **CITATION.cff abstract** describes v1.6.1 and states the clade naming exactly (472 tips; 19 level-1 groups, 13
  named after characterised members, 6 provisional) instead of "~472 tips ... 19 named subfamilies".
- **README** leads with v1.6.1 for users; website build, deployment and release-gate instructions moved to
  `docs/DEVELOPMENT.md`. Stale "while the repository is private" notes removed (`BINARIES.md`,
  `docs/website/WEB_BUILD_AND_DEPLOY.md`, `web/scripts/fetch_release_db.py`).

## [1.6.1] - 2026-10-24

**Correction release.** Built from the immutable v1.6.0 database (opened read-only, SHA-256 checked) plus
`curation/v161/` (107 field changes on 23 records, rule set approved by CongJian Li on 2026-10-24). Corpus, scorer,
thresholds, tree, placements and clade assignments unchanged. Release artifact: `releases/v1.6.1/` (schema
`v161.1`); rebuild with `snakemake -c 1 all_v161` (93/93 objects identical). Full detail:
`releases/v1.6.1/RELEASE_NOTES_v1.6.1.md`.

- **One decision per unique sequence.** Byte-identical records now share one membership status and one function call
  (rules M1, M2, F1-F5 in `pipeline/v161/identical_sequences_v161.py`). HSP30 copies follow the curated decoys; twins
  of CryoR1 and GtCCR2 become curated members (E2 at identity 1.00). Members 3,089 -> 3,091, candidates 1,379 ->
  1,374, rejected 103 -> 106; counted E2 109 -> 111, E4 1,050 -> 1,045, E5 3,070 -> 3,073; conflict flags 468 -> 480.
- **Clade names.** `clade.name_basis_type` marks the 6 provisional names (no characterised member); MR_CLD3_017
  naming basis corrected (Q70LL3 is E4 since v1.6.0).
- **Stated policies.** Candidates are never called (E5 by policy); curation recommendations and the blind audit
  calls were AI-assisted and curator-reviewed (`release_metadata`, data dictionary).
- **Provenance.** View `v_curation_decision`: one decider and date for every v1.6.0 and v1.6.1 decision.
- **CLI fix.** `typeI_detected_070` applies the `full_gated` gates; heliorhodopsins are no longer reported as
  detected Type-I rhodopsins.
- **New validation.** Hard-negative specificity, nearest-E1 transfer baseline, E3 robustness on the replicate trees
  (`releases/v1.6.1/validation/`).
- **Known issue.** A0A0C3UE61 (E2; identical to the E1 record L1K1K8) copied its twin's `call_conflict_detail`
  verbatim, so it reads `action=flag_only_E1` although the record is E2. To be corrected to `flag_only_E2` in the
  next release; the website tests allow exactly this record.
- **Website (after release).** Website 2.0 exports and serves v1.6.1 (dataset release in `web/src/data/release.ts`,
  `web/release/release_contract.json`, `CITATION.cff`); the release gate reads the dataset release from `CITATION.cff`.

## [1.6.0] - 2026-10-10

**Response to the v1.5.0 referee report (23 actions) and to the second-round comments (R2).** Built from the
immutable v1.5.0 database (opened read-only) plus curator-signed decisions (`curation/v160/`, 622 rows in the
`curation_v160_decision` table, all decided by CongJian Li on 2026-10-09 and, for R2, 2026-10-10). The membership
scorer and thresholds are unchanged; `membership_status` changes only for 4 curated overrides (R2).
Release artifact: `releases/v1.6.0/` (schema `v160.1`). Full detail: `releases/v1.6.0/RELEASE_NOTES_v1.6.0.md`.

Function evidence
- **Conflict flag.** New `function_evidence.call_conflict` / `call_conflict_detail`. A call conflicts when the
  record's motif class is defined and incompatible with the call (compatibility map in `func_class_definition`).
  468 records flagged. The 439 conflicting E3/E4 calls are downgraded to E5 `unassigned` (basis
  `conflict: v14=<X>; motif=<Y>`; 377 of them in the fungal clade MR_CLD3_017). The 29 conflicting E1/E2/
  curated-rule calls are flagged only (E1 14, E2 9, E4 curated rule 6).
- **Basis wording.** E3/E4 calls whose inherited v1.4 class agrees with the motif now read
  `legacy_v14_concordant_motif` (973) or `legacy_v14_motif_untestable` (51) instead of `motif_only:`.
  `func_class_v14` and `motif_class` are kept as columns.
- **Record corrections and E1 sweep.** 16 records promoted to E1, including UmOps1/UmOps2 (proton pumps),
  glycylhalorhodopsin A0A5B2VFD4 (inward anion pump), SpaR A0A411LJN5 (proton pump), NOP-1 Q9UW81
  (`photoreceptor_unassigned`), exoKCR1, ExoC110T, GtCCR2 and CryoR1. 8 records leave E1: 6 whose only support
  was a compilation (re-tiered, curator decision) and the 2 carO entries Q70LL3/S0ELR6 (E4 proton_pump by signed
  curated rule). R2 evidence checks withdrew 2 more (Q6R5N7 -> E2 proton_pump; A0A0P6XBM7 -> E4 sodium_pump).
  E1: 85 -> 91 records (88 counted, 76 unique non-engineered sequences).
- **Publications.** 49 publications added (72 -> 121) and 178 links added, each labelled `support`,
  `compilation` or `context`; compilation links no longer count as E1 support. All 91 E1 records have a support
  link; all 66 new support links have a quote verified in retrieved text (2 in full text: A0A0M5L0M3 preprint,
  A0ACE3JIR6 thesis). ECO tokens removed from PMID fields.
- **Held-out estimate.** New `loco_validation` / `loco_validation_record` tables: leave-one-out,
  leave-one-subfamily-out and leave-one-clade-out on the 76 unique E1 sequences with motif rules frozen
  (LOCO legacy 52/70 = 0.743, 95% CI 0.63-0.83).

Records
- **Engineered constructs.** New `is_engineered` and `wild_type_acc`. 6 constructs flagged (His-tagged PDB
  constructs and point mutants); excluded from counts, coverage, E2 transfer and benchmarks (`v_counted`,
  5,460 records). HcKCR1 C110A/C110T keep their own E1 (curator Option B) and exoKCR1 A0ABF7PQ82 carries E1.
- **Novel-family layer.** New `novel_family_candidate` / `novel_family_funnel` tables: profile-HMM search of
  UniProtKB for MerMAID, bestrhodopsin, schizorhodopsin, xenorhodopsin and viral rhodopsin seeds outside the
  corpus. No sequence candidate passed all filters; R2 adds a Foldseek watchlist (below). Counts unchanged.
- **Provenance.** `sequence_source.source_release` now stores `UniProtKB_2026_02` (5,361) / `UniProtKB_2026_03`
  (105).

Schema and documentation
- `data_dictionary` table (1,232 rows, 91 objects, 100% column coverage), also exported as TSV.
- Removed, as announced in v1.5.0: `membership.alias_v14` and the compatibility views `v_typeI_core`,
  `v_typeI_candidates`, `v_typeI_active`, `v_rejected_or_decoy`. Residual `alias_v14` columns in
  `status_definition` and `route3_candidate_support` renamed `status_label_v14`.
- New views `v_counted`, `v_call_conflict`, `v_engineered`.
- Scorer reporting corrected: the two-rule baseline `B4b_ga_retK` equals `full_gated` on the external set
  (AUPRC 0.910); the v1.5.0 statement that the score "clearly outperforms every baseline" is withdrawn.
  Recommended detection threshold 0.70. `releases/v1.6.0/validation/scorer_validation_v160.tsv`.

Second-round referee comments (R2; signed 2026-10-10)
- **Curated membership override (R-F3).** New status `typeI_member_curated` for E1 records with direct
  experimental evidence (PMID) that the scorer leaves as candidates: CryoR1 A0A1I3DJQ0, GtCCR2 L1K1K8, GtCCR4
  A0A3G1I4H9, exoKCR1 A0ABF7PQ82. Members 3,085 -> 3,089, candidates 1,383 -> 1,379; scores unchanged.
- **`clade_function` recomputed** with the v1.5.0 rule on the v1.6.0 E1 set (new table
  `clade_function_consensus`: 16/49 groups with consensus). 657 records lose an inherited class (625 proton_pump,
  32 anion_pump); 239 MR_CLD3_017 calls (223 in MR_CLD3_017.01) fall from E3 to E4.
- **Curated audit rules.** Xenorhodopsin-like D-T-A/D-S-A (69) and OpsA-like D-S-E (47) E4 calls -> E5
  `unresolved`; schizorhodopsins A0AAP2RB57 and A0ABT8M6U9 -> E5 `unresolved`.
- **E1 evidence checks.** A0A0M5L0M3 kept (quote in bioRxiv preprint); A0ACE3JIR6 kept with new primary paper
  PMID 26260121; Q6R5N7 and A0A0P6XBM7 withdrawn (links set to `context`).
- **Blind audit (R-V2).** New `audit_blind` / `audit_agreement` tables: exact agreement E2 39/40, E3 39/40,
  E4 22/40, all 100/120 (0.833, 95% CI 0.757-0.889). Audit frame frozen in
  `curation/v160/audit_frame_v160_pre_r2.tsv`; `tools/draw_audit_sample.py --frame` redraws the sample.
- **Family-HMM flag (R-V3).** New `novel_family_flag` column/table: 139 records flagged when a family HMM beats
  PF01036. Flag only. External set: 16/21 positives, 1/345 negatives.
- **Foldseek watchlist and clade coverage (R-C1).** New `foldseek_query` / `foldseek_hit` / `foldseek_funnel`:
  786 structure hits outside the corpus (cap reached for 9 of 10 queries); `novel_family_candidate` 181 rows.
  Clade coverage of members + candidates 85.5% confident.
- Site, exports, CLI, data dictionary and workflow updated for the new tables; Snakemake rebuild 91/91 objects
  identical.

Access and reproducibility
- New static browser (`site/`): works from `file://` and HTTP; deep links, publication display, flags, FASTA/TSV
  export, in-browser Smith-Waterman sequence search, novel-family view.
- Python API rewritten for v1.6.0 (`src/microrhododb`, read-only); `pyproject.toml` 1.6.0.
- `tools/mrdb_search.py` defaults to v1.6.0, reports the new flags and a `typeI_detected_070` column.
- Default Snakemake target rebuilds v1.6.0 from the archive and checks it is content-identical to the shipped DB;
  paths are relative. The archive now includes `pipeline/v140`, `pipeline/v160`, `releases/v1.4.0`, `src/`,
  `site/` and `tests/data`.
- `tools/draw_audit_sample.py`: re-drawable audit samples; v1.6.0 sample frozen (seed 160).
- Tests: 52 (35 for v1.6.0, 17 for v1.5.0), 0 skips. Browser walkthrough 42/42.

## [1.5.0] - 2026-10-06

Status-model, reference-tree and reproducibility overhaul in response to review of v1.4.0. 8-category
`membership_status` vocabulary (3,085 members, 1,383 candidates, 509 boundary family, 386 heliorhodopsins,
103 decoy/rejected); MR_RT_003 reference tree (472 tips, 19 named clades) with EPA-ng placements; five-level
function-evidence ladder (E1 85, E2 119, E3 1,388, E4 1,358, E5 2,516); frozen external validation set
(21 positives / 345 negatives); MGnify environmental layer moved to a separate database; Snakemake workflow
with a pinned conda environment. Release artifact `releases/v1.5.0/` (schema `v150.1`, DB SHA-256
`d715baf8...e33a`). Details: `releases/v1.5.0/RELEASE_NOTES_v1.5.0.md`. Known problems in this release are
listed in the v1.6.0 entry above.

## [1.4.0] — 2026-10-02

**Append-only sequence extension + MR_RT_002 promotion against the frozen
v1.3.0 core.** No frozen value recomputed or edited (documented exceptions:
the `reference_tree.MR_RT_002.status` lifecycle flip and `release_metadata`
identity keys). Release artifact: `releases/v1.4.0/` (SHA256SUMS, 10 files;
DB 18,759,680 B, schema `v140.1`).

- **Extension:** 105 new UniProtKB 2026_03 accessions admitted (membership /
  active_population / qc_feature / redundancy 5,361 → 5,466; protein /
  sequence_source 6,713 → 6,818). 52 high-confidence Type-I (48 `typeI_core`
  + 4 `typeI_core_architecture_supported`), 3 `typeI_candidate`, 41
  `rhodopsin_like`, 1 ambiguous, 9 rejected (helio-primary); 6
  demoted/merged accessions logged in the new `extension_delta` table (111
  rows). Nondeterministic layers (MMseqs2 clusters, HMMER QC) extended by
  assignment, never recomputed.
- **Frozen scorer reconstructed** (`pipeline/v140/`: scorer, features, tree
  modules; hashes in `build_provenance`): 0/5,361 score and category
  differences against the frozen membership rosetta — the admission gate for
  all new rows.
- **MR_RT_002 promoted** to `canonical_release`: 554 tree_node + 553
  tree_edge rows, 55 MR_CLD2_* clades (100% monophyly gate; 4 root-side
  complement clades excluded, documented), 896 reference_clade_tip rows.
- **`placement_v140`** (new table, 4,335 rows): epa-ng 0.3.8 LG+G placements
  on MR_RT_002; eligibility rule reproduces the frozen 4,326/4,326 baseline
  and covers 52/52 new core proteins (37 high-confidence). MR_RT_001-side
  placement of new cores skipped — the v1.1 185-tip MSA is unrecoverable
  (documented in `build_provenance`).
- **Validation:** `tests/release_v140.py` 18/18 PASS (35 frozen-table
  row-hash checks + extension/scorer/tree gates); P1–P9 recovery probes
  regression unchanged (7 PASS, 2 MATCH-WITH-DIFFERENCES).
- **API v1.4.0** (`src/microrhododb/api.py`): default DB → v1.4.0; new
  `query_placement_v140` / `query_extension_delta`; `query_clade_provenance`
  tree-join fix.

## [Reproducibility recovery] — 2026-09-28

**No scientific change; no release artifact touched.** Systematic recovery of
the missing build system and preserved inputs across all six project sessions.

- Recovered the **raw-input ancestor** (type1_rhodopsin_dataset session;
  5,361/5,361 sequences identical to the frozen DB) and two related precursor
  assets (rhodopsin_tool, rhodopsin_survey) into
  `data/preserved_inputs/precursor_sessions/` with SHA-256 manifests.
- Extracted surviving original logic: notebook cell dumps →
  `pipeline/legacy_notebook_code/`; transcript evidence (exact byte sizes +
  ~500-char prefixes of all 77 originally-written files, 1,144-command log) →
  `pipeline/transcript_evidence/`.
- Confirmed the v1.2/v1.3 staged builder and test suites are **unrecoverable**
  (only prefixes survive; binary workspaces lost with the original session's
  shared workspace). Full clean rebuild documented as BLOCKED.
- Ran 9 layer-by-layer reproducibility probes against the frozen releases
  (`pipeline/recovery_probes.py`): **7 PASS, 2 MATCH-WITH-DIFFERENCES**
  (MMseqs2 redundancy and HMMER QC — tool-version/order sensitivity, not
  missing scientific state). Full results and the v1.4.0-baseline verdict in
  `report_reproducibility_recovery.md`.
- Amended docs: LEGACY_AND_MISSING_COMPONENTS (recovery outcome), PROJECT_MAP,
  repository_inventory.tsv (recovered-file rows).

## [Repository reorganization] — 2026-09-27

**No scientific change.** Repository restructured for clarity; every release
artifact byte-preserved (verified by full-tree SHA-256 before/after).

- Root-level v1.0 directories (`api/ benchmark/ db/ figures/ meta/ phylogeny/
  sequences/ structures/ tables/` + report) moved to `releases/v1.0/`.
- `v1.1/`, `v1.2.0/`, `v1.3.0/` moved to `releases/`.
- `v13_pr7_pilot_analysis/` (byte-identical to v1.3.0 outputs) moved to
  `workspaces/historical/`; HPC ESMFold outputs to `workspaces/hpc/`.
- v1.3.0-era loose reports moved to `reports/`; historical notebooks to
  `notebooks/legacy_execution_trace/`.
- v1.3.0 API promoted to `src/microrhododb/` as the current development
  surface (only change: optional default DB path; release copy untouched).
- Added root README, this CHANGELOG, `pyproject.toml`, and seven documents
  under `docs/` plus a machine-readable `docs/repository_inventory.tsv`.
- Initialized version control (single baseline commit; no remote).

## [1.3.0] — 2026-09-24

Validation, provenance, and controlled-pilot release around the **frozen
v1.2.0 core** (membership byte-identical; no threshold or score changes).
Schema `v130.1`; 52/52 release tests pass.

- WS1 external validation: 106-record independent set; specificity 1.000 on
  100 negatives; E2 novel-family sensitivity 0.333 @0.86/0.90 (n=6).
- WS2 leakage benchmarks: 6 regimes, 15,110 assignments; primary
  `reference_clade_msc` sensitivity 0.891 @0.86 / 0.652 @0.90.
- WS3 tree provenance: `reference_tree`/`tree_node`/`tree_edge`/
  `reference_clade_tip`; MR_RT_001 fully auditable.
- WS4 evidence ingestion: 69 publications (all DOI/PMID), 81 assertion links.
- WS5/6 environmental pilot: `sequence_source` (6,713) +
  `environmental_admission` (1,352 MGnify: 976 marine, 376 soil), fully
  isolated from membership.
- WS7 error analysis + WS8 expansion decision memo (policy proposed, NOT applied).
- API v1.3.0: adds `query_environmental`, `query_external_validation`,
  `query_clade_provenance`.

## [1.2.0] — 2026-08-30

Data-integrity and schema-hardening release; rebuilt reproducibly by the
staged builder (`s01`–`s12`). No new biological expansion.

- **Breaking:** authoritative membership becomes `membership.membership_status`
  (legacy `module` column deprecated); 5 HSP30 records reclassified
  `decoy_or_rejected`; `exact_nr_cluster` replaced with true SHA-256 exact-NR;
  exploratory placements no longer generate active labels.
- New views (`v_typeI_active`, `v_typeI_core`, `v_typeI_candidates`,
  `v_rejected_or_decoy`, `v_active_subfamily`, `v_active_function`,
  `v_master`) and tables (`active_population`, `subfamily_assignment`,
  `function_assignment`, `protein_architecture_flag`, `publication`,
  `tier_a_assertion`, `assertion_publication`, `reference_clade_member`,
  `build_provenance`, `release_metadata`); CHECK constraints + foreign keys.
- Validation: invariants V1–V20 + API acceptance A1–A7 (33 tests).

## [1.1] — 2026-08-04

Remediation / phylogeny / benchmark extension. Supersedes v1.0 (which remains
frozen). Remediated membership workspaces (WS1/WS4), added the Type-I backbone
reference phylogeny (WS3, IQ-TREE2 Q.PFAM+F+R6), and redesigned the benchmark
with hard negatives (WS5). API v1.1.

## [1.0] — 2026-07-30

First release, built in the notebook/research-pipeline era from UniProtKB
2026_02 with Pfam PF01036.25/PF18761.8 and 15 seeds (12 Type-I + 3
heliorhodopsin). 5,361 proteins; 12 tables; 10/10 release checks pass.
