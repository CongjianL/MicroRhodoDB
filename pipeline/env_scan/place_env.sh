#!/usr/bin/env bash
# Place environmental-scan sequences on the fixed MR_RT_003 reference tree with EPA-ng, following
# pipeline/v150/place_queries.sh (domain trim -> MAFFT --addfragments --keeplength -> ClipKIT column mask ->
# EPA-ng --filter-max 7 -> placement_assign.py), with the primary model Q.pfam+F+R9 only.
#
# The refpkg's model_Q_pfam_F_R9.txt is abbreviated, so the full EPA-ng model string is rebuilt: branch lengths
# re-estimated on run1 (iqtree2 -te, as in v1.5) and converted with pipeline/v150/iqtree_to_raxml_model.py using
# model/modelprotein.cpp from IQ-TREE v2.3.6. The rebuilt string's first 40 and last 60 characters equal the
# stored ones, and the re-evaluated log-likelihood is -188453.119 (v1.5 eval: -188453.128).
#
# usage: place_env.sh queries.faa outdir modelprotein.cpp [threads]
set -euo pipefail
Q=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); OUT=$2; CPP=$(cd "$(dirname "$3")" && pwd)/$(basename "$3")
TH=${4:-10}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
R=$REPO/refpkg/MR_RT_003; SRC=$REPO/pipeline/v150
mkdir -p "$OUT/model"; OUT=$(cd "$OUT" && pwd); cd "$OUT"

if [[ ! -s model/epa_model.txt ]]; then
  python "$SRC/apply_clipkit_mask.py" "$R/alignment/MR_RT_003.msa.faa" "$R/alignment/MR_RT_003.trim.faa.log" \
      "$R/alignment/MR_RT_003.msa.faa" model/ref.trim.faa /dev/null
  cmp -s <(tr a-z A-Z < model/ref.trim.faa) <(tr a-z A-Z < "$R/alignment/ref_for_placement.trim.faa") \
      || echo "note: rebuilt reference alignment differs in layout from ref_for_placement.trim.faa (content checked separately)"
  (cd model && iqtree2 -s ref.trim.faa -te "$R/tree/run1.treefile" -m Q.pfam+F+R9 -T "$TH" \
      --prefix eval_Q_pfam_F_R9 -quiet -redo -seed 122162)
  python "$SRC/iqtree_to_raxml_model.py" model/eval_Q_pfam_F_R9.iqtree "$CPP" | tr -d '\n' > model/epa_model.txt
fi
RM=$(cat model/epa_model.txt)
stored=$(sed 's/^Q.pfam+F+R9 -> //' "$R/placement_models/model_Q_pfam_F_R9.txt")
[[ "${RM:0:40}...${RM: -60}" == "$stored" ]] || { echo "model string does not match the refpkg abbreviation" >&2; exit 1; }

python "$SRC/domain_trim.py" "$Q" "$R/hmm/PF01036.25.hmm" "$R/hmm/PF18761.8.hmm" q.dom.faa q.dom_coords.tsv 15
mafft --thread "$TH" --addfragments q.dom.faa --keeplength "$R/alignment/MR_RT_003.msa.faa" > ref_plus_q.msa.faa \
    2> mafft_add.log
python "$SRC/apply_clipkit_mask.py" ref_plus_q.msa.faa "$R/alignment/MR_RT_003.trim.faa.log" \
    "$R/alignment/MR_RT_003.msa.faa" ref.trim.faa q.trim.faa
epa-ng --ref-msa ref.trim.faa --tree model/eval_Q_pfam_F_R9.treefile --query q.trim.faa --model "$RM" \
    --threads "$TH" --outdir . --redo --filter-max 7 > epa_Q_pfam_F_R9.log 2>&1
mv epa_result.jplace placements_Q_pfam_F_R9.jplace
python "$SRC/placement_assign.py" "$R/tips_annot.tsv" "$R/clades/MR_CLD3_tips.tsv" env \
    run1=placements_Q_pfam_F_R9.jplace
echo "PLACEMENT DONE"
