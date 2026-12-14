"""Stream one protein FASTA and identify its rhodopsin-domain proteins."""
import gzip
import json
import re
import zlib
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from . import scoring
from .run import domain_envelopes, run_identification, write_fasta

GZIP_MAGIC = b"\x1f\x8b"
BATCH_SIZE = 1024
AMINO = re.compile(rb"[A-Za-z*]+")
WHITESPACE = re.compile(rb"[ \t]+")
CONTROLS = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f\u2028\u2029]")
NUCLEOTIDES = b"ACGTUN"
DOMAIN_LIMIT_EXIT = 3


@dataclass(frozen=True)
class Limits:
    max_proteins: int = 100_000
    max_bytes: int = 50_000_000
    min_length: int = 30
    max_length: int = 5000
    max_domain: int | None = None

    def __post_init__(self):
        if min(self.max_proteins, self.max_bytes, self.min_length) < 1 or self.max_length < self.min_length:
            raise ValueError("proteome limits must be positive and the maximum length must be at least the minimum")
        if self.max_domain is not None and self.max_domain < 1:
            raise ValueError("--max-domain must be at least 1")

    @property
    def max_upload_bytes(self):
        # Permit gzip framing overhead for an incompressible FASTA near the decompressed limit.
        return self.max_bytes + max(65_536, self.max_bytes // 100)


class ProteomeError(ValueError):
    def __init__(self, code, detail, status=400):
        super().__init__(detail)
        self.code, self.status = code, status


class DomainLimitError(ValueError):
    def __init__(self, count, limit):
        super().__init__(f"Found {count:,} proteins with a rhodopsin domain. The limit is {limit:,}. "
                         "Run locally with mrdb-identify proteome INPUT.faa -o verdicts.tsv.")


@contextmanager
def open_fasta(path):
    with (nullcontext(path) if hasattr(path, "peek") else Path(path).open("rb")) as stream:
        if stream.peek(2).startswith(GZIP_MAGIC):
            try:
                with gzip.GzipFile(fileobj=stream) as decoded:
                    yield decoded
            except (gzip.BadGzipFile, EOFError, zlib.error):
                raise ProteomeError("invalid_gzip", "the gzip FASTA is incomplete or invalid") from None
        else:
            yield stream


def proteins(path, limits):
    """Yield validated (ID, residues) pairs."""
    for query, residues, _ in _records(path, limits):
        yield query, residues


def _records(path, limits):
    """Yield (ID, residues, nucleotide_like) and check the composition of the whole FASTA."""
    ids, residues, query = set(), bytearray(), None
    nucleotide_like = 0

    def record():
        nonlocal nucleotide_like
        if not residues:
            raise ProteomeError("empty_sequence", f"protein {query[:60]!r} has no residues")
        looks_like_nt = len(residues.translate(None, NUCLEOTIDES)) * 10 <= len(residues)
        nucleotide_like += looks_like_nt
        return query, residues.decode("ascii"), looks_like_nt

    remaining = limits.max_bytes
    with open_fasta(path) as stream:
        while line := stream.readline(remaining + 1):
            remaining -= len(line)
            if remaining < 0:
                raise ProteomeError("too_large", f"the decompressed FASTA exceeds {limits.max_bytes:,} bytes", 413)
            line = line.strip(b" \t\r\n")
            if not line:
                continue
            if line.startswith(b">"):
                if query is not None:
                    yield record()
                if len(ids) >= limits.max_proteins:
                    raise ProteomeError("too_many_sequences", f"at most {limits.max_proteins:,} proteins per proteome")
                try:
                    header = line[1:].decode("utf-8")
                except UnicodeDecodeError:
                    raise ProteomeError("invalid_fasta", "the FASTA header is not UTF-8") from None
                if CONTROLS.search(header):
                    raise ProteomeError("invalid_fasta", "a FASTA header contains a control character")
                fields = header.split(maxsplit=1)
                if not fields:
                    raise ProteomeError("empty_id", "a FASTA header has no protein ID")
                query = fields[0]
                if query in ids:
                    raise ProteomeError("duplicate_id", f"duplicate protein ID: {query[:60]!r}")
                ids.add(query)
                residues.clear()
            else:
                if query is None:
                    raise ProteomeError("invalid_fasta", "the file must start with a FASTA header ('>ID ...')")
                line = WHITESPACE.sub(b"", line)
                if not AMINO.fullmatch(line):
                    raise ProteomeError("invalid_residues", f"protein {query[:60]!r} contains invalid residues")
                residues.extend(line.upper().replace(b"*", b""))
    if query is None:
        raise ProteomeError("no_sequences", "no FASTA proteins found")
    yield record()
    if nucleotide_like * 2 > len(ids):
        raise ProteomeError("nucleotide_sequence", "this looks like a genome or nucleotide FASTA. "
                            "Submit a protein FASTA.")


def scan(fasta, bundle, limits, *, threads, workdir, progress, **options):
    """Scan bounded batches, then use the standard identification for domain-bearing proteins."""
    import family_flag
    import features_v140 as fx

    hmms = fx.load_hmms((bundle.scorer / "PF01036.25.hmm", bundle.scorer / "PF18761.8.hmm"))
    summary = dict(total_proteins=0, with_domain=0, without_domain=0, too_short=0, too_long=0,
                   nucleotide_like=0, novel_family_hits=[])
    with TemporaryDirectory(prefix="mrdb_proteome_", dir=workdir) as tmp:
        tmp = Path(tmp)
        eligible, selected = tmp / "eligible.faa", tmp / "domains.faa"
        batch = {}

        def scan_batch(out):
            if not batch:
                return
            hits = scoring.scan_domains(batch, hmms)
            envelopes = domain_envelopes(batch, hits)
            summary["with_domain"] += len(envelopes)
            summary["without_domain"] += len(batch) - len(envelopes)
            for query in envelopes:
                out.write(f">{query}\n{batch[query]}\n")
            write_fasta(eligible, batch)
            flags = family_flag.flags(eligible, str(bundle.scorer_root), workdir=tmp / "family", threads=threads)
            summary["novel_family_hits"].extend(
                {"query": row.query, "novel_family_hit": row.novel_family_hit}
                for row in flags.itertuples() if isinstance(row.novel_family_hit, str) and row.novel_family_hit
            )
            batch.clear()

        def update(stage, step=1, of=1):
            if progress is not None:
                progress(stage, step, of, proteins_scanned=summary["total_proteins"])

        update("scan")
        with selected.open("w", encoding="utf-8") as out:
            for query, residues, nucleotide_like in _records(fasta, limits):
                summary["total_proteins"] += 1
                summary["nucleotide_like"] += nucleotide_like
                if len(residues) < limits.min_length:
                    summary["too_short"] += 1
                elif len(residues) > limits.max_length:
                    summary["too_long"] += 1
                else:
                    batch[query] = residues
                if summary["total_proteins"] % BATCH_SIZE == 0:
                    scan_batch(out)
                    update("scan")
            scan_batch(out)
            update("scan")
        if limits.max_domain is not None and summary["with_domain"] > limits.max_domain:
            if progress is not None:
                progress("scan", 1, 1, proteins_scanned=summary["total_proteins"], with_domain=summary["with_domain"])
            raise DomainLimitError(summary["with_domain"], limits.max_domain)
        result = run_identification(selected, bundle=bundle, threads=threads, workdir=workdir, progress=update,
                                    _allow_empty=True, **options)
    return result, summary


def write_summary(path, summary):
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
