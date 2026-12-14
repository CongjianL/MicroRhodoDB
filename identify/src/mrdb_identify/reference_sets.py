"""Evidence-level subsets of a release, and the records nearest to each query."""
import os
import subprocess
import tempfile
import warnings
from heapq import nsmallest
from contextlib import closing
from dataclasses import asdict, dataclass
from itertools import chain, groupby
from pathlib import Path

from .bundle import cache_dir, connect_ro

LEVELS = ("E1", "E2", "E3", "E4", "E5")


@dataclass(frozen=True)
class NearestSearch:
    reference_set: str = "E5"
    max_nearest: int = 10
    evalue: float = 1e-5
    min_identity: float | None = None

    def __post_init__(self):
        if self.reference_set not in LEVELS:
            raise ValueError("reference_set must be E1, E2, E3, E4 or E5")
        if type(self.max_nearest) is not int or not 1 <= self.max_nearest <= 50:
            raise ValueError("max_nearest must be an integer from 1 to 50")
        if type(self.evalue) not in (int, float) or not 0 < self.evalue <= 10:
            raise ValueError("evalue must be greater than 0 and at most 10")
        if self.min_identity is not None and (type(self.min_identity) not in (int, float)
                                              or not 0 <= self.min_identity <= 100):
            raise ValueError("min_identity must be a percentage from 0 to 100")


@dataclass(frozen=True)
class NearestRecord:
    mrdb_acc: str
    source_accs: tuple[str, ...]
    evidence_level: str
    membership_status: str
    func_class: str | None
    clade_id: str | None
    subclade_id: str | None
    identity: float
    bits: float
    evalue: float
    query_coverage: float


def members(con, level):
    """Select accessions by their best eligible evidence, retaining every eligible source ID."""
    if level not in LEVELS:
        raise ValueError(f"unknown reference set {level}")
    rows = con.execute("""
        select v.mrdb_acc, p.sequence, v.evidence_level, v.membership_status,
               nullif(v.func_class, ''), nullif(v.clade_id, ''), nullif(v.subclade_id, ''), v.source_acc
        from v_master v join protein p using(source_acc)
        where membership_status != 'decoy_or_rejected' and coalesce(is_engineered, 0) != 1
        order by v.mrdb_acc, v.evidence_level, v.source_acc
    """)
    result = []
    for _, group in groupby(rows, key=lambda r: r[0]):
        best = next(group)
        if best[2] in LEVELS and best[2] <= level:
            sources = tuple(sorted([best[-1], *(r[-1] for r in group)]))
            result.append((*best[:-1], sources))
    return result


def fasta(con, level):
    return "".join(f">{acc} {best}\n{seq}\n" for acc, seq, best, *_ in members(con, level))


def diamond_version():
    result = subprocess.check_output(["diamond", "version"], text=True)
    return result.strip().split()[-1]


def _build(bundle, level, dest, tmp):
    ref = Path(tmp) / "reference.faa"
    with closing(connect_ro(bundle.db)) as con:
        ref.write_bytes(fasta(con, level).encode("ascii"))
    db = Path(tmp) / "reference.dmnd"
    subprocess.run(["diamond", "makedb", "--in", ref, "-d", db, "--quiet"], check=True)
    os.replace(db, dest)


def _user_cache():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "microrhododb"


# Keep the fallback private and reusable throughout this process.
_fallback = None


def database(bundle, level):
    if level not in LEVELS:
        raise ValueError(f"unknown reference set {level}")
    key = bundle.manifest_sha256 or bundle.source_db_sha256
    name = f"{key}_{level}_{diamond_version()}.dmnd"
    prebuilt = cache_dir() / "reference_sets" / name
    if prebuilt.is_file():
        return prebuilt
    try:
        writable = Path(os.environ.get("MRDB_REFSET_CACHE") or _user_cache() / "reference_sets")
        if writable.resolve().is_relative_to(bundle.scorer_root.resolve()):
            raise OSError("the configured cache is inside the release directory")
        writable.mkdir(parents=True, exist_ok=True)
        if (writable / name).is_file():
            return writable / name
        staging = tempfile.TemporaryDirectory(dir=writable)
    except (OSError, RuntimeError) as exc:   # RuntimeError: no home directory to put a cache in
        global _fallback
        if _fallback is None:
            _fallback = tempfile.TemporaryDirectory(prefix="mrdb_reference_sets_")
        writable = Path(_fallback.name)
        warnings.warn(f"Reference-set cache unavailable ({exc}); using {writable}", stacklevel=2)
        if (writable / name).is_file():
            return writable / name
        staging = tempfile.TemporaryDirectory(dir=writable)
    with staging as tmp:
        _build(bundle, level, writable / name, tmp)
    return writable / name


def describe(bundle, params):
    """Search parameters and release set size, even when no query has a domain."""
    with closing(connect_ro(bundle.db)) as con:
        size = len(members(con, params.reference_set))
    return {**asdict(params), "reference_set_size": size, "diamond_version": diamond_version()}


def nearest(bundle, query_fa, params, workdir, threads):
    """Return ranked records by query and the search provenance for the verdict file."""
    db = database(bundle, params.reference_set)
    out = Path(workdir) / "nearest.m8"
    identity = [] if params.min_identity is None else ["--id", str(params.min_identity)]
    subprocess.run(["diamond", "blastp", "-q", query_fa, "-d", db, "-o", out, "--more-sensitive",
                    "--max-hsps", "1", "-k", "0", "-e", str(params.evalue), *identity, "--threads", str(threads),
                    "--quiet", "--outfmt", "6", "qseqid", "sseqid", "pident", "bitscore", "evalue", "qcovhsp"],
                   check=True)
    with closing(connect_ro(bundle.db)) as con:
        meta = {row[0]: row[2:] for row in members(con, params.reference_set)}
    # Bound memory by the requested ranks even for large batches. Merge any
    # repeated query groups so the result is independent of DIAMOND output order.
    hits = {}
    with out.open() as f:
        rows = (line.split("\t") for line in f)
        for q, group in groupby(rows, key=lambda r: r[0]):
            scores = ((-float(bits), float(ev), acc, float(pid), float(cov))
                      for _, acc, pid, bits, ev, cov in group)
            hits[q] = nsmallest(params.max_nearest, chain(hits.get(q, ()), scores))
    records = {}
    for q, found in hits.items():
        ranked = []
        for negative_bits, ev, acc, pid, cov in found:
            level, status, func, clade, subclade, sources = meta[acc]
            ranked.append(NearestRecord(acc, sources, level, status, func, clade, subclade,
                                        round(pid / 100, 4), -negative_bits, ev, cov / 100))
        records[q] = tuple(ranked)
    return records, {**asdict(params), "reference_set_size": len(meta), "diamond_version": diamond_version()}
