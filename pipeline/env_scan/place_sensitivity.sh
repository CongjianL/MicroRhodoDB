#!/usr/bin/env bash
# Placement-model sensitivity for the MR_RT_003 placements made by place_env.sh: the same aligned queries are
# placed under LG+G4 and LG+R4 (branch lengths and rates re-estimated on run1, as in pipeline/v150/place_queries.sh)
# and compared with the primary Q.pfam+F+R9 placements by placement_assign.py (model_sensitivity table).
# usage: place_sensitivity.sh <place_env outdir> modelprotein.cpp [threads]
set -euo pipefail
OUT=$(cd "$1" && pwd); CPP=$(cd "$(dirname "$2")" && pwd)/$(basename "$2"); TH=${3:-4}
REPO=$(cd "$(dirname "$0")/../.." && pwd); R=$REPO/refpkg/MR_RT_003; SRC=$REPO/pipeline/v150
cd "$OUT"
[[ -s ref.trim.faa && -s q.trim.faa && -s placements_Q_pfam_F_R9.jplace ]] || { echo "run place_env.sh first" >&2; exit 1; }
for M in "LG+G4" "LG+R4"; do
  tag=$(echo "$M" | tr '+' '_')
  if [[ ! -s placements_$tag.jplace ]]; then
    (cd model && iqtree2 -s ../ref.trim.faa -te "$R/tree/run1.treefile" -m "$M" -T "$TH" --prefix eval_$tag -quiet -redo -seed 122162)
    RM=$(python "$SRC/iqtree_to_raxml_model.py" model/eval_$tag.iqtree "$CPP" | tr -d '\n')
    printf '%s' "$RM" > model/epa_model_$tag.txt
    epa-ng --ref-msa ref.trim.faa --tree model/eval_$tag.treefile --query q.trim.faa --model "$RM" \
        --threads "$TH" --outdir . --redo --filter-max 7 > epa_$tag.log 2>&1
    mv epa_result.jplace placements_$tag.jplace
  fi
done
python "$SRC/placement_assign.py" "$R/tips_annot.tsv" "$R/clades/MR_CLD3_tips.tsv" env_sens \
    run1=placements_Q_pfam_F_R9.jplace LG_G4=placements_LG_G4.jplace LG_R4=placements_LG_R4.jplace
echo "SENSITIVITY DONE"
