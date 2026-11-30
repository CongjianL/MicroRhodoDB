#!/usr/bin/env bash
# Assemble releases/v1.7.0/ and the MicroRhodoDB-Env releases releases_env/v0.1.0/ and releases_env/v0.2.0/ from the
# immutable v1.6.2 release, envpkg/, refpkg/MR_RT_004 and curation/ (run from the repository root, in the pinned
# environment). Afterwards `snakemake -c 1 all_v170 all_envdb_v010 all_envdb_v020` rebuilds all three
# independently; the rebuilds must be byte-identical to the databases assembled here.
#
#   1  regenerate the v1.7.0 decisions and require them to equal curation/v170/curation_v170_signed.tsv
#      (all columns except the signature columns)
#   2  build the v1.7.0 database, export the tables, copy the v1.6.2 scorer files (unchanged), write SHA256SUMS
#   3  build Env v0.1.0 (GTDB R232) and Env v0.2.0 (+ MGnify, keeping the v0.1.0 accessions), with SHA256SUMS
# RELEASE_NOTES_v1.7.0.md is written by hand and must exist before step 2.
set -euo pipefail

REL=releases/v1.7.0
V162=releases/v1.6.2
WORK=work/v170_assemble
CUR=curation/v170
test -f "$REL/RELEASE_NOTES_v1.7.0.md" || { echo "missing $REL/RELEASE_NOTES_v1.7.0.md"; exit 1; }
rm -rf "$WORK" && mkdir -p "$WORK" "$REL"/{db,meta,tables}

python pipeline/v170/draft_decisions_v170.py $V162/db/microrhododb_v1.6.2.sqlite refpkg/MR_RT_004 \
    $CUR/curation_v170_signed.tsv --check

python pipeline/v170/build_v170.py --base $V162/db/microrhododb_v1.6.2.sqlite --envpkg envpkg/gtdb_r232 \
    --treepkg refpkg/MR_RT_004 --decisions $CUR/curation_v170_signed.tsv \
    --tdefs $CUR/table_definitions_v170.tsv --cdefs $CUR/column_definitions_v170.tsv \
    --out-db "$REL/db/microrhododb_v1.7.0.sqlite" --dict-tsv "$WORK/data_dictionary_v170.tsv" \
    --log "$REL/meta/build_log_v170.txt"

rm -f "$REL"/tables/*
python pipeline/v170/export_v170.py "$REL/db/microrhododb_v1.7.0.sqlite" "$REL/tables"
rm -rf "$REL/scorer" && cp -R $V162/scorer "$REL/scorer"
(cd "$REL" && find . -type f ! -name SHA256SUMS ! -name '.DS_Store' | LC_ALL=C sort | xargs shasum -a 256 > SHA256SUMS)
echo "assembled $REL: $(wc -l < "$REL/SHA256SUMS") files in SHA256SUMS"

E1=releases_env/v0.1.0
E2=releases_env/v0.2.0
mkdir -p "$E1/db" "$E2/db"
python pipeline/envdb/build_envdb.py --envpkg envpkg/gtdb_r232 --mrdb $V162/db/microrhododb_v1.6.2.sqlite \
    --version 0.1.0 --date 2026-11-28 --out "$E1/db/microrhododb_env_v0.1.0.sqlite" \
    --dictionary curation/envdb_v010/table_definitions.tsv,curation/envdb_v010/column_definitions.tsv
python pipeline/envdb/build_envdb.py --envpkg envpkg/gtdb_r232,envpkg/mgnify --previous "$E1/db/microrhododb_env_v0.1.0.sqlite" \
    --mrdb $V162/db/microrhododb_v1.6.2.sqlite --version 0.2.0 --date 2026-11-29 \
    --out "$E2/db/microrhododb_env_v0.2.0.sqlite" \
    --dictionary curation/envdb_v020/table_definitions.tsv,curation/envdb_v020/column_definitions.tsv
for d in "$E1" "$E2"; do
    (cd "$d" && find . -type f ! -name SHA256SUMS ! -name '.DS_Store' | LC_ALL=C sort | xargs shasum -a 256 > SHA256SUMS)
done
echo "assembled $E1, $E2"
