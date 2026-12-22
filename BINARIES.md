# Binary files not committed to git

## v2.2.0

The website reads both SQLite files. The Python API needs the core file and optionally the audit file. v2.2.0 corrects
function calls with 536 signed curation decisions and 294 signed evidence edits (CHANGELOG.md). The assets below are
staged locally for the maintainer to publish on GitHub Release `v2.2.0` and at
`https://microrhododb.org/downloads/v2.2.0/` by basename. Env v0.3.0 is a separate database, unchanged from v2.0.0.
The MR_RT_005 reference package is unchanged and stays on GitHub Release `v2.1.0`.

```bash
python web/scripts/fetch_release_db.py            # core file, verified against the table below
python web/scripts/fetch_release_db.py --audit    # audit file
```

The core and audit files are rebuilt from the v2.1.0 files with
`snakemake -c 4 all_v220 --config v210_core=... v210_audit=... v170_db=... v220_release_date=2026-12-22`
(`pipeline/v220/build_v220.py`; the date is the day the database was built). Two builds gave the same bytes. The
sequences FASTA and the Parquet archive are reproducible from the core file:

```bash
python tools/export_sequences_fasta.py --core releases/v2.2.0/db/microrhododb_v2.2.0.sqlite --out releases/v2.2.0/microrhododb_v2.2.0_sequences.fasta
python pipeline/v200/export_parquet_v200.py --core releases/v2.2.0/db/microrhododb_v2.2.0.sqlite --out-dir work/v220_rebuild/parquet
python tools/pack_parquet_archive.py work/v220_rebuild/parquet releases/v2.2.0/microrhododb_v2.2.0_parquet.tar.gz
```

| Path | Bytes | SHA-256 |
|---|---|---|
| `releases/v2.2.0/microrhododb_v2.2.0_sequences.fasta` | 2427191 | `9e1f7b3b9e5320fdf9fee63c4b24bbe5b62fb869109f8b8a9e56443d0cc70a62` |
| `releases/v2.2.0/db/microrhododb_v2.2.0.sqlite` | 103870464 | `c1f31709cdc6d0ac7d66963db01acc9064e781324fd623cef19e2b3bb54f4f24` |
| `releases/v2.2.0/db/microrhododb_v2.2.0_audit.sqlite` | 20975616 | `8796cc0adb48cb52ceb206d371afaeef7e0f9d38efd76efc047c7376b54e3f01` |
| `releases/v2.2.0/microrhododb_v2.2.0_parquet.tar.gz` | 12018315 | `b49cc65f13b085a7bcd3c9b3434f24552aa26777e065d13d4062c762ace39d6e` |
| `releases/v2.2.0/data_dictionary_v220.tsv` | 216440 | `64df58f7405bed4b72867f92843fbe1d01241e12c6b31ded9dc1cb38d88416a2` |
| `releases/v2.2.0/data_dictionary_audit_v220.tsv` | 142642 | `6fc031e9107046fb6a72dc8007d6d90d56fa961b62a9204848859b14ba1d2eec` |
| `releases/v2.2.0/db/microrhododb_env_v0.3.0.sqlite` | 107700224 | `e7f9c1fc67e8bcfd152c72272a70cfbe44f577c98cc39b3e2c21106f82dc46a3` |

## v2.1.0

Superseded by v2.2.0. The files stay on GitHub Release `v2.1.0` and at `https://microrhododb.org/downloads/v2.1.0/`,
with the MR_RT_005 reference package; v2.2.0 is rebuilt from the two SQLite files below. They are rebuilt from the
v2.0.1 files with `snakemake -c 4 all_v210 --config v210_release_date=2026-12-20`.

| Path | Bytes | SHA-256 |
|---|---|---|
| `releases/v2.1.0/microrhododb_v2.1.0_sequences.fasta` | 2427370 | `9a00293e4b5bd1b5b03bb45c772aa056ad931fccc115201fc66f6b95e7caa09f` |
| `releases/v2.1.0/db/microrhododb_v2.1.0.sqlite` | 103686144 | `f915f77ecd4da074f9fa584d5eb6803e489fb4f093346051584b36bd4ccf1d46` |
| `releases/v2.1.0/db/microrhododb_v2.1.0_audit.sqlite` | 20234240 | `3856cb1512d232a3d151728ad51722c5c1649f8eaf8d1e88fb1e3ce09264846e` |
| `releases/v2.1.0/microrhododb_v2.1.0_parquet.tar.gz` | 11982735 | `348962377e116bdbbd1d0f88d2204c77f9d33fb3ab4449ce7afa23c5d4cbf4d3` |
| `releases/v2.1.0/data_dictionary_v210.tsv` | 216440 | `8040032cb26a3926e10da65cdbad6948575c4f041802668c08579040b8604c69` |
| `releases/v2.1.0/data_dictionary_audit_v210.tsv` | 142642 | `39af7e876ae47a8b51d69687167e75d3236c1423772c3a65dced3ab475935328` |
| `releases/v2.1.0/db/microrhododb_env_v0.3.0.sqlite` | 107700224 | `e7f9c1fc67e8bcfd152c72272a70cfbe44f577c98cc39b3e2c21106f82dc46a3` |

## v2.0.1

Superseded by v2.1.0. The files stay on GitHub Release `v2.0.1` and at `https://microrhododb.org/downloads/v2.0.1/`;
v2.1.0 is rebuilt from the two SQLite files below. They are rebuilt from the v2.0.0 files with
`snakemake -c 1 all_v201`.

| Path | Bytes | SHA-256 |
|---|---|---|
| `releases/v2.0.1/microrhododb_v2.0.1_sequences.fasta` | 2426752 | `20408d9ab0ce45f6b4050225d2e0acb1d2788fbbec28a7a320974a4c6fdcfdce` |
| `releases/v2.0.1/db/microrhododb_v2.0.1.sqlite` | 99725312 | `b035905c6d9f80be7adc323a24734352cbd8bd6ae6361ac608a397fcb34c34a3` |
| `releases/v2.0.1/db/microrhododb_v2.0.1_audit.sqlite` | 20078592 | `ad4cbfc895394dcb088127a6514b0671f64ed67ea8d67a464fbed87e129d411f` |
| `releases/v2.0.1/microrhododb_v2.0.1_parquet.tar.gz` | 11475054 | `d2da07d5f211d63759c8569a6d92cd1f5d0f0976376d485dae41e49712b605db` |
| `releases/v2.0.1/data_dictionary_v201.tsv` | 207224 | `25710f71e01a24a2dd12e3039903a489cd642490ba5841a529dd21aaad882b75` |
| `releases/v2.0.1/data_dictionary_audit_v201.tsv` | 142642 | `2e26eab22954eb7fda5d4c5787035a795b2052047532f45644e0346b3ad6e515` |
| `releases/v2.0.1/db/microrhododb_env_v0.3.0.sqlite` | 107700224 | `e7f9c1fc67e8bcfd152c72272a70cfbe44f577c98cc39b3e2c21106f82dc46a3` |

## v2.0.0

Superseded by v2.0.1. The files stay on GitHub Release `v2.0.0` and at `https://microrhododb.org/downloads/v2.0.0/`;
v2.0.1 is rebuilt from the two SQLite files below. They are rebuilt from v1.7.0 with `snakemake -c 4 all_v200`.

| Path | Bytes | SHA-256 |
|---|---|---|
| `releases/v2.0.0/microrhododb_v2.0.0_sequences.fasta` | 2426752 | `20408d9ab0ce45f6b4050225d2e0acb1d2788fbbec28a7a320974a4c6fdcfdce` |
| `releases/v2.0.0/db/microrhododb_v2.0.0.sqlite` | 99725312 | `ba05fcac5acaea4fd0a660351da18f5acf0bd7861cdbe7fc8b416aa423c86cca` |
| `releases/v2.0.0/db/microrhododb_v2.0.0_audit.sqlite` | 20074496 | `dbcb1e8e86018307c607a3258473381e0a980a1a75e0145e297e5a8ec287c14d` |
| `releases/v2.0.0/microrhododb_v2.0.0_parquet.tar.gz` | 11475108 | `33bf945c4ac69566c4505ad90069d2c6f7e6bf1249ad089e466032fdfc74e0f0` |
| `releases/v2.0.0/data_dictionary_v200.tsv` | 207224 | `d4794ce8cf3db8b9a0372d55fc54e797d169a0bef92804cf0a3d40107c3b3169` |
| `releases/v2.0.0/data_dictionary_audit_v200.tsv` | 142642 | `248558d2fcc78779f746b872e6c894555aebbd6bd50c21d8e3e25359e23a811b` |
| `releases/v2.0.0/db/microrhododb_env_v0.3.0.sqlite` | 107700224 | `e7f9c1fc67e8bcfd152c72272a70cfbe44f577c98cc39b3e2c21106f82dc46a3` |

## v1.7.0

Identification used the v1.7.0 bundle until v2.1.0. The v1.x databases are available from that release.

| Path | Bytes | SHA-256 |
|---|---|---|
| `releases/v1.6.0/db/microrhododb_v1.6.0.sqlite` | 33464320 | `379a254356c6489a2b9e0600d501d76d22bc8e3ced4cfbdd5160fb00c3dce17f` |
| `releases/v1.6.1/db/microrhododb_v1.6.1.sqlite` | 33525760 | `b8215cffa9d2fdab1e65b904f4bafbe9edf6578aed7b4fb028a890850e704c2d` |
| `releases/v1.6.2/db/microrhododb_v1.6.2.sqlite` | 33648640 | `7f2bf0c766ffa1f3f2730c493a1bbeca8b50871f6e2a2f462ab6f9c49dc03288` |
| `releases/v1.7.0/db/microrhododb_v1.7.0.sqlite` | 107900928 | `06d2bd8b50bb86c3b7652f20fd514e37cf4ab0afe445f6c378aa12ebfacd0974` |
| `releases_env/v0.1.0/db/microrhododb_env_v0.1.0.sqlite` | 98275328 | `553823669afaa837e6e5b03187ebfc2695dd1ce2532afb8a51925337ae0d7349` |
| `releases_env/v0.2.0/db/microrhododb_env_v0.2.0.sqlite` | 105144320 | `6272b17e9d99ea2604e6ea2fc7bdc12298e7748eeb12dfcefe474ab11d78e961` |

All six databases are attached to the GitHub Release `v1.7.0`; the v1.6.x databases are also on the Releases of
their own versions. v1.7.0 can be rebuilt from v1.6.2 with `snakemake -c 1 all_v170`, v1.6.2 from v1.6.1 with
`snakemake -c 1 all_v162`, and v1.6.1 from v1.6.0 with `snakemake -c 1 all_v161`; each rebuild is checked against
the checksums above.

MicroRhodoDB-Env is a separate database. It is not part of MicroRhodoDB membership or counts, and the CLI, the API
and the website do not read it. v0.2.0 (GTDB R232 + ten MGnify catalogues) keeps every v0.1.0 accession. Rebuild
them with `snakemake -c 1 all_envdb_v010 all_envdb_v020`; each needs `envpkg/` and the v1.6.2 database.

## Release archive

The `v1.6.0`, `v1.6.1`, `v1.6.2` and `v1.7.0` Releases also have a v1.6.0-only archive of the repository: the code, curation files, reference package and
`releases/v1.6.0/` (including the database above), without the earlier releases. `PACKAGE_NOTES.md` inside it says
how it was derived and what it cannot do (the Snakemake rebuild needs the v1.5.0 database, and the tests that compare
with earlier releases skip).

```bash
gh release download v1.6.0 -R CongjianL/MicroRhodoDB --pattern 'MicroRhodoDB_v1.6.0_only.tar.gz*'
sha256sum -c MicroRhodoDB_v1.6.0_only.tar.gz.sha256
```

| Release asset | Bytes | SHA-256 |
|---|---|---|
| `MicroRhodoDB_v1.6.0_only.tar.gz` | 11984255 | `d093ba26b72b512dbbc8550931a3763951fc3706a8a9f7ce49fffe5737f9fb14` |
| `MicroRhodoDB_v1.6.0_only.tar.gz.sha256` | 98 | `7cfe6a92b9b21e0513f16848dd1db3d3525dd820ab2d6effee65370f4d7bf886` |

## Identification bundles

`mrdb-identify fetch` checks the archive size and SHA-256 against `identify/src/mrdb_identify/bundles.json`, then
checks the size and SHA-256 of every file against the bundled manifest. The GitHub Release asset paths are
`<release-tag>/<asset>`. The project mirror uses the same paths below `https://microrhododb.org/downloads/`.

| GitHub Release | Asset | Bytes | Archive SHA-256 | Manifest SHA-256 |
|---|---|---|---|---|
| `v1.6.2` | `mrdb-identify-bundle_v1.6.2.tar.gz` | 1423085 | `951d7ad79c3c085f1f62889e899756d990a067b97a57b69ae6ca41b99ead6c4d` | `bcd1eb13ddb41923162d9558cab2db8cd866dbb4588ce7ee91dd6c9935ff38c1` |
| `v1.7.0` | `mrdb-identify-bundle_v1.7.0.tar.gz` | 1423786 | `aa9af91330a66424a31b0eb373e230c469ba2488116c73d3c88096ac40a5a2a5` | `fe3a2ee6adb78397ecc13c753120b03baacdf42f8913ca6cccbba8d88944e3b2` |
| `v2.1.0` | `mrdb-identify-bundle_v2.1.0.tar.gz` | 1421348 | `daf92d0f88ad1b93925d5536757b1287fe336679f2f1bc636ad2c114ea7ea79b` | `fdae028684738c342609b7f3770cd6c1f76538821348465b940cde4671f13c23` |
| `v2.2.0` | `mrdb-identify-bundle_v2.2.0.tar.gz` | 1421415 | `e8e25727bbd66608a05a0a5152cc056be87ae112761978db994672d51ad2dc37` | `705f3ea78e8cc7ba5a089806cdb42af1981d3c276d14908c61a8bfb1af7d74b2` |

The v2.1.0 bundle holds the current calls of the v2.1.0 core file and MR_RT_005, with the v1.7.0 scorer. It has format
1.1.0, which `mrdb-identify` 1.7.3 and earlier refuse. Three builds gave the same bytes.
The v2.2.0 bundle is built the same way from the v2.2.0 core file; the same command rebuilt the v2.1.0 bundle
with its pinned bytes.

The v1 archives were both rebuilt from the frozen databases with SQLite 3.54.1, matched their existing pins, and
installed from a local directory with `mrdb-identify fetch`. Both reproduced all five verdicts in
`web/tests/fixtures/identify/verdicts_v1.7.0.json`. The v1.7.0 database and manifest SHA-256s also match the
fixture. Each verdict file records its own release and tool version.

After release approval, upload from the main checkout's `work/bundles/` directory:

```bash
gh release upload v1.6.2 /Volumes/LexarSSD/projects/MicroRhodoDB/work/bundles/mrdb-identify-bundle_v1.6.2.tar.gz --clobber=false -R CongjianL/MicroRhodoDB
gh release upload v1.7.0 /Volumes/LexarSSD/projects/MicroRhodoDB/work/bundles/mrdb-identify-bundle_v1.7.0.tar.gz --clobber=false -R CongjianL/MicroRhodoDB
# v2.1.0: the bundle and the five reference sets with their checksum files
gh release upload v2.1.0 /Volumes/LexarSSD/projects/MicroRhodoDB/work/release-v2.1.0/identify/mrdb-*_v2.1.0* --clobber=false -R CongjianL/MicroRhodoDB
rsync -a /Volumes/LexarSSD/projects/MicroRhodoDB/work/release-v2.1.0/identify/mrdb-*_v2.1.0* vps:mrdb/downloads/v2.1.0/
# v2.2.0: the same, from work/release-v2.2.0/identify
gh release upload v2.2.0 /Volumes/LexarSSD/projects/MicroRhodoDB/work/release-v2.2.0/identify/mrdb-*_v2.2.0* --clobber=false -R CongjianL/MicroRhodoDB
rsync -a /Volumes/LexarSSD/projects/MicroRhodoDB/work/release-v2.2.0/identify/mrdb-*_v2.2.0* vps:mrdb/downloads/v2.2.0/
```

## Download archives

Build from the repository root with `python tools/build_download_archives.py --repo . --out work/downloads`.
The builder verifies each input against the frozen release or reference-package SHA256SUMS. Each archive has
a matching `.sha256` sidecar for `sha256sum -c`. The uncompressed USTAR digest also verifies the contents
when the local gzip implementation produces different compressed bytes.

| Asset | Bytes | Archive SHA-256 | Uncompressed tar SHA-256 |
|---|---:|---|---|
| `mrdb-detection-hmms_v1.7.0.tar.gz` | 194864 | `5aef464ad0cd9478de9f3bc26fea803b1d70ba662d1e069b59050e2906e5f445` | `c74d61e68eef9f92779e951e314e37123d53fd50edfe3d98454013d94bdd9fc9` |
| `mrdb-refpkg-MR_RT_003_v1.7.0.tar.gz` | 584156 | `6504e4d2a8dac2fa8fc0c362fca07a1d61d8ef3ced0b7083f792d3b3adb5cff8` | `0c9b26f540a58060f7559212a32cb663487974d998db46c68aa3567de7041ce3` |
| `mrdb-refpkg-MR_RT_005_v2.1.0.tar.gz` | 2444860 | `a93480492fda78f64937354951c015c236757cd510a21940c564894cad41d8ad` | `4a55a1db0c5e4579a3bff1c1a478583525439749fc292b7cd9a1275b5a9ac873` |

The MR_RT_005 package belongs to GitHub Release v2.1.0 and `https://microrhododb.org/downloads/v2.1.0/`. The other two are
published on GitHub Release v1.7.0 and at `https://microrhododb.org/downloads/v1.7.0/<asset>`:

```bash
gh release upload v1.7.0 work/downloads/mrdb-{detection-hmms,refpkg-MR_RT_003}_v1.7.0.tar.gz{,.sha256} --clobber=false -R CongjianL/MicroRhodoDB
rsync -a work/downloads/mrdb-{detection-hmms,refpkg-MR_RT_003}_v1.7.0.tar.gz{,.sha256} vps:mrdb/downloads/v1.7.0/
```

The Downloads page also links to the existing SQLite and identification bundle assets and their checksum
sidecars. From the main checkout, prepare the bundle sidecar and publish it after approval. The SQLite
sidecar is already a GitHub Release asset. Download it before syncing that database and checksum to the mirror.

```bash
(cd work/bundles && sha256sum mrdb-identify-bundle_v1.7.0.tar.gz) > work/downloads/mrdb-identify-bundle_v1.7.0.tar.gz.sha256
gh release upload v1.7.0 work/downloads/mrdb-identify-bundle_v1.7.0.tar.gz.sha256 --clobber=false -R CongjianL/MicroRhodoDB
gh release download v1.7.0 --pattern microrhododb_v1.7.0.sqlite.sha256 -D work/downloads -R CongjianL/MicroRhodoDB
rsync -a releases/v1.7.0/db/microrhododb_v1.7.0.sqlite work/downloads/{microrhododb_v1.7.0.sqlite,mrdb-identify-bundle_v1.7.0.tar.gz}.sha256 vps:mrdb/downloads/v1.7.0/
```

## Prior-release databases (not on the GitHub Release)

These are not currently published. They are needed only to rebuild v1.6.0 with the Snakemake workflow (from
v1.5.0) and for the tests that compare v1.6.0 with earlier releases; those tests skip when the databases are absent.
If you have a copy, place it at the path shown and check it against the SHA-256 below.

<!-- Column order differs from the table above on purpose: web/scripts/release_gate.py (RA-1) and
     web/scripts/fetch_release_db.py read `path | bytes | sha256` rows as GitHub Release assets. -->
| Path | SHA-256 | Bytes |
|---|---|---|
| `releases/v1.5.0/db/microrhododb_v1.5.0.sqlite` | `d715baf8af951cb5a78aa2f5db042c03b8fff788d2627fc6df2d97b67e88e33a` | 30932992 |
| `releases/v1.5.0/db/microrhododb_v1.5.0_env_pilot.sqlite` | `2fd572a8e7990da36215f939e7f61409ffef8a4a2889e8d9960536a37051852b` | 1400832 |
| `releases/v1.4.0/db/microrhododb_v1.4.0.sqlite` | `21342d94b207b6e0b9e8f313d3689ea962fc59c89503c287ee59de46061f6854` | 18759680 |
| `releases/v1.3.0/db/microrhododb_v1.3.0.sqlite` | `09ce39204f350e79df58ea0efc0512a24876d4e486e92ce156182a0207248e41` | 18034688 |
| `releases/v1.0/db/microrhododb_v1.0.sqlite` | `f15033ca5f5166cb0f09a57cb012a91e275ab498654ef6a66c58159c0daf7879` | 8667136 |

```bash
sha256sum -c <<'EOF'
379a254356c6489a2b9e0600d501d76d22bc8e3ced4cfbdd5160fb00c3dce17f  releases/v1.6.0/db/microrhododb_v1.6.0.sqlite
d715baf8af951cb5a78aa2f5db042c03b8fff788d2627fc6df2d97b67e88e33a  releases/v1.5.0/db/microrhododb_v1.5.0.sqlite
2fd572a8e7990da36215f939e7f61409ffef8a4a2889e8d9960536a37051852b  releases/v1.5.0/db/microrhododb_v1.5.0_env_pilot.sqlite
21342d94b207b6e0b9e8f313d3689ea962fc59c89503c287ee59de46061f6854  releases/v1.4.0/db/microrhododb_v1.4.0.sqlite
09ce39204f350e79df58ea0efc0512a24876d4e486e92ce156182a0207248e41  releases/v1.3.0/db/microrhododb_v1.3.0.sqlite
f15033ca5f5166cb0f09a57cb012a91e275ab498654ef6a66c58159c0daf7879  releases/v1.0/db/microrhododb_v1.0.sqlite
EOF
```

The v1.3.0 and v1.0 databases are needed only by the historical v1.4.0 test suite. v1.1 and v1.2.0 are not needed.

## Identification reference sets

Export a release's sets with `mrdb-identify reference-sets --release <tag> --export work/reference_sets`.
The command also writes a SHA-256 sidecar for each FASTA. Each FASTA record is one MRDB accession.

| FASTA | Records | Bytes | SHA-256 |
|---|---:|---:|---|
| `mrdb-reference-set_v1.7.0_E1.faa` | 76 | 24444 | `32529e4ac5b8b937877ed570919dc374b75c33df5b908c121a47fcfa0c798f07` |
| `mrdb-reference-set_v1.7.0_E2.faa` | 174 | 51996 | `5ddd7c76a44e4f08cca76b6ecdeca225939e8a456ec68daf25a19e9bdeaeed90` |
| `mrdb-reference-set_v1.7.0_E3.faa` | 1306 | 373065 | `b9f00afbddfd520e10868114aa41cade5384a8c4259830bd8190b48cb83b7c93` |
| `mrdb-reference-set_v1.7.0_E4.faa` | 2308 | 694262 | `72fa710bf9bd6eb3f6f9a9c0b39b4e4263336deb74f9f301f21230fd0b3c18d7` |
| `mrdb-reference-set_v1.7.0_E5.faa` | 5191 | 1745761 | `7cd1341944ad8c70951ca7142a1c177f39da1f0e304030f7e20d1c9952261cf8` |
| `mrdb-reference-set_v2.1.0_E1.faa` | 76 | 24444 | `32529e4ac5b8b937877ed570919dc374b75c33df5b908c121a47fcfa0c798f07` |
| `mrdb-reference-set_v2.1.0_E2.faa` | 176 | 52532 | `eb0b667d7f005572bd1a124de6ea6a7407f8b854dbe0462e87deb3cc1dedfa29` |
| `mrdb-reference-set_v2.1.0_E3.faa` | 1323 | 378492 | `62763f77a311800092a318f4a76737e71b31fda5540a3a647bacd9c0b4f97661` |
| `mrdb-reference-set_v2.1.0_E4.faa` | 2308 | 694262 | `60f3073d9ca97726204df7f5a6405dce87822e84abf9f50b97184e0ba7d4a4db` |
| `mrdb-reference-set_v2.1.0_E5.faa` | 5173 | 1741730 | `b2b4f233a7099e91e8319276ecad1de9260fd99baf90395de1dbd43760b188c2` |
| `mrdb-reference-set_v2.2.0_E1.faa` | 117 | 42701 | `1004251316c36fe738d0b1d937dfc760a8510f0e1050bc77aecbb852aa541aad` |
| `mrdb-reference-set_v2.2.0_E2.faa` | 256 | 83113 | `93bd4d1c12deb20d3f6ae764af3ae52fb729d84bcc5ede7d8820ac7056ecd185` |
| `mrdb-reference-set_v2.2.0_E3.faa` | 1574 | 464255 | `376a7422ecad8a7748ed440e4cfe92bdaf933c7fe9527f199504267dd4e3ccd0` |
| `mrdb-reference-set_v2.2.0_E4.faa` | 2285 | 689610 | `4455f54481bf15be35b99133d45a7d90fe08a0d7aaa611da8e9b2e2475f0cab0` |
| `mrdb-reference-set_v2.2.0_E5.faa` | 5172 | 1741482 | `9e72ebac6a8bfd47dd1fb2e0eb4c6cb8d841c9f59077e4cbc1c1a503a86b17d0` |

Attach the five FASTAs and their sidecars to the v1.7.0 GitHub Release and copy them to the download mirror before
deploying a website that links to them:

```bash
(cd work/reference_sets && shasum -a 256 -c mrdb-reference-set_v1.7.0_E*.faa.sha256)
gh release upload v1.7.0 work/reference_sets/mrdb-reference-set_v1.7.0_E*.faa work/reference_sets/mrdb-reference-set_v1.7.0_E*.faa.sha256
rsync -a work/reference_sets/mrdb-reference-set_v1.7.0_E*.faa* vps:mrdb/downloads/v1.7.0/
ssh vps 'cd ~/mrdb/downloads/v1.7.0 && chmod 644 mrdb-reference-set_* && sha256sum -c mrdb-reference-set_v1.7.0_E*.faa.sha256'
```

## Record and structure downloads

Set `MRDB_DB` to the v1.7.0 SQLite file and run `python -m tools.build_discovery_downloads --fetch-rcsb`
from the repository root. The command writes the four files and their SHA-256 sidecars to `work/downloads/`.
Keep the source mmCIF files and `fetched-date.txt` in `work/downloads/rcsb/` for byte-identical offline rebuilds.
Run the same command without `--fetch-rcsb` to rebuild from the cache. The cache for the pins below was
completed on 2026-12-10 UTC.

| Asset | Bytes | SHA-256 |
|---|---:|---|
| `mrdb-record-metadata_v1.7.0.tsv` | 3074545 | `1f8ac427d8bce9224a6f52ca64121d3b5a161d4eff9736cda8cedbfab85073df` |
| `mrdb-structure-index_v1.7.0.tsv` | 627488 | `de07c8d7032fe5838bf3a17b91e0f7e6193fa73f3f217c365b3447c9fc9c2fee` |
| `mrdb-experimental-structures_v1.7.0.tar.gz` | 58180508 | `e25c69c67405d334e576532386f4c1e1c1247cb89769b8d8e5722a04f442ad10` |
| `mrdb-fetch-alphafold_v1.7.0.sh` | 1568 | `154246fd61c6565a774c515a83fd5179fe181dbc62874c1a793a415ea7d3eb61` |

The metadata covers 5,466 records. The structure index contains 4,871 record-to-structure rows, and the
archive contains 438 distinct experimental structures. Download the AlphaFold DB models listed in the index
with `sh mrdb-fetch-alphafold_v1.7.0.sh mrdb-structure-index_v1.7.0.tsv models/`.

Attach the files and their sidecars to the v1.7.0 GitHub Release and copy them to the mirror before deploying
the Downloads page.

```bash
assets=(mrdb-record-metadata_v1.7.0.tsv mrdb-structure-index_v1.7.0.tsv
        mrdb-experimental-structures_v1.7.0.tar.gz mrdb-fetch-alphafold_v1.7.0.sh)
(
  cd work/downloads
  for asset in "${assets[@]}"; do shasum -a 256 -c "$asset.sha256" || exit; done
  gh release upload v1.7.0 -R CongjianL/MicroRhodoDB "${assets[@]}" "${assets[@]/%/.sha256}"
  rsync -a "${assets[@]}" "${assets[@]/%/.sha256}" vps:mrdb/downloads/v1.7.0/
)
ssh vps 'cd ~/mrdb/downloads/v1.7.0 && chmod 644 mrdb-record-metadata_* mrdb-structure-index_* \
  mrdb-experimental-structures_* mrdb-fetch-alphafold_* && sha256sum -c mrdb-record-metadata_v1.7.0.tsv.sha256 \
  mrdb-structure-index_v1.7.0.tsv.sha256 mrdb-experimental-structures_v1.7.0.tar.gz.sha256 \
  mrdb-fetch-alphafold_v1.7.0.sh.sha256'
```
