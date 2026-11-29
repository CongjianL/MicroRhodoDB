#!/usr/bin/env bash
# Place sequences with EPA-ng on a tree built by pipeline/env_scan/build_tree.sh (same steps as place_env.sh:
# domain trim -> MAFFT --addfragments --keeplength onto <prefix>.msa.faa -> the tree's ClipKIT column mask ->
# EPA-ng --filter-max 7 under the tree's own best-fit model -> placement_assign.py).
# The ML tree's branch lengths are already optimised under its model, so no -te re-evaluation is needed.
# placement_assign.py names its outgroup call 'outgroup_heliorhodopsin'; for a tree with another outgroup the
# annotation file passed here marks those tips with that role, so the call means "placed in the outgroup".
# usage: place_on_tree.sh queries.faa outdir treedir prefix modelprotein.cpp annot.tsv clade_tips.tsv [threads]
set -euo pipefail
ab() { echo "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; }
Q=$(ab "$1"); OUT=$2; TD=$(ab "$3"); PFX=$4; CPP=$(ab "$5"); ANNOT=$(ab "$6"); CT=$(ab "$7"); TH=${8:-10}
REPO=$(cd "$(dirname "$0")/../.." && pwd); SRC=$REPO/pipeline/v150; H=$REPO/refpkg/MR_RT_003/hmm
mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd); cd "$OUT"
RM=$(python "$SRC/iqtree_to_raxml_model.py" "$TD/$PFX.iqtree" "$CPP" | tr -d '\n'); printf '%s' "$RM" > epa_model.txt
python "$SRC/domain_trim.py" "$Q" "$H/PF01036.25.hmm" "$H/PF18761.8.hmm" q.dom.faa q.dom_coords.tsv 15
python - "$TD/$PFX.msa.faa" q.dom.faa q.nr.faa <<'EOF'
import sys
ref = {l[1:].split()[0] for l in open(sys.argv[1]) if l.startswith(">")}
keep, n = False, 0
with open(sys.argv[3], "w") as o:
    for l in open(sys.argv[2]):
        if l.startswith(">"):
            keep = l[1:].split()[0] not in ref; n += keep
        if keep: o.write(l)
print("queries not already tips:", n)
EOF
mafft --thread "$TH" --addfragments q.nr.faa --keeplength "$TD/$PFX.msa.faa" > ref_plus_q.msa.faa 2> mafft_add.log
python "$SRC/apply_clipkit_mask.py" ref_plus_q.msa.faa "$TD/$PFX.trim.faa.log" "$TD/$PFX.msa.faa" ref.trim.faa q.trim.faa
epa-ng --ref-msa ref.trim.faa --tree "$TD/$PFX.treefile" --query q.trim.faa --model "$RM" \
    --threads "$TH" --outdir . --redo --filter-max 7 > epa.log 2>&1
mv epa_result.jplace placements.jplace
python "$SRC/placement_assign.py" "$ANNOT" "$CT" "$PFX" primary=placements.jplace
echo "PLACEMENT DONE"
