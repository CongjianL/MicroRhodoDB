#!/usr/bin/env bash
# Place every record of a v2 core file on MR_RT_005 with EPA-ng, under the tree's own model and two LG sensitivity models.
# The steps of pipeline/env_scan/place_records_mr004.sh, with three changes:
#   - queries are trimmed as the tips were (domain_trim_v210.py), so a domain HMMER reports in pieces stays whole;
#   - model strings come from epa_model_v210.py, and nothing is placed unless EPA-ng reproduces IQ-TREE's likelihood
#     with them (`check`);
#   - the primary model is run1's own fit, on run1's own branch lengths: no second fit that could end elsewhere.
# A record is a tip if any of its source entries is one; tips are not placed.
# usage: place_records_v210.sh <v2 core db> <tree run dir> <MR_CLD5_tips.tsv> modelprotein.cpp <outdir> [threads]
set -euo pipefail
abs() { echo "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; }
DB=$(abs "$1"); T=$(cd "$2" && pwd); TIPS=$(abs "$3"); CPP=$(abs "$4"); mkdir -p "$5/model"; OUT=$(cd "$5" && pwd); TH=${6:-8}
REPO=$(cd "$(dirname "$0")/../.." && pwd); OLD=$REPO/pipeline/v150; NEW=$REPO/pipeline/v210; H=$REPO/refpkg/MR_RT_003/hmm
cd "$OUT"
python - "$DB" "$T/tips_annot.tsv" queries.faa <<'PY'
import csv, sqlite3, sys
db, annot, out = sys.argv[1:4]
role = {r["source_acc"]: r["tip_role"] for r in csv.DictReader(open(annot), delimiter="\t")}
tips = set(role)
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
entries = {}
for rec, acc in con.execute("SELECT mrdb_acc, source_acc FROM source_entry"):
    entries.setdefault(rec, set()).add(acc)
placed = set()
with open(out, "w") as f:
    for rec, acc, seq in con.execute("SELECT mrdb_acc, representative_source_acc, sequence FROM record ORDER BY 2"):
        if not entries[rec] & tips:
            f.write(f">{acc}\n{seq}\n"); placed.add(rec)
missing = tips - {a for s in entries.values() for a in s}
missing -= {t for t in missing if role[t] == "boundary_schizorhodopsin"}  # exemplars that were never records
if missing: sys.exit(f"tips that are no source entry: {sorted(missing)}")
print(f"{len(entries)} records: {len(placed)} to place, {len(entries) - len(placed)} tips")
PY
python "$NEW/domain_trim_v210.py" queries.faa "$H/PF01036.25.hmm" "$H/PF18761.8.hmm" q.dom.faa q.dom_coords.tsv 15
mafft --thread "$TH" --addfragments q.dom.faa --keeplength "$T/MR_RT_005.msa.faa" > ref_plus_q.msa.faa 2> mafft_add.log
python "$OLD/apply_clipkit_mask.py" ref_plus_q.msa.faa "$T/MR_RT_005.trim.faa.log" "$T/MR_RT_005.msa.faa" ref.trim.faa q.trim.faa
python - ref.trim.faa "$T/MR_RT_005.trim.faa" "$NEW" <<'PY'
import sys
sys.path.insert(0, sys.argv[3])
from epa_model_v210 import read_fasta
if read_fasta(sys.argv[1]) != read_fasta(sys.argv[2]): sys.exit("the reference alignment changed when queries were added")
PY
TAGS="Q_pfam_F_I_R8 LG_G4 LG_R4"
cp "$T/run1.iqtree" model/Q_pfam_F_I_R8.iqtree; cp "$T/run1.treefile" model/Q_pfam_F_I_R8.treefile
grep -q "Best-fit model according to BIC: Q.pfam+F+I+R8" model/Q_pfam_F_I_R8.iqtree
for M in LG+G4 LG+R4; do
  tag=${M/+/_}
  iqtree2 -s ref.trim.faa -te "$T/run1.treefile" -m "$M" -T 4 --prefix model/$tag -quiet -redo -seed 2103 &
  pids="${pids:-} $!"
done
for p in $pids; do wait "$p"; done
for tag in $TAGS; do
  python "$NEW/epa_model_v210.py" model model/$tag.iqtree "$CPP" > model/$tag.epa.txt
  echo "$tag $(python "$NEW/epa_model_v210.py" check model/$tag.iqtree model/$tag.treefile ref.trim.faa model/$tag.epa.txt)" | tee model/$tag.check.txt
done
for tag in $TAGS; do
  epa-ng --ref-msa ref.trim.faa --tree model/$tag.treefile --query q.trim.faa --model "$(cat model/$tag.epa.txt)" \
      --threads "$TH" --outdir . --redo --filter-max 7 > epa_$tag.log 2>&1
  mv epa_result.jplace placements_$tag.jplace
done
python "$OLD/placement_assign.py" "$T/tips_annot.tsv" "$TIPS" mr_rt_005 $(for t in $TAGS; do echo "$t=placements_$t.jplace"; done)
rm -f ref_plus_q.msa.faa
echo "PLACEMENT DONE"
