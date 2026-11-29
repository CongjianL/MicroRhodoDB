#!/bin/bash
# Profile scan of one MGnify genome catalogue (species representatives that passed the staging QC bar:
# completeness >= 90, contamination <= 5). Usage: sbatch --array=1-N scan_mgnify.slurm   (N = lines in mgnify_catalogues.txt)
# Only catalogues listed in STAGED-MGNIFY.json are scanned; a catalogue still being downloaded is refused.
#SBATCH --job-name=mrdb-mgnify-scan
#SBATCH --partition=cu
#SBATCH --qos=normal       # the account default QOS (inspur_limit_submit) allows no submissions
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=4G
#SBATCH --time=02:00:00   # finite and short, so backfill can place it
#SBATCH --output=/home/mselab/licj/project/microrhododb-envscan/logs/mgnify-%A_%a.out
set -euo pipefail

W=/home/mselab/licj/project/microrhododb-envscan
M=/home/mselab/licj/project/c-deglycosylation-clusters/genome-sets/mgnify
HMMSEARCH=/home/mselab/licj/micromamba/envs/hmmer-3.4/bin/hmmsearch
Z=618638921   # same fixed search-space size as the GTDB scan, so E-values are comparable
EVALUE=1e-3

i=${1:-$SLURM_ARRAY_TASK_ID}
cat_ver=$(sed -n "${i}p" "$W/mgnify_catalogues.txt")          # e.g. human-gut/v3.0
key="${cat_ver%/*}@${cat_ver#*/}"                              # e.g. human-gut@v3.0
grep -q "\"$key\"" "$M/STAGED-MGNIFY.json" || { echo "$key is not marked staged in STAGED-MGNIFY.json" >&2; exit 1; }
out=$W/mgnify/${cat_ver//\//_}
mkdir -p "$W/mgnify"
if [[ -s $out.done ]]; then echo "$key already done"; exit 0; fi

# Protein files of this catalogue, gzipped or not, excluding partial downloads.
find "$M/$cat_ver/reps" -maxdepth 1 \( -name '*.faa.gz' -o -name '*.faa' \) | sort > "$out.files"
n_files=$(wc -l < "$out.files")
# hmmsearch needs a rewindable target for several query profiles: concatenate the catalogue into a temporary file.
tmp=$W/tmp/mgnify_${cat_ver//\//_}.faa
mkdir -p "$W/tmp"; trap 'rm -f "$tmp"' EXIT
t0=$(date +%s)
xargs -a "$out.files" zcat -f > "$tmp"

"$HMMSEARCH" --cpu "${SLURM_CPUS_PER_TASK:-4}" -E $EVALUE --domE $EVALUE -Z $Z --noali \
    --tblout "$out.tbl.tmp" --domtblout "$out.domtbl.tmp" -o /dev/null "$W/hmm/rhodo7.hmm" "$tmp"

{ grep -v '^#' "$out.tbl.tmp" || true; } | awk '{print $1}' | sort -u > "$out.ids"
awk -v ids="$out.ids" 'BEGIN { while ((getline l < ids) > 0) want[l] = 1 }
    /^>/ { id = substr($1, 2); keep = (id in want) } keep' "$tmp" > "$out.hits.faa.tmp"
n_proteins=$(grep -c '^>' "$tmp" || true)

n_ids=$(wc -l < "$out.ids")
n_seq=$(grep -c '^>' "$out.hits.faa.tmp" || true)
[[ "$n_ids" -eq "$n_seq" ]] || { echo "$key: $n_ids hit IDs but $n_seq sequences extracted" >&2; exit 1; }
mv "$out.tbl.tmp" "$out.tbl"; mv "$out.domtbl.tmp" "$out.domtbl"; mv "$out.hits.faa.tmp" "$out.hits.faa"
printf 'catalogue\t%s\tgenome_files\t%s\tproteins\t%s\thit_proteins\t%s\tseconds\t%s\thost\t%s\n' \
    "$key" "$n_files" "$n_proteins" "$n_ids" "$(( $(date +%s) - t0 ))" "$(hostname)" > "$out.done"
cat "$out.done"
