# Web data export (PR-1; schema 1.1.0 since PR-2, 1.2.0 since PR-4, 1.3.0 since PR-4a)

`tools/export_web_data.py` turns the official v2.1.0 core and audit SQLite files plus the frozen reference package into the
static JSON/FASTA/Newick/PDB files the website reads. It uses the Python standard library only and opens the
database read-only. The contract is `WEB_DATA_CONTRACT.md`; normative shapes are
`web/src/data/schemas/web-data.schema.json` (TypeScript: `web/src/data/types.ts`, generated).

## Dataset v2.1.0

Since dataset v2.0.0 the exporter reads the v2 core and audit SQLite files (see `WEB_DATA_CONTRACT.md` section 17).
CI fetches both from the GitHub Release `v2.1.0`; until those assets are uploaded the fetch step reports
`BLOCKED_DATA_SOURCE`. Every check also runs against a local build, for example `work/v210_rebuild`:

```bash
export MRDB_DB200=$PWD/work/v210_rebuild/db/microrhododb_v2.1.0.sqlite
export MRDB_AUDIT200=$PWD/work/v210_rebuild/db/microrhododb_v2.1.0_audit.sqlite
export MRDB_DB170=/path/to/releases/v1.7.0/db/microrhododb_v1.7.0.sqlite    # optional: v1.7.0 -> v2.1.0 change check
python web/scripts/fetch_release_db.py --db "$MRDB_DB200"                   # verifies size + SHA-256 against BINARIES.md
python web/scripts/fetch_release_db.py --audit --db "$MRDB_AUDIT200"
python tools/export_web_data.py --db "$MRDB_DB200" --audit "$MRDB_AUDIT200" --out web/public/data
python -m pytest -q tests/test_web_*.py tests/test_fetch_release_db.py      # read MRDB_DB200 / MRDB_AUDIT200
python web/scripts/pr6_scientific_audit.py --out /tmp/pr6 && python web/scripts/pr6_audit_mutations.py --out /tmp/pr6
python web/scripts/build_site_artifact.py --out /tmp/pages-artifact          # reads MRDB_DB200 / MRDB_AUDIT200
python web/scripts/verify_site_artifact.py /tmp/pages-artifact --repo .     # V1-V11
```

## Commands

```bash
# 1. Get the core and audit databases (CI: from the GitHub Release v2.1.0; verified against BINARIES.md,
#    SHA-256 + size); exit 2 + BLOCKED_DATA_SOURCE if the Release/asset is absent
python web/scripts/fetch_release_db.py
python web/scripts/fetch_release_db.py --audit
# optional: the v1.7.0 database for the v1.7.0 -> v2.1.0 record-change test (MRDB_DB170)
python web/scripts/fetch_release_db.py --tag v1.7.0 --asset microrhododb_v1.7.0.sqlite \
  --dest releases/v1.7.0/db/microrhododb_v1.7.0.sqlite

# 2. Export (default output web/public/data/, which is gitignored); the audit file is read from beside --db
python tools/export_web_data.py                 # --db, --audit, --out, --expected-sha256, --repo are optional

# 3. Validate (gate G1)
python -m pytest -q tests/test_web_export.py tests/test_fetch_release_db.py

# 4. After editing the schema, regenerate and check the TypeScript types
python web/scripts/schema_to_ts.py && python web/scripts/schema_to_ts.py --check

# Support-label audit (owner review item; WEB_BASELINE_AUDIT.md section 10.2)
python web/scripts/pr1_support_label_audit.py
```

## Inputs and checks (fail closed)

| Input | Check | On failure |
|---|---|---|
| `releases/v2.1.0/db/microrhododb_v2.1.0.sqlite` (or `--db`) | SHA-256 `f915f77e...1d46` | exit 2 `BLOCKED_DATA_SOURCE` |
| `releases/v2.1.0/db/microrhododb_v2.1.0_audit.sqlite` (or `--audit`) | SHA-256 `3856cb15...846e` | exit 2 `BLOCKED_DATA_SOURCE` |
| `refpkg/MR_RT_005/{tree/MR_RT_005.rooted.treefile, tree/run1.treefile, tips.tsv, clades/*.tsv}` | `refpkg/MR_RT_005/SHA256SUMS`; rooted tree pinned | exit 2 `BLOCKED_DATA_SOURCE` |
| `predicted_structure.pdb_file` (stored release-relative, e.g. `structures/B0R633_esmfold.pdb`) | resolved by `releases/*/<pdb_file>`; exactly one match; SHA-256 equals the frozen value | exit 3 `STRUCTURE_SOURCE_ANOMALY` |
| Any contract invariant (empty strings outside `EMPTY_STRING_RULES`, tip/clade mismatches, distribution totals vs denominators, ...) | in-exporter `require(...)` | exit 4 `CONTRACT_VIOLATION` |

The exporter writes into `<out>/.staging-v2.1.0/` and renames it into place. It only replaces an existing
`<out>/v2.1.0/` that contains `export_manifest.json` (a previous export).

## Output (`<out>/`)

```
current.json                         {"dataset_release","path","schema_version"}
v2.1.0/manifest.json                 release, input checksums, counts, exporter commit + git_dirty (no timestamps)
v2.1.0/summary.json                  36 metrics + 22 distributions, each with its SQL (or source file) and denominator
v2.1.0/records-index.json            5,466 rows x 46 columns (Browse / search; 25 in schema 1.0.0)
v2.1.0/accessions.json               by_source (5,466) and by_mrdb (5,299)
v2.1.0/records/MRDB*.json            5,299 entries; every v_master column, PDB links, AFDB, predicted, publications
v2.1.0/sequences/corpus.fasta        5,466 sequences
v2.1.0/structures-index.json         438 PDB entries, 2 predicted models, AFDB URL template
v2.1.0/structures/predicted/*.pdb    byte copies of releases/v1.0/structures/{A0A9X2L7U0,B0R633}_esmfold.pdb
v2.1.0/evidence-index.json           E1 set, call conflicts, curated overrides, policies
v2.1.0/clades.json                   18 level-1 clades + 2 backbone groups, 28 subclades, function consensus, support audit
                                     (+ IQ-TREE run1 SH-aLRT/UFBoot numbers, threshold flag, clade_rule; schema 1.1.0)
                                     (+ mrca_node, placement_counts, e1_anchors, representatives; schema 1.2.0)
                                     (+ assignment_counts, placement_counts.by_call_and_qc, placement_only_records; 1.3.0)
v2.1.0/vocabulary.json               membership-status, function-class, E1-E5 and clade-state definitions (schema 1.1.0)
v2.1.0/phylogeny/                    rooted Newick (byte copy), tips, clade_tips, tree_stats, support_audit, robustness, preview.svg
                                     schema 1.2.0: explorer.json (941 nodes, 471 tips, run1 support, edge_map),
                                     run1.treefile (byte copy)
v2.1.0/publications.json             121 publications, 255 active links, 7 inactive links (audit only)
v2.1.0/watchlist.json                181 candidates, isolated from the corpus
v2.1.0/export_manifest.json          sha256/bytes/records of every other file
```

Determinism: sorted keys, compact separators, UTF-8, `allow_nan=False`, trailing newline, stable row order, full
precision floats, no wall-clock timestamps. Two exports at the same commit are byte-identical (tested).

Schema 1.1.0 (PR-2), 1.2.0 (PR-4) and 1.3.0 (PR-4a) are additive; see `WEB_DATA_CONTRACT.md` sections 11, 12 and 13. The website build (`web/`, `npm run build`)
reads this export from `web/public/data/`; run the exporter before building or running the browser tests.
