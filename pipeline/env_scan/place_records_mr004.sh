#!/usr/bin/env bash
# Place MicroRhodoDB release records on MR_RT_004 (release tree run1) with EPA-ng under the tree model and the two
# LG sensitivity models, as pipeline/v150/place_queries.sh did for MR_RT_003: domain trim -> MAFFT --addfragments
# --keeplength onto MR_RT_004.msa.faa -> the tree's ClipKIT mask -> EPA-ng --filter-max 7 -> placement_assign.py
# with the MR_CLD4 tip table. The primary model uses run1's own branch lengths; LG+G4 / LG+R4 re-estimate branch
# lengths and rates on the fixed run1 topology.
# usage: place_records_mr004.sh <release db> <refpkg/MR_RT_004> modelprotein.cpp [threads]
set -euo pipefail
DB=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); R=$(cd "$2" && pwd); CPP=$(cd "$(dirname "$3")" && pwd)/$(basename "$3")
TH=${4:-10}
REPO=$(cd "$(dirname "$0")/../.." && pwd); SRC=$REPO/pipeline/v150; H=$REPO/refpkg/MR_RT_003/hmm
OUT=$R/placement; mkdir -p "$OUT/model"; cd "$OUT"
python - "$DB" "$R/tips_annot.tsv" queries.faa <<'EOF'
import sqlite3, sys, pandas as pd
db, annot, out = sys.argv[1:4]
tips = set(pd.read_csv(annot, sep="\t").source_acc)
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
n = 0
with open(out, "w") as f:
    for acc, s in con.execute("SELECT source_acc, sequence FROM protein p JOIN membership m USING(source_acc) ORDER BY source_acc"):
        if acc not in tips:
            f.write(f">{acc}\n{s}\n"); n += 1
print("release records to place:", n)
EOF
python "$SRC/apply_clipkit_mask.py" "$R/alignment/MR_RT_004.msa.faa" "$R/alignment/MR_RT_004.trim.faa.log" \
    "$R/alignment/MR_RT_004.msa.faa" model/ref.trim.faa /dev/null
python - model/ref.trim.faa "$R/alignment/MR_RT_004.trim.faa" <<'EOF'
import sys
def rd(p):   # sequence content per id; ClipKIT wraps lines at 60 columns, apply_clipkit_mask.py does not
    d, k = {}, None
    for l in open(p):
        if l.startswith(">"): k = l[1:].split()[0]; d[k] = ""
        else: d[k] += l.strip().upper()
    return d
a, b = rd(sys.argv[1]), rd(sys.argv[2])
if a != b: sys.exit("rebuilt reference alignment differs from MR_RT_004.trim.faa")
print("reference alignment identical to MR_RT_004.trim.faa:", len(a), "tips")
EOF
python "$SRC/domain_trim.py" queries.faa "$H/PF01036.25.hmm" "$H/PF18761.8.hmm" q.dom.faa q.dom_coords.tsv 15
mafft --thread "$TH" --addfragments q.dom.faa --keeplength "$R/alignment/MR_RT_004.msa.faa" > ref_plus_q.msa.faa 2> mafft_add.log
python "$SRC/apply_clipkit_mask.py" ref_plus_q.msa.faa "$R/alignment/MR_RT_004.trim.faa.log" "$R/alignment/MR_RT_004.msa.faa" \
    ref.trim.faa q.trim.faa
RM=$(python "$SRC/iqtree_to_raxml_model.py" "$R/tree/run1.iqtree" "$CPP" | tr -d '\n'); printf '%s' "$RM" > model/epa_model_Q_pfam_F_R9.txt
cp "$R/tree/run1.treefile" model/tree_Q_pfam_F_R9.treefile
for M in "LG+G4" "LG+R4"; do
  tag=$(echo "$M" | tr '+' '_')
  (cd model && iqtree2 -s ../ref.trim.faa -te "$R/tree/run1.treefile" -m "$M" -T "$TH" --prefix eval_$tag -quiet -redo -seed 1603)
  python "$SRC/iqtree_to_raxml_model.py" model/eval_$tag.iqtree "$CPP" | tr -d '\n' > model/epa_model_$tag.txt
  cp model/eval_$tag.treefile model/tree_$tag.treefile
done
for tag in Q_pfam_F_R9 LG_G4 LG_R4; do
  epa-ng --ref-msa ref.trim.faa --tree model/tree_$tag.treefile --query q.trim.faa --model "$(cat model/epa_model_$tag.txt)" \
      --threads "$TH" --outdir . --redo --filter-max 7 > epa_$tag.log 2>&1
  mv epa_result.jplace placements_$tag.jplace
done
python "$SRC/placement_assign.py" "$R/tips_annot.tsv" "$R/clades/MR_CLD4_tips.tsv" mr_rt_004 \
    Q_pfam_F_R9=placements_Q_pfam_F_R9.jplace LG_G4=placements_LG_G4.jplace LG_R4=placements_LG_R4.jplace
rm -f ref_plus_q.msa.faa
echo "PLACEMENT DONE"
