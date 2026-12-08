"""Check a submitted FASTA before it is queued, so a job fails only for reasons the user cannot see in advance.

The ID rules are those of microrhododb.identify.run.read_queries (first word of the header; empty or duplicate IDs
refused). Messages name the offending sequence ID, never sequence content. The accepted queries are written back as
one header line and one sequence line each, so the file identification reads is the file that was checked.
"""
import re
from collections import Counter
from dataclasses import dataclass

AMINO = re.compile(r"[A-Z*]*")
BLANKS = re.compile(r"[ \t]+")
CONTROL = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f\u2028\u2029]")   # C0, DEL, C1, line separators; tab is allowed
NUCLEOTIDES = set("ACGTUN")
NUCLEOTIDE_FRACTION = 0.9   # a protein of 30+ residues made of >= 90% A, C, G, T, U, N is practically unknown


@dataclass(frozen=True)
class Limits:
    max_sequences: int = 500
    min_length: int = 30
    max_length: int = 5000
    max_bytes: int = 1_000_000


class FastaError(ValueError):
    """A refused submission. `code` is the API error code, `status` the HTTP status."""

    def __init__(self, code, detail, status=400):
        super().__init__(detail)
        self.code, self.detail, self.status = code, detail, status


def _name(qid):
    return repr(qid if len(qid) <= 60 else qid[:60] + "...")


def check(text, limits=Limits()):
    """(normalized FASTA, number of queries) for `text`, or FastaError."""
    try:
        size = len(text.encode("utf-8"))
    except UnicodeEncodeError:
        raise FastaError("invalid_fasta", "the FASTA is not UTF-8 text") from None
    if size > limits.max_bytes:
        raise FastaError("too_large", f"the FASTA is larger than {limits.max_bytes:,} bytes; for larger batches use "
                                      f"the local option (mrdb-identify)", status=413)
    records = []   # [header line, [sequence lines]]
    # only \n, \r\n and \r end a line, and only spaces and tabs are blanks (str.splitlines and str.split would also
    # take form feeds and other control characters, hiding them from the checks below)
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = line.strip(" \t")
        if not line:
            continue
        if line.startswith(">"):
            records.append([line, []])
        elif not records:
            raise FastaError("invalid_fasta", "the text does not start with a FASTA header ('>ID ...')")
        else:
            records[-1][1].append(BLANKS.sub("", line))
    if not records:
        raise FastaError("no_sequences", "no FASTA sequences found")
    if len(records) > limits.max_sequences:
        raise FastaError("too_many_sequences", f"{len(records):,} sequences; at most {limits.max_sequences:,} per job. "
                                               f"For larger batches use the local option (mrdb-identify)")
    for i, (header, _) in enumerate(records, 1):
        # a NUL or control character would be cut or read differently by the C tools than by Python
        if CONTROL.search(header):
            raise FastaError("invalid_fasta", f"the header of sequence number {i} contains a control character")
    ids = [(h[1:].split() or [""])[0] for h, _ in records]
    for i, qid in enumerate(ids, 1):
        if not qid:
            raise FastaError("empty_id", f"the header of sequence number {i} has no sequence ID")
    dup = sorted(q for q, n in Counter(ids).items() if n > 1)
    if dup:
        raise FastaError("duplicate_id", "duplicate sequence IDs: " + ", ".join(_name(q) for q in dup[:10]))
    out = []
    for qid, (header, lines) in zip(ids, records):
        seq = "".join(lines)
        up = seq.upper()
        if not AMINO.fullmatch(up):
            bad = sorted(set(re.sub(r"[A-Z*]", "", up)))
            raise FastaError("invalid_residues", f"sequence {_name(qid)} contains characters that are not amino-acid "
                                                 f"letters (A-Z, *): {' '.join(repr(c) for c in bad[:5])}")
        residues = up.replace("*", "")
        if not residues:
            raise FastaError("empty_sequence", f"sequence {_name(qid)} has no residues")
        if sum(c in NUCLEOTIDES for c in residues) >= NUCLEOTIDE_FRACTION * len(residues):
            raise FastaError("nucleotide_sequence", f"sequence {_name(qid)} looks like a nucleotide sequence; submit "
                                                    f"protein sequences (translate it first)")
        if len(residues) < limits.min_length:
            raise FastaError("sequence_too_short", f"sequence {_name(qid)} has {len(residues):,} residues; at least "
                                                   f"{limits.min_length:,} are needed")
        if len(residues) > limits.max_length:
            raise FastaError("sequence_too_long", f"sequence {_name(qid)} has {len(residues):,} residues; at most "
                                                  f"{limits.max_length:,} are accepted")
        out.append(f"{header}\n{seq}\n")
    return "".join(out), len(records)
