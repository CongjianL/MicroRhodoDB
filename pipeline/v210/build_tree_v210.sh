#!/usr/bin/env bash
# MR_RT_005, the reference tree of v2.1.0, with the MR_RT_003 recipe (pipeline/v150/build_tree.sh) and the v2.1 trim:
#   domain_trim_v210.py -> MAFFT L-INS-i -> ClipKIT kpic-smart-gap -> IQ-TREE 2 ModelFinder (run1, seed 1501)
#   -> two replicate searches under the chosen model (run2, run3; seeds 1502, 1503) -> pairwise RF distances
# Every stage is skipped when its output exists, and IQ-TREE resumes from its checkpoint, so rerun it after a stop.
# usage: build_tree_v210.sh TREE_DIR [threads] [msa]      TREE_DIR holds tips.faa (assemble_tips_v210.py);
#                                                         "msa" stops after the trimmed alignment
set -euo pipefail
W=$(cd "$1" && pwd); TH=${2:-8}; STOP=${3:-}
ROOT=$(cd "$(dirname "$0")/../.." && pwd); HMM=$ROOT/refpkg/MR_RT_003/hmm; P=MR_RT_005
cd "$W"
if [ ! -s $P.trim.faa ]; then
  python "$ROOT/pipeline/v210/domain_trim_v210.py" tips.faa "$HMM/PF01036.25.hmm" "$HMM/PF18761.8.hmm" tips.dom.faa tips.dom_coords.tsv 15
  mafft --localpair --maxiterate 1000 --thread "$TH" --amino tips.dom.faa > $P.msa.tmp 2> mafft.log
  mv $P.msa.tmp $P.msa.faa
  clipkit $P.msa.faa -m kpic-smart-gap -o $P.trim.tmp -l > clipkit.log 2>&1
  mv $P.trim.tmp.log $P.trim.faa.log; mv $P.trim.tmp $P.trim.faa
  echo "[$(date +%T)] alignment done"
fi
[ "$STOP" = msa ] && exit 0
if [ ! -s run1.treefile ]; then
  iqtree2 -s $P.trim.faa -m MFP -mset LG,WAG,JTT,Q.pfam -B 1000 -alrt 1000 -T "$TH" -seed 1501 --prefix run1 -quiet
fi
BEST=$(grep -m1 "Best-fit model:" run1.log | sed 's/.*Best-fit model: //; s/ chosen.*//')
[ -n "$BEST" ] || { echo "could not parse the best model" >&2; exit 1; }
echo "[$(date +%T)] run1 done, model $BEST"
rep() { [ -s run$1.treefile ] || iqtree2 -s $P.trim.faa -m "$BEST" -B 1000 -alrt 1000 -T $((TH / 2)) -seed $((1500 + $1)) --prefix run$1 -quiet
        echo "[$(date +%T)] run$1 done"; }
rep 2 & p2=$!
rep 3 & p3=$!
wait $p2; wait $p3
cat run1.treefile run2.treefile run3.treefile > ml3.trees
iqtree2 -rf_all ml3.trees --prefix ml3 -quiet -redo
grep -h "Log-likelihood of the tree" run1.iqtree run2.iqtree run3.iqtree
echo "[$(date +%T)] TREES DONE"
