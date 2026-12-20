#!/usr/bin/env python3
"""Adversarial self-test of pr6_scientific_audit.py: each mutation corrupts one scientific fact in a
copy of the export; the audit must exit non-zero for every mutation (and zero for the unmodified copy).

Usage: python web/scripts/pr6_audit_mutations.py --out docs/website/pr6 [--tmp-root DIR]

PR-6a: scratch copies live in a fresh directory under the system temporary directory (tempfile.gettempdir():
$TMPDIR, then /tmp; $RUNNER_TEMP is honoured on GitHub Actions) or under --tmp-root, and are always removed,
also on failure. No path outside the repository checkout, --out and that directory is touched.
A mutation counts as detected only if the audit exits with 1 AND its JSON report lists at least one failing
check (a crash of the audit is not a detection); the unmodified control must exit 0 with every check passing.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EXP = REPO / "web" / "public" / "data" / "v2.1.0"
AUDIT = REPO / "web" / "scripts" / "pr6_scientific_audit.py"


def edit(path: Path, fn) -> None:
    d = json.loads(path.read_text())
    fn(d)
    path.write_text(json.dumps(d))


def ri_set(col, acc, value):
    def f(d):
        ci, si = d["columns"].index(col), d["columns"].index("source_acc")
        for r in d["rows"]:
            if r[si] == acc:
                r[ci] = value
    return f


def swap_support(d):  # swap displayed support of two internal nodes
    a, b = d["nodes"][5], d["nodes"][9]
    a["sh_alrt"], b["sh_alrt"] = b["sh_alrt"], a["sh_alrt"]


def drop_row(d):
    d["rows"].pop(17)


def place_edge(d):
    for s in d["sources"]:
        if s["phylogeny"].get("placement"):
            s["phylogeny"]["placement"]["best_edge"] = "E0001"


def tip_group(d):
    k = next(k for k, t in d["tips"].items() if t["level1"] == "MR_CLD5_018")
    d["tips"][k]["level1"] = "MR_CLD5_004"


def audit_018(d):
    c = next(c for c in d["level1"] if c["clade_id"] == "MR_CLD5_018")   # 91 in run1
    c["support_audit"]["iqtree_run1_meets_support_thresholds"] = True


def pdb_link(d):
    d["pdb"]["1AP9"]["source_accs"] = ["B0R5N9"]


def acc_map(d):
    d["by_source"]["B0R5N9"] = "MRDB000002"


def edge_map(d):
    k = sorted(d["edge_map"])[100]
    d["edge_map"][k] = [d["edge_map"][k][0] + 1]


def first_placed(exp: Path) -> Path:
    for f in sorted((exp / "records").glob("MRDB*.json"))[100:]:
        if any(s["phylogeny"].get("placement") for s in json.loads(f.read_text())["sources"]):
            return f
    raise RuntimeError("no placed record")


MUTATIONS = [
    ("evidence level of P02945 E1 -> E2 (records-index)", "records-index.json", ri_set("evidence_level", "P02945", "E2")),
    ("membership status swapped to candidate (records-index)", "records-index.json", ri_set("membership_status", "P02945", "typeI_candidate")),
    ("clade_id of a placed record changed (records-index)", "records-index.json", ri_set("clade_id", "B0R5N9", "MR_CLD5_017")),
    ("engineered flag cleared for A0ABF7PQA2", "records-index.json", ri_set("is_engineered", "A0ABF7PQA2", False)),
    ("one source record dropped", "records-index.json", drop_row),
    ("SH-aLRT values of two tree nodes swapped", "phylogeny/explorer.json", swap_support),
    ("tip moved to another level-1 clade", "phylogeny/explorer.json", tip_group),
    ("edge map points to the wrong rooted node", "phylogeny/explorer.json", edge_map),
    ("MR_CLD5_018 marked as meeting the thresholds in run1", "clades.json", audit_018),
    ("PDB 1AP9 linked to the wrong source record", "structures-index.json", pdb_link),
    ("accession map points to the wrong MRDB record", "accessions.json", acc_map),
    ("placement best edge changed in a record file", None, place_edge),
]


def run(exp: Path, out: Path) -> dict:
    """Run the audit on `exp`; return its exit code and the failing check IDs from its JSON report."""
    report = out / "scientific_audit.json"
    if report.exists():
        report.unlink()
    p = subprocess.run([sys.executable, str(AUDIT), "--export", str(exp), "--out", str(out)],
                       capture_output=True, text=True)
    failed = None
    if report.exists():
        failed = [c["id"] for c in json.loads(report.read_text())["checks"] if not c["pass"]]
    return {"exit": p.returncode, "failed_checks": failed, "stderr_tail": p.stderr[-400:] if p.returncode not in (0, 1) else ""}


def scratch_root(explicit: str | None) -> Path:
    """Portable scratch parent: --tmp-root, else $RUNNER_TEMP (GitHub Actions), else the system temp dir."""
    import os
    root = explicit or os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()
    p = Path(root)
    p.mkdir(parents=True, exist_ok=True)
    return p


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--tmp-root", default=None, help="parent of the scratch directory (default: system temp dir)")
    a = ap.parse_args()
    res = []
    with tempfile.TemporaryDirectory(prefix="mrdb_pr6_mut_", dir=scratch_root(a.tmp_root)) as td:
        base = Path(td) / "v2.1.0"
        shutil.copytree(EXP, base)
        scratch = Path(td) / "o"
        res.append({"mutation": "none (unmodified copy)", **run(base, scratch), "expected": 0})
        for name, rel, fn in MUTATIONS:
            work = Path(td) / "m"
            if work.exists():
                shutil.rmtree(work)
            shutil.copytree(base, work)
            edit(work / rel if rel else first_placed(work), fn)
            res.append({"mutation": name, **run(work, scratch), "expected": 1})
    for r in res:
        if r["expected"] == 0:
            r["detected"] = r["exit"] == 0 and r["failed_checks"] == []
        else:
            r["detected"] = r["exit"] == 1 and bool(r["failed_checks"])
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "scientific_audit_mutations.json").write_text(json.dumps(res, indent=1))
    ok = sum(r["detected"] for r in res)
    print(f"{ok}/{len(res)} as expected")
    for r in res:
        print(("OK  " if r["detected"] else "MISS"), r["mutation"], r["exit"], r["failed_checks"])
    sys.exit(0 if ok == len(res) else 1)


if __name__ == "__main__":
    main()
