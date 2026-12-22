"""Gather the evidence for each query with the pinned tools and the release, then apply the verdict rules.

Reads an identification bundle (bundle.py), or a release directory of a repository checkout, and needs HMMER 3.4,
DIAMOND 2.1.10, MAFFT 7.526 and EPA-ng 0.3.8 on PATH (workflow/envs). The frozen scorer modules run from the copies in
frozen/ (byte-identical to pipeline/v150, pipeline/v140 and tools/; tests/test_identify_frozen.py), so no checkout is
needed. The release database is opened read-only and never written (docs/adr/0001).
"""
import contextlib
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .bundle import Bundle, canonical_tree, connect_ro, dataset_release, installed, sha256_file, tag_of  # noqa: F401 (sha256_file: tools/mrdb_search.py)
from .bundle import br_sequence, release_versions
from . import alignment, domain_trim, reference_sets, scoring, tm
from ._frozen import FROZEN
import rhodopsin_domains as rd  # frozen copy of tools/rhodopsin_domains.py
from .reference_sets import NearestSearch
from .rules import E1Neighbour, Evidence, IdenticalRecord, Placement, PlacementBranch, decide

DEFAULT_TAG = "v2.2.0"
SCORER_TAG = "v1.7.0"   # v2 releases keep the frozen v1.7.0 scorer and have no scorer/ of their own
DOMAIN_FLANK = 15    # pipeline/v150/place_queries.sh
# Releases from v2.1.0 on are built with merged rhodopsin domains (pipeline/v210/, docs/adr/0006): their trees are
# trimmed with the v2.1 trim, their helix-C motifs and E2 transfers read the domain, and a heliorhodopsin needs its
# retinal lysine. Queries follow the rules of the release they are identified against (docs/adr/0001), so verdicts
# against earlier releases do not change.
DOMAIN_RULES_FROM = (2, 1)


def release_version(db):
    """The release a database is, as a version tuple (bundle.release_versions; unreadable releases are refused)."""
    return max(release_versions(db))


def domain_rules(bundle):
    """Whether the release of `bundle` uses the v2.1 domain rules."""
    return release_version(bundle.db)[:2] >= DOMAIN_RULES_FROM


def _checkout():
    """The repository checkout this package runs from, or None when it is installed (e.g. as a wheel)."""
    root = Path(__file__).resolve().parents[3]
    ok = all((root / p).exists() for p in (".git", "pyproject.toml", "refpkg/MR_RT_003", "releases"))
    return root if ok else None


CHECKOUT = _checkout()
REPO = CHECKOUT   # the repository root, or None outside a checkout


def release_db(release_dir, db_path):
    db = db_path or os.environ.get("MRDB_DB")
    if db:
        if not os.path.exists(db):
            raise FileNotFoundError(f"release database not found: {db}")
        return db
    # beside the core file, a release can hold its audit file and the environmental database
    dbs = [f for f in sorted(glob.glob(os.path.join(release_dir, "db", "microrhododb_v*.sqlite")))
           if not re.search(r"_(audit|env_pilot)\.sqlite$", f)]
    if len(dbs) != 1:
        raise FileNotFoundError(f"expected one release database in {release_dir}/db (or set MRDB_DB), found {dbs}")
    return dbs[0]


def read_queries(path, *, strip_stops=True):
    """Query sequences by ID (first word of each header). Empty or duplicate IDs are refused, because the scorer
    keeps one sequence per ID while HMMER and DIAMOND keep all of them."""
    seqs, ids = {}, []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line.startswith(">"):
                fields = line[1:].split(maxsplit=1)
                if not fields:
                    raise ValueError(f"{path}: a FASTA header has no sequence ID")
                ids.append(fields[0])
                seqs[ids[-1]] = []
            elif line:
                if not ids:
                    raise ValueError(f"{path}: the FASTA must start with a sequence header")
                seqs[ids[-1]].append(line)
    if not ids:
        raise ValueError(f"no FASTA sequences in {path}")
    dup = sorted(i for i, n in Counter(ids).items() if n > 1)
    if dup:
        raise ValueError(f"{path}: duplicate sequence IDs: {', '.join(dup[:10])}")
    sequences = {q: "".join(parts).upper() for q, parts in seqs.items()}
    return ids, {q: seq.replace("*", "") for q, seq in sequences.items()} if strip_stops else sequences


def query_id(index):
    return f"mrdb_query_{index:06d}"


def prepare_queries(fasta):
    ids, sequences = read_queries(fasta, strip_stops=False)
    names = {query_id(i): q for i, q in enumerate(ids)}
    return {key: sequences[q] for key, q in names.items()}, names


def write_fasta(path, seqs):
    with open(path, "w") as f:
        for k, s in seqs.items():
            f.write(f">{k}\n{s}\n")


def none_if_blank(x):
    return x if isinstance(x, str) and x else None


def identical_records(con, seqs):
    rows = con.execute(
        "select p.sequence, v.mrdb_acc, v.source_acc, v.membership_status, v.func_class, v.evidence_level, "
        "v.clade_id, v.subclade_id, r.source from protein p join v_master v using(source_acc) "
        "left join record_clade r using(source_acc)").fetchall()
    by_seq = {}
    for s, *r in rows:
        by_seq.setdefault(s.upper().replace("*", ""), []).append(IdenticalRecord(
            mrdb_acc=r[0], source_acc=r[1], membership_status=r[2], func_class=none_if_blank(r[3]),
            evidence_level=r[4], clade_id=none_if_blank(r[5]), subclade_id=none_if_blank(r[6]),
            is_reference_tip=r[7] == "reference_tip"))
    return {q: tuple(sorted(by_seq.get(s, []), key=lambda r: r.source_acc)) for q, s in seqs.items()}


def e1_neighbours(con, query_fa, workdir, threads):
    rows = con.execute("select v.source_acc, v.mrdb_acc, v.clade_id, v.helixC_motif, v.func_class, p.sequence "
                       "from v_master v join protein p using(source_acc) "
                       "where v.evidence_level = 'E1' and v.clade_id is not null and v.clade_id != '' "
                       "and coalesce(v.is_engineered, 0) = 0").fetchall()
    if not rows:
        return {}
    meta = {r[0]: r[1:5] for r in rows}
    ref = os.path.join(workdir, "e1.faa")
    write_fasta(ref, {r[0]: r[5] for r in rows})
    dia = shutil.which("diamond") or "diamond"
    subprocess.run([dia, "makedb", "--in", ref, "-d", os.path.join(workdir, "e1"), "--quiet"], check=True)
    m8 = os.path.join(workdir, "e1.m8")
    subprocess.run([dia, "blastp", "-q", query_fa, "-d", os.path.join(workdir, "e1"), "-o", m8, "--more-sensitive",
                    "-k", "0", "--quiet", "-p", str(threads),
                    "--outfmt", "6", "qseqid", "sseqid", "pident", "bitscore"], check=True)
    out = {}
    with open(m8) as f:
        for line in f:
            q, t, pid, bits = line.split("\t")
            mrdb, clade, motif, func = meta[t]
            out.setdefault(q, []).append(E1Neighbour(mrdb_acc=mrdb, clade_id=none_if_blank(clade),
                                                     helixC_motif=none_if_blank(motif), func_class=func,
                                                     identity=round(float(pid) / 100, 4), bits=float(bits)))
    return out


def placement_branches(jplace):
    """Read up to five branches per query, in decreasing LWR through the 95% credible set."""
    fields = jplace["fields"]
    result = {}
    for placement in jplace["placements"]:
        branches = [
            PlacementBranch(f"E{row['edge_num']:04d}", row["like_weight_ratio"],
                            row["pendant_length"], row["distal_length"])
            for row in (dict(zip(fields, values)) for values in placement["p"])
        ]
        selected, weight = [], 0
        for branch in sorted(branches, key=lambda branch: (-branch.lwr, branch.edge))[:5]:
            selected.append(branch)
            weight += branch.lwr
            if weight >= 0.95:
                break
        for name in placement.get("n", placement.get("nm", [])):
            result[name if isinstance(name, str) else name[0]] = tuple(selected)
    return result


def place(seqs, refpkg, tree, workdir, threads, *, search_space=scoring.SEARCH_SPACE, segments=None):
    """Primary-model placement on the release's reference tree (`tree`, a bundle.ReferenceTree; its files in `refpkg`) as
    in pipeline/v150/place_queries.sh and pipeline/v210/place_records_v210.sh, summarised as in placement_assign.py. Query keys are internal and cannot clash with reference tips. `segments` ({query: (residues,
    start)}) are the trimmed queries to place, the v2.1 trim of the selected domain; without them the v1.5 trim runs."""
    import pandas as pd
    from placement_assign import assign, edge_sets, parse_jplace
    if not seqs:
        return {}
    os.makedirs(workdir, exist_ok=True)
    write_fasta(os.path.join(workdir, "q.faa"), seqs)
    rp, src = Path(refpkg), FROZEN
    py = [sys.executable, "-I"]
    w = lambda f: os.path.join(workdir, f)
    if segments is None:
        domain_trim.trim(w("q.faa"), (rp / "hmm/PF01036.25.hmm", rp / "hmm/PF18761.8.hmm"),
                         w("q.dom.faa"), w("q.dom_coords.tsv"), DOMAIN_FLANK, threads, search_space=search_space)
    else:
        write_fasta(w("q.dom.faa"), {q: segments[q][0] for q in seqs})
        pd.DataFrame([(q, len(seqs[q]), segments[q][1], segments[q][1] + len(segments[q][0]) - 1) for q in seqs],
                     columns=["acc", "length", "trim_start", "trim_end"]).to_csv(
            w("q.dom_coords.tsv"), sep="\t", index=False)
    with open(w("ref_plus_q.msa.faa"), "w") as out, open(w("mafft.log"), "w") as log:
        subprocess.run(["mafft", "--thread", str(threads), "--addfragments", w("q.dom.faa"), "--keeplength",
                        str(rp / tree.alignment)], check=True, stdout=out, stderr=log)
    subprocess.run(py + [str(src / "apply_clipkit_mask.py"), w("ref_plus_q.msa.faa"),
                         str(rp / tree.mask), str(rp / tree.alignment),
                         w("ref.trim.faa"), w("q.trim.faa")], check=True, stdout=subprocess.DEVNULL)
    model = (rp / tree.model).read_text().strip()
    with open(w("epa.log"), "w") as log:
        subprocess.run(["epa-ng", "--ref-msa", w("ref.trim.faa"), "--tree", str(rp / tree.tree),
                        "--query", w("q.trim.faa"), "--model", model, "--threads", str(threads), "--outdir", workdir,
                        "--redo", "--filter-max", "7"], check=True, stdout=log, stderr=subprocess.STDOUT)
    A = pd.read_csv(rp / "tips_annot.tsv", sep="\t")
    og = frozenset(A.loc[A.tip_role == "outgroup_heliorhodopsin", "source_acc"])
    T = pd.read_csv(rp / tree.clades, sep="\t").fillna("")
    L1 = {c: set(g.source_acc) for c, g in T[T.clade_id != "backbone_unassigned"].groupby("clade_id")}
    L2 = {c: set(g.source_acc) for c, g in T[T.subclade_id != ""].groupby("subclade_id")}
    t, P = parse_jplace(w("epa_result.jplace"))
    es = edge_sets(t, og)
    a1 = assign(P, es, L1, og).set_index("q")
    a2 = assign(P, es, L2, og).set_index("q")
    weighted_pendant = {q: float((g.lwr * g.pendant).sum() / g.lwr.sum()) for q, g in P.groupby("q")}
    branches = placement_branches(json.loads(Path(w("epa_result.jplace")).read_text()))
    return {k: Placement(clade_id=a1.at[k, "group"], clade_lwr=float(a1.at[k, "group_lwr"]),
                         subclade_id=a2.at[k, "group"], subclade_lwr=float(a2.at[k, "group_lwr"]),
                         lwr_weighted_pendant=weighted_pendant[k], branches=branches[k])
            for k in a1.index}


@dataclass(frozen=True)
class Identification:
    """Verdicts in input order, plus the tool outputs they were made from (frames as the tools return them), for
    callers such as tools/mrdb_search.py that report those outputs too."""
    db: str
    verdicts: list
    bundle: Bundle    # what was read: an identification bundle, or a release directory of a checkout
    scores: Any       # pipeline/v150/score_v150.compute
    family: Any       # tools/family_flag.flags
    motif: Any        # frozen helix-C motif columns
    nearest_search: dict | None
    tm_prediction: dict
    alignment_fasta: str | None = None
    alignment_note: str | None = None


def scorer_root(release_dir, db):
    """The release directory whose scorer/ a database is scored with: its own, or for a v2 release in a checkout that of
    v1.7.0."""
    if not (Path(release_dir) / "scorer").is_dir() and CHECKOUT and release_version(db) >= (2,):
        return CHECKOUT / "releases" / SCORER_TAG
    return Path(release_dir)


def from_release_dir(release_dir, db, refpkg_dir=None):
    return Bundle.from_release_dir(scorer_root(release_dir, db), db, refpkg_dir or CHECKOUT / canonical_tree(db).path)


def resolve(release=None, db_path=None, refpkg_dir=None):
    """What to identify against. `release` is a release tag ('v2.2.0' or '2.2.0'), an identification bundle directory, or a
    release directory of a repository checkout. A tag means the checkout's release directory when running from a
    checkout that has its database, else the bundle installed by `mrdb-identify fetch`. Without a release it is that of
    the database given (in a checkout: `db_path`, else MRDB_DB), else DEFAULT_TAG."""
    if not release and CHECKOUT and (db_path or os.environ.get("MRDB_DB")):
        db = release_db(None, db_path)
        return from_release_dir(CHECKOUT / "releases" / tag_of(dataset_release(db)), db, refpkg_dir)
    release = str(release or DEFAULT_TAG)
    if os.path.isdir(release):
        if os.path.isfile(os.path.join(release, "MANIFEST.json")):
            if db_path or refpkg_dir:
                raise ValueError("a bundle carries its own database and reference package; drop --db")
            return Bundle.open(release)
        if refpkg_dir is None and CHECKOUT is None:
            raise FileNotFoundError(f"{release} is not an identification bundle and there is no repository checkout "
                                    f"to take its reference package from")
        db = release_db(release, db_path)
        return from_release_dir(release, db, refpkg_dir)
    tag = tag_of(release)
    rd = CHECKOUT / "releases" / tag if CHECKOUT else None
    if rd is not None and rd.is_dir():
        try:
            db = release_db(str(rd), db_path)
            return from_release_dir(rd, db, refpkg_dir)
        except FileNotFoundError:
            if db_path:
                raise
    if db_path:
        raise FileNotFoundError(f"--db needs a release directory; {tag} is not one here")
    b = installed(tag)
    if b is None:
        raise FileNotFoundError(f"the {tag} identification bundle is not installed: run `mrdb-identify fetch {tag}`")
    return b


def reported_clade_lwr(v, p):
    """The placement weight behind the clade the verdict reports: backbone groups (such as MR_CLD3_B01) are level-2
    groups promoted to the clade (rules.classify), so they carry the level-2 weight; no clade, no weight.
    Summed EPA-ng weights may exceed 1 by floating-point rounding."""
    if p is None or v.clade_id is None:
        return None
    if v.clade_id == p.clade_id:
        return min(p.clade_lwr, 1.0)
    if v.clade_id == p.subclade_id:
        return min(p.subclade_lwr, 1.0)
    return None


def domain_envelopes(seqs, hits):
    """Read the best domain envelope for the same primary model selected by the frozen scorer."""
    import features_v140 as fx

    envelopes = {}
    for query, seq in seqs.items():
        features = fx.domain_features(query, seq, hits)
        hit = hits[features["primary_model"]].get(query)
        if hit:
            envelopes[query] = max(hit["doms"], key=lambda domain: domain["score"])["env"]
    return envelopes


def query_domains(seqs, hits, v21=False):
    """{query: (rhodopsin domains, selected domain)} for queries with a hit to the model the frozen scorer detects with.
    Every step that reads a domain reads the selected one, a domain of that model with the pieces HMMER reports for
    it merged (tools/rhodopsin_domains.py): from v2.1 (`v21`) its best domain, as the release's records and tree
    take; before, the domain holding its best single hit, the one the frozen pipeline read, so that the report
    describes the domain the verdict was made from. Where no domain of that model reaches the domain E-value, it is
    the best single hit, a Domain without pieces, which reports a position but carries no domain evidence
    (domain_evidence)."""
    import features_v140 as fx

    out = {}
    for query, seq in seqs.items():
        model = fx.domain_features(query, seq, hits)["primary_model"]
        hit = hits[model].get(query)
        if not hit:
            continue
        domains = rd.logical_domains([h for m in ("PF01036", "PF18761") if query in hits[m]
                                      for h in rd.from_scan(hits[m][query]["doms"], m)])
        best = (rd.best_of(domains, model) if v21 else
                max((d for d in domains if d.model == model), key=lambda d: (d.best_piece_bits, -d.env_from),
                    default=None))
        if best is None:
            top = max(hit["doms"], key=lambda domain: domain["score"])
            best = rd.Domain(model, *top["env"], *top["ali_hmm"], 0.0, round(top["score"], 1), top["i_evalue"])
        out[query] = (domains, best)
    return out


def curated_sites(db):
    """{mrdb_acc: (model, residue, position)}: retinal sites set by signed curation decisions (record_domain rows with
    site_source 'curated', from v2.1.0), which identification applies to a query identical to the record. Empty for a
    database without them."""
    with contextlib.closing(connect_ro(db)) as con:
        columns = {row[1] for row in con.execute("PRAGMA table_info(record_domain)")}
        if "site_source" not in columns:
            return {}
        return {acc: (model, residue, position) for acc, model, residue, position in con.execute(
            "SELECT mrdb_acc, model, retinal_site_residue, retinal_site_position FROM record_domain "
            "WHERE site_source = 'curated'")}


def domain_evidence(domain):
    """Whether a selected domain is a real domain (not the single-hit fallback of query_domains)."""
    return bool(domain.pieces)


def motif_report(seqs, hmm, db, workdir):
    """Derive the frozen helix-C motif and its query positions from one PF01036 alignment."""
    import features_v140 as fx
    import helixc_motif as hc
    import pandas as pd

    if not seqs:
        return pd.DataFrame(columns=hc.COLUMNS), {}
    hmmer_bin = os.path.dirname(shutil.which("hmmalign") or "hmmalign")
    os.makedirs(workdir, exist_ok=True)
    alignment, _ = fx.run_hmmalign(hmmer_bin, hmm, {hc.BR_ROW: br_sequence(db), **seqs}, workdir, "helixc_pf01036")
    columns = hc.br_columns(alignment[hc.BR_ROW])
    motif_sites = ("D85", "T89", "D96")
    rows, positions = [], {}
    for query in seqs:
        row = alignment.get(query)
        residues, ordinals = {}, {}
        for site, col in columns.items():
            residue, ordinal = None, None
            if row:
                (residue, ordinal), = fx.read_lysine({query: row}, col).values()
            residues[site] = residue or ("-" if row else "")
            ordinals[site] = ordinal
        motif = "".join(residues[site] for site in motif_sites)
        rows.append({"source_acc": query, **{f"res_{site}": res for site, res in residues.items()},
                     "helixC_motif": motif, "motif_class": hc.motif_class(motif)})
        positions[query] = tuple(ordinals[site] for site in motif_sites)
    return pd.DataFrame(rows, columns=hc.COLUMNS), positions


def run_identification(fasta, db_path=None, release_dir=None, refpkg_dir=None, workdir=None, threads=4,
                       bundle=None, nearest=NearestSearch(), *, tm_mode=None, tmhmm=None, tm_max=None,
                       tm_max_length=None, progress=None, include_alignment=False,
                       _search_space=scoring.SEARCH_SPACE):
    bundle = bundle or resolve(release_dir, db_path, refpkg_dir)
    sequences, names = prepare_queries(fasta)
    return _run_identification(
        sequences, names, bundle, workdir=workdir, threads=threads,
        nearest=nearest, tm_mode=tm_mode, tmhmm=tmhmm, tm_max=tm_max, tm_max_length=tm_max_length,
        progress=progress, include_alignment=include_alignment, search_space=_search_space)


def _run_identification(sequences, names, bundle, *, workdir=None, threads=4, nearest=NearestSearch(),
                        tm_mode=None, tmhmm=None, tm_max=None, tm_max_length=None, progress=None,
                        include_alignment=False, search_space=scoring.SEARCH_SPACE):
    """Identify sequences keyed by internal ID, then restore the user IDs in the result."""
    import pandas as pd
    import family_flag
    import features_v140 as fx
    b = bundle
    db, R, sd = str(b.db), str(b.scorer_root), str(b.scorer)
    tm_mode = tm_mode or os.getenv("MRDB_TM") or "auto"
    selection = tm.select(tm_mode, tmhmm)
    predictor, _ = selection
    prediction = dict(predictor=predictor.name if predictor else None, mode=tm_mode, max_queries=tm_max,
                      max_length=tm_max_length)
    if not sequences:
        if progress is not None:
            progress("writing", 1, 1)
        search = reference_sets.describe(b, nearest) if nearest is not None else None
        return Identification(db, [], b, pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), search, prediction)
    seqs = {key: seq.replace("*", "") for key, seq in sequences.items()}
    ids = list(seqs)
    hmms = (f"{sd}/PF01036.25.hmm", f"{sd}/PF18761.8.hmm")
    hits = scoring.scan_domains(seqs, fx.load_hmms(hmms), search_space=search_space)
    v21 = domain_rules(b)
    found = query_domains(seqs, hits, v21)
    models = dict(zip(("PF01036", "PF18761"), hmms))
    # The residue at the retinal site of every domain (tools/rhodopsin_domains.retinal_sites): the report shows the
    # selected domain's. From v2.1 a curated site of an identical record applies, the selected domain is the call
    # domain, and a query's lysine is read from the domains of its primary model (credit_lysine below).
    with tempfile.TemporaryDirectory(prefix="mrdb_sites_") as tmp:
        sites = (rd.retinal_sites(seqs, {q: ds for q, (ds, _) in found.items()}, models, tmp)
                 if any(ds for ds, _ in found.values()) else {})
    with contextlib.closing(connect_ro(db)) as con:
        same = identical_records(con, seqs)
    if v21:
        curated = curated_sites(db)
        for q, (ds, best) in list(found.items()):
            for record in same[q]:
                if record.mrdb_acc in curated:
                    model, residue, position = curated[record.mrdb_acc]
                    target = rd.best_of(ds, model)
                    if target is not None:
                        sites[q, ds.index(target) + 1] = (residue, position)
            if ds:
                found[q] = (ds, rd.call_domain(ds, [sites[q, i][0] for i in range(1, len(ds) + 1)]))
    lysine = {q for q, (ds, best) in found.items()
              if any(sites[q, i][0] == "K" for i, d in enumerate(ds, 1) if d.model == best.model)}
    # Queries with a rhodopsin domain, whole, and their selected domain (+/- the placement flank) with its start.
    # Nearest records and TM helices always read the domain; E1 neighbours read it from v2.1 on (domain_rules).
    with_domain = {q: seqs[q] for q in found}
    segments = {q: rd.segment(seqs[q], best, DOMAIN_FLANK) for q, (_, best) in found.items()}
    domain_seqs = {q: part for q, (part, _) in segments.items()}
    starts = {q: start for q, (_, start) in segments.items()}
    # hmmalign aligns one domain per sequence, and the residues around a domain can change its path, so the steps
    # built on it (the query alignment; from v2.1 the helix-C motif) read the whole protein, as the release's records
    # and nearest records were read, unless the protein has another domain of the selected domain's model, which
    # hmmalign could align instead; then they read the selected domain.
    repeated = {q for q, (ds, best) in found.items() if sum(d.model == best.model for d in ds) > 1}
    hmm_seqs = {q: domain_seqs[q] if q in repeated else seqs[q] for q in found}
    hmm_starts = {q: starts[q] if q in repeated else 1 for q in found}
    hint_seqs = hmm_seqs if v21 else with_domain
    e1_seqs = domain_seqs if v21 else with_domain
    fitting = any(tm_max_length is None or len(domain_seqs[q]) <= tm_max_length for q in domain_seqs)
    run_tm = predictor is not None and tm_max != 0 and fitting
    stages = ["scoring", "placement"]
    if nearest is not None:
        stages.append("nearest")
    if run_tm:
        stages.append("tm")
    stages.append("writing")

    def start(stage):
        if progress is not None:
            progress(stage, stages.index(stage) + 1, len(stages))

    cm = contextlib.nullcontext(workdir) if workdir else tempfile.TemporaryDirectory(prefix="mrdb_identify_")
    with cm as wd:
        os.makedirs(wd, exist_ok=True)
        start("scoring")
        with tempfile.TemporaryDirectory(prefix="queries_", dir=wd) as stage:
            fasta = Path(stage) / "queries.faa"
            write_fasta(fasta, sequences)
            scores = scoring.compute(fasta, f"{sd}/seeds.faa", f"{sd}/seed_meta.tsv", *hmms,
                                     os.path.join(wd, "score"), search_space=search_space, hits=hits)
            if v21:
                scores = scoring.credit_lysine(scores, lysine)
            family = family_flag.flags(fasta, R, workdir=os.path.join(wd, "family"), threads=threads)
        motif, motif_positions = motif_report(hint_seqs, hmms[0], db, os.path.join(wd, "motif"))
        if v21:   # motif positions in protein coordinates
            motif_positions = {q: tuple(None if p is None else p + hmm_starts[q] - 1 for p in ps)
                               for q, ps in motif_positions.items()}
        S, F, M = scores.set_index("source_acc"), family.set_index("query"), motif.set_index("source_acc")
        # From v2.1 a heliorhodopsin needs a lysine in one of its PF18761 domains (a query with no domain has none).
        helio_lysine = {q: any(sites[q, i][0] == "K" for i, d in enumerate(ds, 1) if d.model == "PF18761")
                        for q, (ds, _) in found.items() if v21 and bool(S.loc[q].is_helio_primary)}
        con = connect_ro(db)
        try:
            e1 = {}
            domain_fasta, e1_fasta = Path(wd) / "domains.faa", Path(wd) / "e1_queries.faa"
            if domain_seqs:
                write_fasta(domain_fasta, domain_seqs)
                write_fasta(e1_fasta, e1_seqs)
                os.makedirs(os.path.join(wd, "e1"), exist_ok=True)
                e1 = e1_neighbours(con, e1_fasta, os.path.join(wd, "e1"), threads)
        finally:
            con.close()

        def base(q):
            r = S.loc[q]
            has_domain = bool(r.gate_has_domain)
            helio = bool(r.is_helio_primary)
            # PF01036 hmmalign is not homologous without a domain hit or on a PF18761 heliorhodopsin
            m = M.loc[q] if q in M.index and has_domain and not helio else None
            return dict(query=q, membership_score=0.0 if pd.isna(r.membership_score) else float(r.membership_score),
                        has_domain=has_domain, heliorhodopsin_primary=helio,
                        positive_typeI_margin=bool(r.gate_positive_typeI_margin), identical_records=same[q],
                        helixC_motif=None if m is None else none_if_blank(m.helixC_motif),
                        motif_class=None if m is None else none_if_blank(m.motif_class),
                        e1_neighbours=tuple(e1.get(q, ())),
                        novel_family_hit=none_if_blank(F.loc[q].novel_family_hit) if q in F.index else None,
                        heliorhodopsin_lysine=helio_lysine.get(q),
                        meets_member_criteria=r.membership_category in ("high_confidence_type_I", "confirmed_type_I"))

        first = {q: decide(Evidence(**base(q))) for q in ids}
        to_place = {q: seqs[q] for q, v in first.items()
                    if v.detection == "type_I_rhodopsin" and not any(r.is_reference_tip for r in same[q])}
        start("placement")
        placed = (place(to_place, b.refpkg, b.tree, os.path.join(wd, "place"), threads, search_space=search_space,
                        segments=segments if v21 else None) if to_place else {})
        verdicts = [decide(Evidence(**base(q), placement=placed.get(q))) if q in to_place else first[q] for q in ids]
        records, search = {}, None
        if nearest is not None:
            start("nearest")
            if domain_seqs:
                records, search = reference_sets.nearest(b, domain_fasta, nearest, wd, threads)
            else:
                search = reference_sets.describe(b, nearest)
        # Add the report only after all identification and nearest-record decisions have been made.
        report = []
        for v in verdicts:
            r = S.loc[v.query]
            domain = bool(r.gate_has_domain)
            lysine_applicable = domain and (not bool(r.is_helio_primary) or v.query in helio_lysine)
            p = placed.get(v.query)
            # The report describes the selected domain: its bounds, score, coverage and retinal site. A query whose
            # best hit is not a domain (query_domains) shows the frozen scorer's values instead.
            score, coverage, lysine, position = float(r.dom_score), float(r.hmm_cov), bool(r.has_retinal_lysine), (
                int(r.retinal_pos) if pd.notna(r.retinal_pos) else None)
            ds, shown = found[v.query] if domain else ((), None)
            if shown is not None and domain_evidence(shown):
                residue, position = sites[v.query, ds.index(shown) + 1]
                score, coverage, lysine = shown.bits, shown.hmm_cov, residue == "K"
            if v.query in helio_lysine:
                # From v2.1 the lysine a heliorhodopsin needs is reported: the selected domain's, or that of the
                # domain that carries it (MRDB005070), so the report shows the check the detection applied.
                lysine = helio_lysine[v.query]
                own = sites[v.query, ds.index(shown) + 1] if shown in ds else (None, None)
                others = [sites[v.query, i][1] for i, d in enumerate(ds, 1)
                          if d.model == "PF18761" and sites[v.query, i][0] == "K"]
                position = own[1] if own[0] == "K" else others[0] if others else None
            report.append(replace(
                v, nearest_records=records.get(v.query, ()) if nearest is not None else None,
                sequence_length=len(seqs[v.query]), domain_model=r.primary_model if domain else None,
                domain_start=shown.env_from if shown else None, domain_end=shown.env_to if shown else None,
                domain_score=score if domain else None,
                domain_coverage=coverage if domain else None,
                retinal_lysine=lysine if lysine_applicable else None,
                retinal_lysine_position=position if lysine_applicable else None,
                motif_positions=motif_positions[v.query] if v.helixC_motif is not None else None,
                clade_lwr=reported_clade_lwr(v, p),
                placement_branches=p.branches if p else None,
            ))
        aligned = None
        alignment_note = None
        if include_alignment and nearest is not None:
            try:
                aligned = (alignment.align_queries(report, hmm_seqs, db, nearest.reference_set,
                                                   dict(zip(("PF01036", "PF18761"), hmms)), Path(wd) / "alignment",
                                                   names, starts=hmm_starts, proteins=seqs)
                           if domain_seqs else "")
            except Exception as exc:
                alignment_note = f"Query alignment failed ({type(exc).__name__}): {exc}"
        if run_tm:
            start("tm")
        verdicts = tm.annotate(report, {**seqs, **domain_seqs}, threads, wd, selection=selection,
                               max_queries=tm_max, max_length=tm_max_length, starts=starts)
    start("writing")
    return Identification(db, [replace(v, query=names[v.query]) for v in verdicts], b,
                          scores.assign(source_acc=scores.source_acc.map(names)),
                          family.assign(query=family["query"].map(names)),
                          motif.assign(source_acc=motif.source_acc.map(names)), search, prediction, aligned, alignment_note)


def identify(fasta, db_path=None, release_dir=None, refpkg_dir=None, workdir=None, threads=4, bundle=None,
             nearest=NearestSearch(), *, tm_mode=None, tmhmm=None, tm_max=None, tm_max_length=None):
    """One Verdict per query in `fasta`, in input order, against a frozen release (resolve)."""
    return run_identification(fasta, db_path, release_dir, refpkg_dir, workdir, threads, bundle, nearest,
                              tm_mode=tm_mode, tmhmm=tmhmm, tm_max=tm_max, tm_max_length=tm_max_length).verdicts
