#!/usr/bin/env python3
"""Assemble refpkg/MR_RT_005 from the tree, clade and placement run directories.

Copies the inputs and results that the database build, identification and a re-run need, writes tree_tables/ (nodes and
edges of the reference tree, with the edge numbers of the placements) and SHA256SUMS. Run logs stay out: they carry
host names and local paths, and the .iqtree files hold what is needed from them. README.md is written by hand and is
only checksummed here.

Usage: make_refpkg_v210.py RUN_DIR OUTDIR      (RUN_DIR holds run1-3, clades/ and placement/)
"""
import csv
import hashlib
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v150"))
from placement_assign import parse_jplace  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
TREE_ID = "MR_RT_005"
MODELS = ("Q_pfam_F_I_R8", "LG_G4", "LG_R4")   # the first is the tree's own model
LOCAL = re.compile(rb"licj|/Volumes/|/Users/|^Host:", re.M)


def files():
    """{path in the package: path in the run directory}"""
    out = {f"alignment/{TREE_ID}.{x}": f"{TREE_ID}.{x}" for x in ("msa.faa", "trim.faa", "trim.faa.log")}
    out |= {"alignment/tips.dom.faa": "tips.dom.faa", "alignment/tips.dom_coords.tsv": "tips.dom_coords.tsv",
            "tips.tsv": "tips.tsv", "tips_annot.tsv": "tips_annot.tsv", "tree/ml3.rfdist": "ml3.rfdist"}
    out |= {f"tree/run{i}.{x}": f"run{i}.{x}" for i in (1, 2, 3) for x in ("treefile", "contree", "iqtree")}
    out |= {f"clades/{x}.tsv": f"clades/{x}.tsv" for x in (
        "MR_CLD5_clades", "MR_CLD5_subclades", "MR_CLD5_tips", "clade_stability_primary", "clade_robustness_grid")}
    out[f"tree/{TREE_ID}.rooted.treefile"] = f"clades/{TREE_ID}.rooted.treefile"
    for m in MODELS:
        out[f"placement/placements_{m}.jplace"] = f"placement/placements_{m}.jplace"
        out |= {f"placement/model/{m}.{x}": f"placement/model/{m}.{x}" for x in ("epa.txt", "check.txt", "treefile",
                                                                                "iqtree")}
    out |= {f"placement/{x}": f"placement/{x}" for x in (
        "q.dom_coords.tsv", "q.trim.faa", "ref.trim.faa", "mr_rt_005_placements_all_models.tsv",
        "mr_rt_005_model_sensitivity.tsv")}
    return out


def tree_tables(jplaces):
    """Nodes and edges of the unrooted reference tree as EPA-ng wrote it; edge_id = 'E%04d' % jplace edge number.
    Every placement run must number the edges alike, because placement rows of all models name them."""
    numbering = []
    for path in jplaces:
        tree, _ = parse_jplace(str(path))
        numbering.append([n.name for n in tree.traverse("preorder")])
    if any(n != numbering[0] for n in numbering[1:]):
        raise ValueError("the placement runs number the edges differently")
    tree, _ = parse_jplace(str(jplaces[0]))
    ids, nodes, edges, count = {}, [], [], {"tip": 0, "internal": 0}
    for n in tree.traverse("preorder"):
        label, _, edge = (n.name or "").partition("@E")
        kind = "tip" if n.is_leaf() else "internal"
        count[kind] += 1
        ids[n] = f"{'T' if n.is_leaf() else 'N'}{count[kind]:04d}"
        alrt, ufb = label.split("/") if "/" in label else ("", "")
        nodes.append((ids[n], TREE_ID, kind, "" if n.is_leaf() else label, label if n.is_leaf() else "", alrt, ufb,
                      n.dist if edge else ""))
        if edge:
            edges.append((f"E{int(edge):04d}", TREE_ID, ids[n.up], ids[n], n.dist))
    return nodes, edges


def write(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(header.split())
        w.writerows(rows)


def main():
    run, out = Path(sys.argv[1]), Path(sys.argv[2])
    for target, source in files().items():
        data = (run / source).read_bytes()
        if LOCAL.search(data):
            # IQ-TREE reports name the input by its path; keep the file name only
            data = re.sub(rb"(/Volumes|/Users)/\S*/", b"", data)
            if LOCAL.search(data):
                raise ValueError(f"{source} names the local machine")
        (out / target).parent.mkdir(parents=True, exist_ok=True)
        (out / target).write_bytes(data)
    (out / "hmm").mkdir(exist_ok=True)
    for hmm in (REPO / "refpkg" / "MR_RT_003" / "hmm").glob("*.hmm"):
        shutil.copyfile(hmm, out / "hmm" / hmm.name)
    nodes, edges = tree_tables([run / "placement" / f"placements_{m}.jplace" for m in MODELS])
    write(out / "tree_tables" / "tree_nodes.tsv",
          "node_id tree_id kind label source_acc sh_alrt ufboot branch_length", nodes)
    write(out / "tree_tables" / "tree_edges.tsv", "edge_id tree_id parent_node child_node length", edges)
    listed = sorted(p for p in out.rglob("*") if p.is_file() and p.name not in ("SHA256SUMS", ".DS_Store"))
    (out / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}\n" for p in listed))
    print(f"{out}: {len(listed)} files, {len(nodes)} nodes, {len(edges)} edges")


if __name__ == "__main__":
    main()
