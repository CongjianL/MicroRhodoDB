#!/bin/bash
# Profile scan of one byte range of the GTDB R232 species-representative proteins (618,638,921 proteins).
# Prefilter only: hits are rescored downstream with the frozen MicroRhodoDB scorer (tools/mrdb_search.py).
#SBATCH --job-name=mrdb-gtdb-scan
#SBATCH --partition=cu
#SBATCH --qos=normal       # the account default QOS (inspur_limit_submit) allows no submissions
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=4G
#SBATCH --time=02:00:00   # finite and short, so backfill can place it
#SBATCH --array=1-64%16
#SBATCH --output=/home/mselab/licj/project/microrhododb-envscan/logs/gtdb-%A_%a.out
set -euo pipefail

W=/home/mselab/licj/project/microrhododb-envscan
FA=/home/mselab/licj/project/c-deglycosylation-clusters/genome-sets/gtdb-r232/staged/proteins.faa
HMMSEARCH=/home/mselab/licj/micromamba/envs/hmmer-3.4/bin/hmmsearch
# Fixed search-space size = proteins in the staged GTDB file (STAGED.json), used for every GTDB and MGnify search
# so that E-values are comparable across chunks and catalogues.
Z=618638921
EVALUE=1e-3   # permissive; Pfam GA cutoffs (PF01036 24.6, PF18761 26.7 bits) are applied downstream

i=${1:-$SLURM_ARRAY_TASK_ID}
read -r start len < <(awk -F'\t' -v i="$i" '$1 == i {print $2, $3}' "$W/gtdb_chunks.tsv")
[[ -n "${len:-}" ]] || { echo "chunk $i not in gtdb_chunks.tsv" >&2; exit 1; }
out=$W/gtdb/chunk_$(printf %03d "$i")
mkdir -p "$W/gtdb"
if [[ -s $out.done ]]; then echo "chunk $i already done"; exit 0; fi

# hmmsearch cannot read a pipe with more than one query profile (the target must be rewindable), so the byte range
# is copied to a temporary file for the duration of the job and removed on exit.
tmp=$W/tmp/gtdb_chunk_$(printf %03d "$i").faa
mkdir -p "$W/tmp"; trap 'rm -f "$tmp"' EXIT
t0=$(date +%s)
dd if="$FA" of="$tmp" iflag=skip_bytes,count_bytes skip="$start" count="$len" bs=8M status=none
[[ $(stat -c %s "$tmp") -eq $len ]] || { echo "chunk $i: short copy" >&2; exit 1; }

"$HMMSEARCH" --cpu "${SLURM_CPUS_PER_TASK:-4}" -E $EVALUE --domE $EVALUE -Z $Z --noali \
    --tblout "$out.tbl.tmp" --domtblout "$out.domtbl.tmp" -o /dev/null "$W/hmm/rhodo7.hmm" "$tmp"

# Keep the full sequences of every hit.
{ grep -v '^#' "$out.tbl.tmp" || true; } | awk '{print $1}' | sort -u > "$out.ids"
awk -v ids="$out.ids" 'BEGIN { while ((getline l < ids) > 0) want[l] = 1 }
    /^>/ { id = substr($1, 2); keep = (id in want) } keep' "$tmp" > "$out.hits.faa.tmp"

n_ids=$(wc -l < "$out.ids")
n_seq=$(grep -c '^>' "$out.hits.faa.tmp" || true)
[[ "$n_ids" -eq "$n_seq" ]] || { echo "chunk $i: $n_ids hit IDs but $n_seq sequences extracted" >&2; exit 1; }
mv "$out.tbl.tmp" "$out.tbl"; mv "$out.domtbl.tmp" "$out.domtbl"; mv "$out.hits.faa.tmp" "$out.hits.faa"
printf 'chunk\t%s\tstart\t%s\tlength\t%s\thit_proteins\t%s\tseconds\t%s\thost\t%s\n' \
    "$i" "$start" "$len" "$n_ids" "$(( $(date +%s) - t0 ))" "$(hostname)" > "$out.done"
cat "$out.done"
