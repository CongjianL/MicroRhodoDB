# MicroRhodoDB

A versioned, evidence-aware knowledgebase of Type-I microbial rhodopsins. MicroRhodoDB curates the
UniProtKB proteins that carry the Pfam bacteriorhodopsin-like domains PF01036 and PF18761 and gives each one:

- an explicit **membership status** (Type-I member, candidate, boundary family, heliorhodopsin outgroup, decoy);
- a placement on the **MR_RT_005 reference tree** (471 tips) with named clades (15 of the 20 level-1 groups are
  named after a characterised member; 5 carry provisional names, marked in the data);
- a **function-evidence level** (E1 experimental ... E5 none) with the basis of every call, conflict flags and
  linked publications;
- QC, redundancy, AlphaFold DB, retinal-pocket and GTDB taxonomy annotations.

Every release is an immutable SQLite database with SHA-256 checksums. Earlier releases are never modified.

## Current release: v2.2.0 (schema `v210.1`)

A record is one unique sequence; a source entry is one UniProtKB protein with that sequence.

| | |
|---|---|
| Records | 5,299 records from 5,466 UniProtKB source entries (UniProtKB 2026_02 and 2026_03); 5,292 counted after excluding 7 engineered constructs |
| Membership | 2,996 Type-I members (2,619 core, 373 architecture-supported, 4 curated), 1,343 candidates, 487 boundary family, 353 heliorhodopsins, 120 decoy/rejected |
| Function evidence (counted records) | E1 117, E2 139, E3 1,318, E4 711, E5 3,007 |
| Function-call conflicts | 490 records flagged (`call_conflict = 1`) |
| Reference tree | MR_RT_005: 471 tips, 18 clades, 2 backbone groups and 28 subclades (MR_CLD5); 4,833 records placed, 4,014 records with a clade |
| Publications | 166 publications, 349 active record-publication links |
| Novel families | 138 records carry a family-HMM flag (best of five family HMMs beats PF01036); a Foldseek watchlist of 786 structure hits outside the corpus (181 `novel_family_candidate` rows); counts unaffected |
| Genome context | GTDB R232: a rhodopsin profile of all 199,923 species representatives (13,147 with a Type-I rhodopsin, 7,834 with a heliorhodopsin); prevalence per phylum among 124,672 high-quality genomes |

v2.2.0 corrects function calls. 536 signed curation decisions set or fix the calls of 131 records, among them a literature review
of the characterized proteins (417 papers), and 294 signed edits correct existing measurements and citations. 117 counted
records now have experimental (E1) evidence, and 366 records change their call, 236 of them because the unchanged rules
follow the new E1 records. Membership, the tree and the clades are those of v2.1.0; MRDB002830 is now marked as engineered.

v2.1.0 changed science for the first time since v1.7.0. It reads the whole rhodopsin domain of every record
(`record_domain`), applies 193 signed curation decisions for 51 records, and moves to the reference tree MR_RT_005, on which
a clade must pass the support cutoffs in at least two of three tree searches. The v1.7.0 clades (MR_CLD3) are linked to the
new ones in `clade_crosswalk`. `curation/v210/corrections_to_published_clades.md` lists the errors found in the published
clades, and `CHANGELOG.md` lists every change. v2.0.0 moved from one row per UniProtKB protein to one record per sequence, and v2.0.1 corrected one
value. The v1.x releases are described in `docs/RELEASE_HISTORY.md` and in their release notes.

**MicroRhodoDB-Env** is a separate companion database (accessions `MRDBE#######`) of the rhodopsin-family sequences
found by scanning genome collections outside UniProtKB, scored with the frozen MicroRhodoDB scorer. It holds
23,834 sequences from GTDB R232 and ten MGnify catalogues (including soil), 1,504 of them identical to a MicroRhodoDB
record. It is not part of MicroRhodoDB membership or counts. v0.3.0, released with v2.0.0, has the same content as
v0.2.0 in the v2 layout: 23,834 environmental records, 25,429 occurrences and 218,953 genomes, joined to MicroRhodoDB
records by sequence hash (`docs/DATA_MODEL.md` section 7). It is attached to the v2.x Releases and offered on the
website's Downloads page; v0.1.0 and v0.2.0 are attached to the v1.7.0 Release (`releases_env/`, `BINARIES.md`).

**How to read the evidence levels.** E1-E5 are levels of *evidence*, not of accuracy. E1 records have direct
experimental characterisation. In a blind re-annotation of 40 records per level, the stored call was reproduced
for E2 39/40, E3 39/40 and E4 22/40. The re-annotation was drafted with an AI assistant and reviewed by the curator,
and the annotator also used homology, so this measures reproducibility, not ground truth. A leave-one-clade-out test
on the 76 unique E1 sequences of v1.6.0 gives the out-of-sample estimate: when a record's own clade is hidden, the inherited
(legacy) class is correct for 52/70 records (0.743, 95% CI 0.63-0.83), against 36/76 (0.47) for transferring the
class of the nearest other characterised protein. E3/E4 classes are inherited v1.4 labels; when they agree with the
motif evidence the basis reads `legacy_v14_concordant_motif`. Treat E4 calls as hypotheses.

**E5 mixes two cases.** The rules make E2-E4 calls only for Type-I members, so every candidate, boundary-family,
heliorhodopsin and decoy record is E5 unless a signed decision gives it an experimental call (12 counted non-members in
v2.2.0 are E1 or E2). 2,289 of the 3,007 counted E5 records are not members; only 718 E5 records are
members for which the evidence was insufficient. Filter on `membership_status` before reading E5 as "no evidence".
Membership needs a score of at least 0.86, while the command-line scorer's recommended discovery threshold is 0.70
(`typeI_detected_070`), so a sequence the CLI detects can be a candidate in the database with no function call.

## Getting the data

The SQLite databases are not in git. The v2.2.0 files are attached to the GitHub Release
[v2.2.0](https://github.com/CongjianL/MicroRhodoDB/releases/tag/v2.2.0) (mirror: https://microrhododb.org/downloads/v2.2.0/) and the v1.x
databases to the GitHub Release [v1.7.0](https://github.com/CongjianL/MicroRhodoDB/releases/tag/v1.7.0);
`BINARIES.md` lists every file with its size and SHA-256.

The website’s Downloads page also provides a sequences FASTA, a discovery kit with reference-set FASTAs,
and a structure index with experimental mmCIF files and a script for fetching AlphaFold DB models.

```bash
python web/scripts/fetch_release_db.py    # downloads releases/v2.2.0/db/microrhododb_v2.2.0.sqlite and verifies it
```

## Quick start

**Browser.** The hosted website is at https://microrhododb.org/, mirrored at
https://congjianl.github.io/MicroRhodoDB/site/ (see `MAINTENANCE.md`).
A self-contained copy of the v1.6.0 browser is in `site/`: open `site/index.html` in any modern browser (no server
needed). Routes: `#/record/<MRDB or UniProt accession>`, `#/search` (Smith-Waterman/BLOSUM62 against all 5,466
records, top 10 hits), `#/novel`, `#/about`. The website for v2.2.0 is built from `web/` (see `docs/DEVELOPMENT.md`).

**Command-line search** (full membership score, nearest neighbour and appended identification verdicts; needs HMMER 3.4, DIAMOND 2.1.10, MAFFT 7.526 and EPA-ng 0.3.8 from the pinned env):

```bash
conda env create -f workflow/envs/mrdb.lock.yml && conda activate mrdb   # Linux; on Apple-silicon macOS use workflow/envs/mrdb.macos-arm64.yml
python tools/mrdb_search.py my_proteins.faa -o hits.tsv                 # default: releases/v1.7.0
```

**Python API (v2.2.0).** Install `pip install microrhododb==2.2.0` and download the core file with the fetch
command above, or set `MRDB_DB` to a core file you built
([build instructions](docs/BUILD_PIPELINE.md#v200-python-api)). It also opens v2.0.x files. For v1.x databases, install `microrhododb==1.7.3`.

Each record is one unique sequence with an MRDB accession. Each UniProtKB protein
with that sequence is a source entry. The 5,299 records have 5,466 source entries.

```python
from microrhododb import MicroRhodoDB

with MicroRhodoDB() as db:
    db.records(counted=True)  # 5,292 records, excluding seven engineered constructs
    db.records(membership_status="typeI_member_core", evidence_level="E1")
    record = db.get("P02945")  # same dict as db.get("MRDB000001")
    print([entry["source_acc"] for entry in record["source_entries"]])
    db.source_entries("MRDB000001")
    db.fasta(["MRDB000001", "P02945"])  # one FASTA sequence
    db.function_evidence(level="E1")
    db.measurements("P02945")  # one source entry
    db.publications("MRDB000001")  # active links for all its source entries
    db.data_dictionary("function_call")
```

The API opens files read-only. `db_path` takes precedence over `MRDB_DB`.
The default is `releases/v2.2.0/db/microrhododb_v2.2.0.sqlite`.
A missing path raises an error. For `loco_validation()` and `novel_family_funnel()`,
pass `audit_path` or set `MRDB_AUDIT` to `microrhododb_v2.2.0_audit.sqlite`.
The audit file also contains the blind audit. See the [method changes](CHANGELOG.md#200---2026-12-17).

**SQL (v1.7.0).** The database is plain SQLite. Start from the view `v_master` (one row per record) or `v_counted`
(engineered constructs excluded). Every table and column is described in the `data_dictionary` table, also
shipped as `releases/v1.7.0/tables/data_dictionary_v170.tsv`.

**Flat files.** `releases/v1.7.0/tables/` holds TSV exports (records, function evidence, publication links,
call conflicts, engineered constructs, LOCO validation, clade-function consensus, blind audit, Foldseek watchlist,
novel-family layer, data dictionary; new in v1.7.0: curation decisions, genome occurrences, the species rhodopsin
profile, prevalence per phylum, MR_CLD4 clades and record assignments, scan parameters) and `sequences_v170.fasta`. Tentative clade
calls are marked in every export (`clade_confidence`, and `clade_display` = `TENTATIVE:<clade>`).

## Identify your own sequences

Each protein query gets a verdict against the frozen release. The verdict reports *detection* (Type-I rhodopsin at
the gated 0.70 threshold, heliorhodopsin, rhodopsin-like outside Type-I, or no rhodopsin), MR_CLD5 clade and
subclade placement on the release's reference tree (MR_RT_005) for Type-I queries, and any release records with the identical sequence. A
*function hint* reports the function of the nearest E1 record in that clade when the helix-C motifs are equal. As
the release's E2 rule, it is given only to a Type-I member: a query identical to a member record, or one that meets
the member criteria (score at least 0.86, retinal lysine, complete core). Detected candidates are placed without a
hint. Treat the hint as a hypothesis. `tools/mrdb_search.py` includes the same verdict columns. See `GLOSSARY.md` for terms.

**Online.** **Identify → Submit sequences** accepts pasted protein FASTA or a single file you choose or drag onto the form. The default limits are
500 sequences and 1 MB per submission. The server processes sequences in the United States and deletes them
after 7 days. Keep confidential sequences on your own computer. [Open Identify](https://microrhododb.org/#/identify)

**Local.** The linux/amd64 container includes the tools and the v2.2.0 identification bundle:

```bash
docker run --rm --platform linux/amd64 -v "$PWD:/work" -w /work --user "$(id -u):$(id -g)" \
  ghcr.io/congjianl/mrdb-identify:2.2.0 my_proteins.faa -o verdicts.tsv --json verdicts.json
```

Install `mrdb-identify` from Bioconda together with HMMER, DIAMOND, MAFFT and EPA-ng. Bioconda may still offer 2.1.0
for a while, which cannot fetch the v2.2.0 bundle; check `mrdb-identify --version`, and until it reports 2.2.0 use the
container image or the PyPI installation below.

```bash
conda install -c conda-forge -c bioconda mrdb-identify
```

For a PyPI installation, use the pinned Linux environment for the command-line tools and Python dependencies.

```bash
curl -fsSLO https://raw.githubusercontent.com/CongjianL/MicroRhodoDB/main/workflow/envs/identify.yml
conda env create -f identify.yml
conda activate mrdb-identify
pip install mrdb-identify==2.2.0
```

With either installation, fetch the bundle and run identification.

```bash
mrdb-identify fetch v2.2.0
mrdb-identify my_proteins.faa -o verdicts.tsv --json verdicts.json
```

Read `verdicts.tsv` for the identification and top nearest record, or `verdicts_nearest.tsv` for the ranked records.
The default search reports up to ten nearest records from E1–E5. Use `--reference-set E3` to search E1–E3 or
`mrdb-identify reference-sets --export work/reference_sets` to export all five sets. Choosing a set only changes
the nearest records. The JSON file includes search settings and the structured verdicts.
To identify against an earlier release, fetch its bundle and name it: `--release v1.7.0` places queries on MR_RT_003 with
MR_CLD3 clades.

When nearest records are searched, `mrdb-identify` also writes `<out>_alignment.faa` (`verdicts_alignment.faa`
in the example). It aligns each query's rhodopsin domain with up to five nearest records and includes
bacteriorhodopsin for PF01036. Use `--alignment-out FILE` to choose a path. This flag requires the nearest-record
search. The JSON names the alignment in `alignment_faa`, relative to the verdict file when possible, and lists
EPA-ng branches for placed queries in `placement_branches` with their LWR, pendant length and distal length.

The identification report includes the rhodopsin domain score and coverage, TM-helix count, retinal Schiff-base
lysine, key motif and placement LWR. Seven TM helices are consistent with a rhodopsin. Other counts generate a
warning alongside the identification.

`--tm auto` (the default, overridable with `MRDB_TM`) tries TMbed first and then a local TMHMM 2.0 installation.
Choose `--tm tmbed`, `--tm tmhmm` or `--tm none` explicitly. Install TMbed with
`pip install "transformers<5" git+https://github.com/BernhoferM/TMbed`. Its first run downloads the ProtT5 model.
For a model already on disk, set `MRDB_TMBED_MODEL` to its directory. Obtain TMHMM under your own licence
and point `--tmhmm PATH` or `MRDB_TMHMM` to the executable, or put `tmhmm` on PATH.
[DTU Health Tech TMHMM 2.0](https://services.healthtech.dtu.dk/services/TMHMM-2.0/)

The Python API is available from `mrdb_identify`. Existing callers can install `microrhododb[identify]` and
keep using `from microrhododb.identify import identify`.

```python
from mrdb_identify import identify
for v in identify("my_proteins.faa"):
    print(v.query, v.detection, v.clade_id, v.function_hint, v.hint_reference)
```

## Reproducing the release

Each release is built from the database of the release before it plus signed curation files:

| Target | Input database | Re-executable from public files? |
|---|---|---|
| v2.2.0: `snakemake -c 4 all_v220 --config v220_release_date=2026-12-22` (536 signed decisions and 294 signed evidence edits; v1.7.0 still rebuilt 100/100) | v2.1.0 (on the v2.1.0 GitHub Release, or rebuilt by `all_v210`) | Yes (SHA-256 in `BINARIES.md`) |
| v2.1.0: `snakemake -c 4 all_v210 --config v210_release_date=2026-12-20` (signed decisions, `record_domain`, MR_RT_005; v1.7.0 still rebuilt 100/100) | v2.0.1 (on the v2.0.1 GitHub Release, or rebuilt by `all_v201`), `refpkg/MR_RT_005` | Yes (SHA-256 in `BINARIES.md`); the tree searches behind the package took days and are not part of the target (`pipeline/v210/README.md`) |
| v2.0.1: `snakemake -c 1 all_v201` (one signed correction; v1.7.0 still rebuilt 100/100) | v2.0.0 (on the v2.0.0 GitHub Release, or rebuilt by `all_v200`) | Yes (SHA-256 in `BINARIES.md`) |
| v2.0.0: `snakemake -c 4 all_v200` (deterministic transform; v1.7.0 rebuilt 100/100 from core + audit) | v1.7.0 (on the v1.7.0 GitHub Release) | Yes (SHA-256 in `BINARIES.md`) |
| v1.7.0: `snakemake -c 1 all_v170` (byte-identical to the shipped DB; 12 release tests) | v1.6.2 (on the v1.7.0 GitHub Release), `envpkg/gtdb_r232`, `refpkg/MR_RT_004` | Yes; the genome scan and trees behind the packages were run on a cluster (`pipeline/env_scan/README.md`) |
| MicroRhodoDB-Env v0.1.0 / v0.2.0: `snakemake -c 1 all_envdb_v010 all_envdb_v020` (byte-identical) | v1.6.2, `envpkg/` | Yes (as above) |
| MicroRhodoDB-Env v0.3.0: part of `snakemake -c 4 all_v200` (rule `rebuild_env_v030`) | Env v0.2.0 | Yes (SHA-256 in `BINARIES.md`) |
| v1.6.2: `snakemake -c 1 all_v162` (about a minute; 94/94 objects identical to the shipped DB) | v1.6.1 (on the v1.6.1 GitHub Release) | Yes |
| v1.6.1: `snakemake -c 1 all_v161` (seconds; 93/93 objects identical to the shipped DB) | v1.6.0 (on the v1.6.1 GitHub Release) | Yes |
| v1.6.0: `snakemake -c 4` (about 1 minute; 91/91 objects identical) | v1.5.0 | Not yet: the v1.5.0 database is not published (checksum in `BINARIES.md`) |
| v1.5.0 corpus, tree, placement and evidence build (`all_v150`) | v1.5.0 work directory | No: kept as a record only |

```bash
conda env create -f workflow/envs/mrdb.lock.yml && conda activate mrdb
# the fetch script defaults to the v2.2.0 core; the v1.x databases need the Release tag, asset and destination
python web/scripts/fetch_release_db.py --tag v1.7.0 --asset microrhododb_v1.6.2.sqlite --dest releases/v1.6.2/db/microrhododb_v1.6.2.sqlite
python web/scripts/fetch_release_db.py --tag v1.7.0 --asset microrhododb_v1.7.0.sqlite --dest releases/v1.7.0/db/microrhododb_v1.7.0.sqlite   # compared with the rebuild
snakemake -c 1 all_v170          # writes to work/v170_rebuild/ and checks it with the v1.7.0 release tests
python -m pytest -q tests/       # tests that need an absent database skip
```

`workflow/README.md` lists which steps are re-executable and which were run outside the workflow (literature
sweep, novel-family search, blind audit, Foldseek queries); `docs/LEGACY_AND_MISSING_COMPONENTS.md` records what
the repository does not contain for the releases before v1.5.0.

## Repository layout

| Path | Content |
|---|---|
| `releases/v1.7.0/` | last v1 release: tables, scorer files, build log, notes, `SHA256SUMS` (DB on the GitHub Release) |
| `releases/v1.6.2/`, `releases/v1.6.1/`, `releases/v1.6.0/` | previous releases (each the base of the next): tables, scorer files, validation, notes |
| `releases_env/` | MicroRhodoDB-Env v0.1.0 and v0.2.0: data dictionaries and `SHA256SUMS` (DBs on the v1.7.0 GitHub Release; v0.3.0 is on the v2.x Releases and keeps its dictionary in the database) |
| `envpkg/` | frozen genome-scan packages (GTDB R232, MGnify), inputs of v1.7.0 and MicroRhodoDB-Env |
| `releases/v1.5.0/`, `releases/v1.4.0/`, `releases/v1.3.0/`, `releases/v1.0/` | immutable earlier releases (base of v1.6.0; read by the historical tests) |
| `curation/v220/`, `curation/v210/`, `curation/v201/`, `curation/v170/`, `curation/envdb_v0*/`, `curation/v162/`, `curation/v161/`, `curation/v160/` | signed curator decisions, publication metadata, data-dictionary definitions, audit inputs |
| `pipeline/v220/`, `pipeline/v210/`, `pipeline/v201/`, `pipeline/v200/`, `pipeline/v170/`, `pipeline/envdb/`, `pipeline/v162/`, `pipeline/v161/`, `pipeline/v160/` | release builds, data dictionaries, validation analyses, DB comparison |
| `pipeline/env_scan/` | GTDB R232 and MGnify genome scan, trees, placements and packaging (run on a Slurm cluster) |
| `pipeline/construction_review/` | read-only checks of the build method (helix-C motif, specificity by negative class, placement) |
| `pipeline/v150/`, `pipeline/v140/` | v1.5.0 build and the v1.4.0 scorer/feature modules the scorer still imports |
| `refpkg/MR_RT_005/`, `refpkg/MR_RT_003/`, `refpkg/MR_RT_004/` | reference tree packages: canonical from v2.1.0, canonical up to v2.0.1, supplementary (alignments, trees, clades, placements, model files) |
| `src/microrhododb/` | Python API |
| `tools/` | CLI search, exports, browser data builder, audit sampler |
| `site/` | static v1.6.0 browser |
| `web/` | website 2.0 source (see `docs/DEVELOPMENT.md`) |
| `workflow/` | Snakefile, config, pinned conda environments |
| `tests/` | release tests and the Playwright browser walkthrough |
| `docs/` | data model, architecture, release history, scientific scope; `docs/DEVELOPMENT.md` for website build and deployment |

## Integrity

```bash
cd releases/v1.7.0 && sha256sum -c SHA256SUMS
```

## Licence and citation

Data: CC BY 4.0 (GTDB-derived tables: CC BY-SA 4.0). Code: MIT. Cite the release you used via `CITATION.cff`. No DOI has been minted yet: cite the
release version and the GitHub Release (https://github.com/CongjianL/MicroRhodoDB/releases/tag/v2.2.0).
Maintenance, hosting and update policy: `MAINTENANCE.md`.
