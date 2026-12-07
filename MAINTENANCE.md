# Maintenance, hosting and sustainability

This file states how MicroRhodoDB is kept up to date and what happens if maintenance stops. Decided by the lead
maintainer on 2026-10-24.

## Maintainers and contact

- Lead maintainer: CongJian Li (GitHub `CongjianL`)
- Contact: GitHub issues on `CongjianL/MicroRhodoDB` are the only support channel; there is no e-mail contact.
- Issues and data corrections: GitHub issues on `CongjianL/MicroRhodoDB`

## Update cadence

- **Corpus updates:** irregular, best effort: there is no fixed schedule; a new corpus release is made when
  resources allow. Each update re-retrieves PF01036/PF18761 proteins, records the UniProtKB release and retrieval date per
  record (`sequence_source.source_release`), and reports InterPro counts with retrieval dates.
- **Curation updates:** literature-driven E1 changes and error corrections reported by users are batched into
  the next minor release. Every curator decision is recorded with decider and date in the release database.
- **Versioning:** semantic versions. Released databases are immutable; corrections always go into a new release
  with a `CHANGELOG.md` entry.

## Identification bundles (release step)

Every dataset release gets an identification bundle (`docs/adr/0002-online-identification-server.md`). After the
release database is final:

1. `python tools/build_identify_bundle.py releases/v<version> --pin` writes
   `work/identify_bundles/mrdb-identify-bundle_v<version>.tar.gz` and records its size and SHA-256 in
   `src/microrhododb/identify/bundles.json`. Build with the `workflow/envs` environment: another SQLite version may
   write the slim database with other bytes.
2. Run `pytest tests/test_identify_bundle.py tests/test_identify_wheel.py`.
3. Attach the archive to the release's GitHub Release and list it in `BINARIES.md`.

## Identification notebook (release check)

`notebooks/mrdb_identify_colab.ipynb` installs the git tag named in its `MRDB_TAG`, which a test keeps equal to the
package version. After tagging a package version (and before announcing it):

1. Open `https://colab.research.google.com/github/CongjianL/MicroRhodoDB/blob/v<version>/notebooks/mrdb_identify_colab.ipynb`.
2. Run all cells with `UPLOAD = True` and upload `tests/data/identify/queries.faa`.
3. Compare the downloaded `verdicts.json` with `web/tests/fixtures/identify/verdicts_v<dataset>.json`: the
   `verdicts`, `dataset_release` and `database_sha256` must be equal (`tool.git_commit` differs).
4. Open it on the website's Identify page; it must be accepted.

Before tagging, `MRDB_IDENTIFY_ENV_SOLVE=1 pytest tests/test_identify_notebook.py` checks that
`workflow/envs/identify.yml` still resolves on linux-64.

## Hosting

| Component | Location | Term |
|---|---|---|
| Source, flat files, browser | GitHub repository `CongjianL/MicroRhodoDB` | while the account exists |
| Browser (live) | GitHub Pages, https://congjianl.github.io/MicroRhodoDB/site/ | no fixed term: online while the GitHub account and GitHub Pages remain available |
| Release databases and archives | GitHub Release assets | while the account exists; no archival deposit with a DOI exists yet |

The browser is a static site with no server component, so any static host (or a local copy opened from disk)
can serve it.

## Funding

No dedicated funding.

## End of life

If active maintenance stops:

1. The final release stays available on GitHub (repository and Release assets) for as long as the account exists.
2. The README will state the date maintenance ended and the last release.
3. There is no named successor or institutional custodian.

Because every release is a self-contained SQLite file plus TSV/FASTA exports and a static browser, the data
remain usable without any running service.
