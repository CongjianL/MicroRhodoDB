#!/usr/bin/env bash
# Build one tree from domain-trimmed tips, with the MR_RT_003 recipe (pipeline/v150/build_tree.sh):
#   MAFFT L-INS-i -> ClipKIT kpic-smart-gap -> IQ-TREE 2 ModelFinder (-mset LG,WAG,JTT,Q.pfam) + UFBoot 1000 +
#   SH-aLRT 1000, one ML search (seed given). Replicate searches are not run here.
# usage: build_tree.sh tips.faa outdir prefix threads seed
set -euo pipefail
FA=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); OUT=$2; PFX=$3; TH=${4:-8}; SEED=${5:-1601}
mkdir -p "$OUT"; cd "$OUT"
if [[ ! -s $PFX.trim.faa ]]; then
  mafft --localpair --maxiterate 1000 --thread "$TH" --amino "$FA" > "$PFX.msa.faa" 2> mafft.log
  clipkit "$PFX.msa.faa" -m kpic-smart-gap -o "$PFX.trim.faa" -l > clipkit.log 2>&1
  echo "msa done: $(grep -c '^>' "$PFX.msa.faa") seqs, $(awk '/^>/{if(s)exit} !/^>/{s=s$0} END{print length(s)}' "$PFX.msa.faa") columns -> $(awk '/^>/{if(s)exit} !/^>/{s=s$0} END{print length(s)}' "$PFX.trim.faa") kept"
fi
if [[ ! -s $PFX.treefile ]]; then
  iqtree2 -s "$PFX.trim.faa" -m MFP -mset LG,WAG,JTT,Q.pfam -B 1000 -alrt 1000 -T "$TH" -seed "$SEED" \
          --prefix "$PFX" -quiet
fi
grep -m1 "Best-fit model:" "$PFX.log" || true
grep -h "Log-likelihood of the tree" "$PFX.iqtree" || true
echo "TREE DONE $PFX"
