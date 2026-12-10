"""Build the checksummed v1.7.0 record and structure downloads from MRDB_DB."""
import argparse
import csv
import io
import os
import sqlite3
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

from .build_download_archives import TAG, sha256, write_archive


METADATA = f"mrdb-record-metadata_{TAG}.tsv"
INDEX = f"mrdb-structure-index_{TAG}.tsv"
EXPERIMENTAL = f"mrdb-experimental-structures_{TAG}"
FETCH = f"mrdb-fetch-alphafold_{TAG}.sh"
MAX_ARCHIVE_BYTES = 200_000_000
RCSB = "https://files.rcsb.org/download"
RAW_RELEASE = f"https://github.com/CongjianL/MicroRhodoDB/raw/{TAG}"

METADATA_SQL = """
SELECT v.mrdb_acc, v.source_acc, v.protein_name, v.organism, v.organism_id,
       v.tax_domain, v.gtdb_taxonomy, p.lineage, v.length, v.membership_status,
       v.evidence_level, v.func_class, v.function_basis, v.helixC_motif,
       v.motif_class, v.retinal_site_residue, v.clade_id, v.clade_name,
       v.subclade_id, v.is_engineered, v.wild_type_acc,
       (SELECT group_concat(pdb_id, ';') FROM
            (SELECT pdb_id FROM protein_pdb WHERE source_acc = v.source_acc ORDER BY pdb_id)
       ) AS pdb_ids, s.rep_pdb_id, s.rep_resolution_A, v.afdb_model_id, v.afdb_global_plddt
FROM v_master v JOIN protein p USING (source_acc) LEFT JOIN structure s USING (source_acc)
ORDER BY v.mrdb_acc, v.source_acc
"""

STRUCTURES_SQL = """
SELECT p.mrdb_acc, p.source_acc, 'experimental' AS structure_type, s.pdb_id AS structure_id,
       s.method, s.resolution AS resolution_A, s.has_retinal, s.ligands, s.year,
       NULL AS mean_plddt, 'https://www.rcsb.org/structure/' || s.pdb_id AS url
FROM protein p JOIN protein_pdb pp USING (source_acc) JOIN pdb_structure s USING (pdb_id)
UNION ALL
SELECT p.mrdb_acc, p.source_acc, 'alphafold', a.model_id,
       'AlphaFold', NULL, NULL, NULL, NULL, a.global_plddt, a.model_url
FROM protein p JOIN afdb_model a USING (source_acc) WHERE a.status = 'ok'
UNION ALL
SELECT p.mrdb_acc, p.source_acc, 'predicted', s.pdb_file,
       s.method, NULL, NULL, NULL, NULL, s.mean_plddt, NULL
FROM protein p JOIN predicted_structure s USING (source_acc)
"""

FETCH_SCRIPT = r"""#!/bin/sh
# Usage: sh mrdb-fetch-alphafold_v1.7.0.sh mrdb-structure-index_v1.7.0.tsv output_dir
set -eu

if [ "$#" -ne 2 ]; then
    printf 'Usage: sh %s STRUCTURE_INDEX.tsv OUTPUT_DIR\n' "$0" >&2
    exit 2
fi

printf '%s\n' 'Models from AlphaFold Protein Structure Database (EMBL-EBI and Google DeepMind).' \
    'https://alphafold.ebi.ac.uk/ | CC BY 4.0 https://creativecommons.org/licenses/by/4.0/'
urls=$(awk -F '\t' '
    NR == 1 && ($3 != "structure_type" || $11 != "url") { exit 2 }
    $3 == "alphafold" {
        if ($11 !~ /^https:\/\/alphafold\.ebi\.ac\.uk\/files\/AF-[A-Za-z0-9._-]+\.pdb$/) exit 2
        print $11
    }
    END { if (NR == 0) exit 2 }
' < "$1") || { printf '%s\n' 'Invalid structure index or AlphaFold model URL.' >&2; exit 2; }

[ -n "$urls" ] || exit 0
output=$2
case $output in /*) ;; *) output=./$output ;; esac
mkdir -p "$output"
scratch="$output/.mrdb-alphafold-$$"
mkdir "$scratch"
trap 'rm -f "$scratch/model"; rmdir "$scratch"' 0
trap 'exit 1' HUP INT TERM

failed=0
while IFS= read -r url; do
    model="$output/${url##*/}"
    [ ! -s "$model" ] || continue
    if curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
        --connect-timeout 30 --max-time 300 --retry 2 --output "$scratch/model" "$url"; then
        mv "$scratch/model" "$model"
    else
        failed=$((failed + 1))
        rm -f "$scratch/model"
    fi
done <<EOF
$urls
EOF
if [ "$failed" -gt 0 ]; then
    printf '%s model(s) could not be downloaded; run the script again to retry them.\n' "$failed" >&2
    exit 1
fi
"""

EXPERIMENTAL_README = """# MicroRhodoDB v1.7.0 experimental structures

The mmCIF files in `structures/` were obtained from the RCSB PDB download
service (https://files.rcsb.org/download/). The cache was completed on
{fetched_date} (UTC). PDB archive data are available under CC0 1.0
(https://creativecommons.org/publicdomain/zero/1.0/).

The structure index links each release record to its structures. Cite the
original structure publication listed on the RCSB PDB page for each PDB ID
you use and include the PDB ID in your citation. Cite MicroRhodoDB v1.7.0
for the record-to-structure mapping
(https://github.com/CongjianL/MicroRhodoDB/releases/tag/v1.7.0).
"""


def tsv(columns, rows):
    with io.StringIO(newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)
        return stream.getvalue().encode("utf-8")


def write_asset(out, name, data):
    (out / name).write_bytes(data)
    checksum = f"{sha256(data)}  {name}\n"
    (out / f"{name}.sha256").write_text(checksum, encoding="ascii")
    print(checksum, end="")


def structure_rows(repo, rows):
    for mrdb, source, kind, identifier, method, resolution, retinal, ligands, year, plddt, url in rows:
        if kind == "predicted":
            paths = list((repo / "releases").glob(f"*/{identifier}"))
            if len(paths) != 1:
                raise ValueError(f"Expected one released predicted structure for {identifier}: {paths}")
            path = paths[0].relative_to(repo)
            identifier, url = path.stem, f"{RAW_RELEASE}/{path.as_posix()}"
        yield mrdb, source, kind, identifier, method, resolution, retinal, ligands, year, plddt, url


def build_tables(repo, db, out):
    with closing(sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)) as con:
        metadata = con.execute(METADATA_SQL)
        write_asset(out, METADATA, tsv((col[0] for col in metadata.description), metadata))
        structures = con.execute(STRUCTURES_SQL)
        rows = sorted(structure_rows(repo, structures), key=lambda row: row[:4])
        write_asset(out, INDEX, tsv((col[0] for col in structures.description), rows))
    write_asset(out, FETCH, FETCH_SCRIPT.encode("ascii"))
    return sorted({row[3] for row in rows if row[2] == "experimental"})


def fetch_rcsb(cache, pdb_ids):
    cache.mkdir(parents=True, exist_ok=True)
    missing = [pdb_id for pdb_id in pdb_ids if not (cache / f"{pdb_id}.cif.gz").is_file()]

    def fetch(pdb_id):
        name = f"{pdb_id}.cif.gz"
        with tempfile.TemporaryDirectory(dir=cache) as temporary:
            path = Path(temporary) / name
            subprocess.run(
                ["curl", "--fail", "--silent", "--show-error", "--retry", "2",
                 "--connect-timeout", "10", "--max-time", "60", "--output", str(path), f"{RCSB}/{name}"],
                check=True,
            )
            subprocess.run(["gzip", "-t", str(path)], check=True)
            path.replace(cache / name)

    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(fetch, missing))
    date_file = cache / "fetched-date.txt"
    if missing or not date_file.is_file():
        date_file.write_text(datetime.now(timezone.utc).date().isoformat() + "\n", encoding="ascii")


def build_experimental(out, cache, pdb_ids):
    fetched_date = date.fromisoformat((cache / "fetched-date.txt").read_text().strip())
    files = {f"structures/{pdb_id}.cif.gz": (cache / f"{pdb_id}.cif.gz").read_bytes() for pdb_id in pdb_ids}
    files[INDEX] = (out / INDEX).read_bytes()
    files["README.md"] = EXPERIMENTAL_README.format(fetched_date=fetched_date).encode("utf-8")
    name = f"{EXPERIMENTAL}.tar.gz"
    with tempfile.TemporaryDirectory(dir=out) as temporary:
        staging = Path(temporary)
        checksum = write_archive(staging, EXPERIMENTAL, files)
        size = (staging / name).stat().st_size
        if size > MAX_ARCHIVE_BYTES:
            raise ValueError(f"Experimental archive exceeds 200 MB: {len(pdb_ids)} PDB IDs, {size} bytes")
        for file in (name, f"{name}.sha256"):
            (staging / file).replace(out / file)
    print(checksum, end="")
    print(f"{len(pdb_ids)} PDB IDs, {size} bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--out", type=Path, default=Path("work/downloads"))
    parser.add_argument("--rcsb-cache", type=Path, default=Path("work/downloads/rcsb"))
    parser.add_argument("--fetch-rcsb", action="store_true", help="download any missing mmCIF files from RCSB PDB")
    args = parser.parse_args()
    if not (db := os.environ.get("MRDB_DB")):
        parser.error("set MRDB_DB to the v1.7.0 SQLite database")
    args.out.mkdir(parents=True, exist_ok=True)
    pdb_ids = build_tables(args.repo, Path(db), args.out)
    if args.fetch_rcsb:
        fetch_rcsb(args.rcsb_cache, pdb_ids)
    try:
        build_experimental(args.out, args.rcsb_cache, pdb_ids)
    except FileNotFoundError as error:
        parser.error(f"{error.filename} is missing from the RCSB cache; rerun with --fetch-rcsb")
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
