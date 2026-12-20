"""Put MR_RT_005, its MR_CLD5 clades and every record's clade into the v2.1.0 core file (used by build_v210.py).

Reads refpkg/MR_RT_005 (make_refpkg_v210.py) and the approved names (curation/v210/clade_names_v210.tsv).

MR_RT_005 becomes the canonical tree: `clade_assignment.is_current` marks its primary model and nothing else. MR_RT_003
and its rows stay, because the v1.7.0 compatibility views read them; those views and the v1.7.0 projections select them by
tree and model. On MR_RT_005 the clade columns hold only a usable clade (weight >= 0.90 and weighted pendant length
<= 1.0) under every model; the placement_* columns keep the raw group. A backbone group is a top-level clade here, with its
own weight and call.
"""
import csv
import hashlib
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REFPKG = ROOT / "refpkg" / "MR_RT_005"
NAMES = ROOT / "curation" / "v210" / "clade_names_v210.tsv"
TREE_ID, SCHEME, PRIMARY = "MR_RT_005", "MR_CLD5", "Q_pfam_F_I_R8"
OLD_TREE, OLD_SCHEME, OLD_PRIMARY = "MR_RT_003", "MR_CLD3", "Q_pfam_F_R9"
BACKBONE, OUTGROUP = "backbone_unassigned", "outgroup_heliorhodopsin"
NEW_CLADE_COLUMNS = (("jaccard_run1", "REAL"), ("searches_passed", "INTEGER"), ("ufboot_searches", "TEXT"),
                     ("sh_alrt_searches", "TEXT"))
QC_FLAG = "typeI_status_in_heliorhodopsin_outgroup"
METHOD = ("IQ-TREE 2.3.6; UFBoot2 1000 + SH-aLRT 1000; 3 independent searches (seeds 1501-1503; run1, seed 1501, with "
          "ModelFinder, is the release tree)")
NOTE = ("471 tips: the MR_RT_003 tips without MRDB005035, a heliorhodopsin without the retinal lysine. v2.1 domain trim, "
        "MAFFT L-INS-i, ClipKIT kpic-smart-gap (460 of 922 columns). Biological root = heliorhodopsin outgroup (14 tips, "
        "monophyletic in all three searches). Clades (MR_CLD5): branches with UFBoot >= 95 and SH-aLRT >= 80 in at least "
        "two of the three searches; sh_alrt and ufboot of the nodes are those of run1. EPA-ng placement uses the tree's "
        "own model; tree_edge.edge_id = jplace edge_num. Reference package refpkg/MR_RT_005/.")


def read(path):
    with Path(path).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def number(text, kind=float):
    return None if text == "" else kind(text)


def verify_package(refpkg=REFPKG):
    """Every file of the package matches SHA256SUMS."""
    for line in (refpkg / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        if hashlib.sha256((refpkg / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"{refpkg.name}/{name} does not match SHA256SUMS")


def insert(con, table, rows):
    for row in rows:
        con.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))


# ------------------------------------------------------------------------------------------------- tree and clades

def add_tree(con, refpkg=REFPKG):
    entries = {a for (a,) in con.execute("SELECT source_acc FROM source_entry")}
    treefile = refpkg / "tree" / "run1.treefile"
    (likelihood,) = [line.split()[4] for line in (refpkg / "tree" / "run1.iqtree").read_text().splitlines()
                     if line.startswith("Log-likelihood of the tree:")]
    con.execute("UPDATE tree SET role = 'superseded' WHERE tree_id = ?", (OLD_TREE,))
    insert(con, "tree", [{
        "tree_id": TREE_ID, "method": METHOD, "model": "Q.pfam+F+I+R8", "log_likelihood": float(likelihood),
        "checksum": hashlib.md5(treefile.read_bytes()).hexdigest(), "role": "canonical_release", "unrooted": 1,
        "note": NOTE}])
    insert(con, "tree_node", ({
        "tree_id": TREE_ID, "node_id": n["node_id"], "kind": n["kind"], "label": n["label"] or None,
        "source_acc": n["source_acc"] if n["source_acc"] in entries else None, "tip_accession": n["source_acc"] or None,
        "sh_alrt": number(n["sh_alrt"]), "ufboot": number(n["ufboot"]), "branch_length": number(n["branch_length"])}
        for n in read(refpkg / "tree_tables" / "tree_nodes.tsv")))
    insert(con, "tree_edge", ({**e, "length": float(e["length"])}
                              for e in read(refpkg / "tree_tables" / "tree_edges.tsv")))


def support(row):
    return {"ufboot": float(row["ufboot"]), "sh_alrt": float(row["sh_alrt"]),
            "searches_passed": int(row["searches_passed"]), "ufboot_searches": row["ufboot_searches"],
            "sh_alrt_searches": row["sh_alrt_searches"]}


def add_clades(con, refpkg=REFPKG, names=NAMES):
    for column, kind in NEW_CLADE_COLUMNS:
        con.execute(f"ALTER TABLE clade ADD COLUMN {column} {kind}")
    name = {r["clade_id"]: r for r in read(names)}
    clades, subclades = (read(refpkg / "clades" / f"{SCHEME}_{x}.tsv") for x in ("clades", "subclades"))
    stability = {r["clade_id"]: r for r in read(refpkg / "clades" / "clade_stability_primary.tsv")}
    backbone = {r["subclade_id"] for r in subclades if r["parent_clade"] == "backbone"}
    if set(name) != {r["clade_id"] for r in clades} | backbone:
        raise ValueError("the approved names do not cover the clades and backbone groups exactly")
    for r in [*clades, *({**r, "clade_id": r["subclade_id"]} for r in subclades if r["subclade_id"] in backbone)]:
        n = name[r["clade_id"]]
        if any(n[f] != r[f] for f in ("n_tips", "searches_passed", "ufboot_searches", "sh_alrt_searches")):
            raise ValueError(f"{r['clade_id']}: the approved name was given to another group")
        row = {"clade_id": r["clade_id"], "tree_id": TREE_ID, "scheme": SCHEME, "level": 1, "name": n["name"],
               "naming_basis": n["naming_basis"], "name_basis_type": n["name_basis_type"], **support(r)}
        if r["clade_id"] in backbone:
            row["parent_label"] = "backbone"
        else:
            s = {k: float(v) for k, v in stability[r["clade_id"]].items() if k.startswith("jaccard_")}
            row |= {"jaccard_run1": s["jaccard_run1"], "jaccard_run2": s["jaccard_run2"],
                    "jaccard_run3": s["jaccard_run3"], "jaccard_midpoint_rooting": s["jaccard_midpoint"],
                    "min_cross_replicate_jaccard": min(s.values())}
        insert(con, "clade", [row])
    insert(con, "clade", ({"clade_id": r["subclade_id"], "tree_id": TREE_ID, "scheme": SCHEME, "level": 2,
                           "parent_clade_id": r["parent_clade"], **support(r)}
                          for r in subclades if r["subclade_id"] not in backbone))
    insert(con, "clade_tip", tip_groups(refpkg).values())


def tip_groups(refpkg=REFPKG):
    """{tip accession: clade_tip row} of the ingroup tips; a backbone group is the tip's clade, not its subclade."""
    out = {}
    for r in read(refpkg / "clades" / f"{SCHEME}_tips.tsv"):
        clade, subclade = r["clade_id"], r["subclade_id"] or None
        if clade == BACKBONE and subclade:
            clade, subclade = subclade, None
        out[r["source_acc"]] = {"tree_id": TREE_ID, "source_acc": r["source_acc"],
                                "clade_id": None if clade == BACKBONE else clade, "subclade_id": subclade,
                                "clade_label": BACKBONE if clade == BACKBONE else None}
    return out


# ------------------------------------------------------------------------------------------------- record clades

def placement_row(p):
    """One placement as a clade_assignment row (without the record)."""
    group, subgroup = p["clade_id"] or None, p["subclade_id"] or None
    lwr, call = float(p["clade_lwr"]), p["clade_call"]
    sublwr, subcall = float(p["subclade_lwr"]), p["subclade_call"]
    if call != OUTGROUP and (subgroup or "").startswith(f"{SCHEME}_B"):   # a backbone group is the top-level group
        if group and lwr >= sublwr:
            raise ValueError(f"{p['source_acc']}: both a clade and a backbone group")
        group, lwr, call = subgroup, sublwr, subcall
        subgroup, sublwr, subcall = None, 0.0, "unassigned"
    ok = p["placement_qc"] == "ok"
    clade = group if call == "assigned" and ok else None
    subclade = subgroup if clade and subcall == "assigned" else None
    if subclade and not subclade.startswith(clade + "."):
        raise ValueError(f"{p['source_acc']}: subclade {subclade} is not in {clade}")
    return {"model": p["model_tag"], "basis": "placement", "clade_id": clade, "subclade_id": subclade,
            "clade_lwr": lwr, "subclade_lwr": sublwr, "best_edge": f"E{int(p['best_edge']):04d}",
            "best_lwr": float(p["best_lwr"]), "best_pendant": float(p["best_pendant"]),
            "n_credible95": int(p["n_credible95"]), "lwr_weighted_pendant": float(p["lwr_weighted_pendant"]),
            "clade_call": call, "subclade_call": subcall, "placement_qc": p["placement_qc"],
            "clade_call_qc": call if ok or call not in ("assigned", "tentative") else f"distant_{call}",
            "placement_clade_id": None if group == OUTGROUP else group,
            "placement_clade_label": OUTGROUP if group == OUTGROUP else None, "placement_subclade_id": subgroup}


def add_assignments(con, refpkg=REFPKG):
    """One primary row per record (tip or placement) and two model-sensitivity rows per placed record."""
    entry = dict(con.execute("SELECT source_acc, mrdb_acc FROM source_entry"))
    tips = tip_groups(refpkg)
    by_record = defaultdict(list)
    for (tip,) in con.execute("SELECT tip_accession FROM tree_node WHERE tree_id = ? AND kind = 'tip'", (TREE_ID,)):
        if tip in entry:
            by_record[entry[tip]].append(tips.get(tip))
    rows = []
    for acc, groups in by_record.items():   # a record whose source entries are two tips must have one clade
        found = {g and (g["clade_id"], g["subclade_id"]) for g in groups}
        if len(found) != 1:
            raise ValueError(f"{acc}: its tips are in different groups {found}")
        (group,) = found
        row = {"mrdb_acc": acc, "tree_id": TREE_ID, "model": PRIMARY, "basis": "outgroup_tip", "is_current": 1}
        if group:
            row |= {"basis": "reference_tip", "clade_id": group[0], "subclade_id": group[1]}
        rows.append(row)
    status = dict(con.execute("SELECT mrdb_acc, membership_status FROM membership"))
    placed = defaultdict(dict)
    for p in read(refpkg / "placement" / "mr_rt_005_placements_all_models.tsv"):
        row = placement_row(p)
        placed[entry[p["source_acc"]]][row["model"]] = row
    for acc, models in placed.items():
        if acc in by_record:
            raise ValueError(f"{acc} is a tip and was placed")
        primary = models[PRIMARY]
        if primary["clade_call"] == OUTGROUP and status[acc].startswith("typeI_"):
            agree = all(m["clade_call"] == OUTGROUP for m in models.values())
            primary["placement_qc_flag"] = f"{QC_FLAG}:" + (
                "consistent_outgroup_placement" if agree else "model_sensitive")
        rows += [{"mrdb_acc": acc, "tree_id": TREE_ID, **m, "is_current": int(tag == PRIMARY)}
                 for tag, m in models.items()]
    if by_record.keys() | placed.keys() != status.keys():
        raise ValueError("MR_RT_005 does not cover the records of the release")
    con.execute("UPDATE clade_assignment SET is_current = 0 WHERE is_current = 1")
    insert(con, "clade_assignment", sorted(rows, key=lambda r: (r["mrdb_acc"], r["model"])))
    return Counter(r["basis"] for r in rows if r["is_current"])


def record_clades(con, tree, model):
    """({mrdb_acc: clade}, {mrdb_acc: subclade}) of the primary assignments on one tree."""
    rows = con.execute("SELECT mrdb_acc, clade_id, subclade_id FROM clade_assignment WHERE tree_id = ? AND model = ?",
                       (tree, model)).fetchall()
    return {a: c for a, c, _ in rows}, {a: s for a, _, s in rows}


# ------------------------------------------------------------------------------------------ consensus and crosswalk

def add_consensus(con, consensus):
    for r in consensus.itertuples():
        con.execute("INSERT INTO clade_function_consensus VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
            r.level, r.group_id, int(r.n_records), int(r.n_E1), float(r.top_frac), r.consensus_status,
            r.clade_function if isinstance(r.clade_function, str) else None, r.E1_classes or None))


def add_crosswalk(con):
    """MR_CLD3 to MR_CLD5 by shared records, clade to clade and subclade to subclade. Fractions are of all records of
    the group, with or without a group on the other tree."""
    parent = {c: p or c for c, p in con.execute("SELECT clade_id, parent_clade_id FROM clade")}
    old, new = record_clades(con, OLD_TREE, OLD_PRIMARY), record_clades(con, TREE_ID, PRIMARY)
    for level, a, b in zip(("clade", "subclade"), old, new):
        size_a, size_b = (Counter(v for v in x.values() if v) for x in (a, b))
        for (x, y), n in sorted(Counter((a[r], b[r]) for r in a if a[r] and b[r]).items()):
            insert(con, "clade_crosswalk", [{
                "clade_id": x, "scheme": SCHEME, "other_id": y, "n_shared": n, "frac_of_mr_cld3": round(n / size_a[x], 3),
                "frac_of_other": round(n / size_b[y], 3), "level": level, "parent_clade_id": parent[x],
                "other_clade_id": y}])


# ------------------------------------------------------------------------------------------------------------ views

def update_views(con):
    """The compatibility views select MR_RT_003 by its model instead of is_current; the clade counts read the primary
    model of every tree."""
    edits = {"v_master": ("a.is_current = 1", f"a.model = '{OLD_PRIMARY}'"),
             "v_record_clade_mr_cld4": ("a.is_current = 1", f"a.model = '{OLD_PRIMARY}'"),
             "v_clade_counts": (f"model = '{OLD_PRIMARY}'", f"model IN ('{OLD_PRIMARY}', '{PRIMARY}')")}
    for view, (before, after) in edits.items():
        (sql,) = con.execute("SELECT sql FROM sqlite_schema WHERE type = 'view' AND name = ?", (view,)).fetchone()
        if before not in sql:
            raise ValueError(f"{view} does not contain {before!r}")
        con.execute(f"DROP VIEW {view}")
        con.execute(sql.replace(before, after))
