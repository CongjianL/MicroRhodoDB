"""Rhodopsin domains of a protein from its PF01036 / PF18761 domain hits.

HMMER reports one rhodopsin domain as several hits when a long internal loop interrupts it (for example TM1-4 and
TM5-7), and reports a protein with two rhodopsin domains in tandem as two hits that each cover the same part of the
model. Taking the single best-scoring hit (pipeline/v150/domain_trim.py) cuts the first kind short and drops the second
domain of the second kind. logical_domains() tells them apart:

- hits of one model are pieces of the same domain when they are collinear: each starts after the previous one in the
  sequence, with at most MAX_GAP residues between them, and continues forward along the model, overlapping it by at
  most HMM_OVERLAP_MAX match states;
- hits that cover the same model states again start a new domain (a tandem repeat), except that a PF18761 piece that
  reaches the retinal site may share up to PF18761_OVERLAP_MAX states with a piece that ends before it, within
  PF18761_SPAN_MAX residues (three Cymbomonas heliorhodopsins whose single domain HMMER lets overlap; curation
  decision V210-D4);
- where a PF01036 and a PF18761 domain cover the same residues, the one with the better single hit is kept (PF01036 on
  a tie), the rule by which the frozen scorer picks a protein's model (pipeline/v140/features_v140.py).

The primary domain is the best-scoring domain of the model whose best single hit is highest: the model the frozen
scorer detects with, so placement, motif and the report read a domain of the family the verdict is about. The call
domain (call_domain) is the domain a record's call is made from: the best domain of that model with a lysine at the
retinal site, or the primary domain when none has one (MRDB001935: domain 2, K603; curation decision V210-D3).

Hits are compared at the precision hmmsearch --domtblout prints (bits to 0.1, E-values to two significant digits), so
a release build reading domtblout and identification reading pyhmmer admit the same domains.

Pieces need DOM_SCORE_MIN bits (as the frozen hmm_cov union, pipeline/v140/features_v140.py), and a domain is kept only
when its best piece reaches DOMAIN_EVALUE, so a weak piece can extend a domain but never makes one on its own.

retinal_sites() reads the residue at the retinal Schiff-base site (match state 210 of PF01036, 230 of PF18761) of each
domain, so a lysine is found in whichever domain carries it. It aligns the piece that covers the site, with
SITE_FLANK residues each side: hmmalign follows one path per sequence and cannot bridge the loop that made HMMER
report a domain in pieces, so aligning a merged domain whole leaves its later piece unaligned and misses the site
(MRDB005068's K339, MRDB005189's K1488).

Release builds (pipeline/v210/) and identification run the same code: identification uses a byte-identical copy
(identify/src/mrdb_identify/frozen/, tests/test_identify_frozen.py).
"""
from dataclasses import dataclass, field
import os
import shutil
import subprocess
import tempfile

MODEL_LEN = {"PF01036": 224, "PF18761": 242}     # as pipeline/v140/features_v140.py
DOM_SCORE_MIN = 2.0       # bits a hit needs to be a piece of a domain
DOMAIN_EVALUE = 1e-3      # independent E-value the best piece of a domain needs
HMM_OVERLAP_MAX = 20      # match states two pieces of one domain may share
PF18761_OVERLAP_MAX = 64  # ... for a PF18761 piece reaching the retinal site after one that ends before it
PF18761_SPAN_MAX = 380    # residues such a PF18761 domain may span
MAX_GAP = 150             # residues between two pieces of one domain (largest seen in v2.0.1: 83)
SEQ_OVERLAP_MIN = 30      # residues a PF01036 and a PF18761 domain must share to be the same region
RETINAL_MATCH_STATE = {"PF01036": 210, "PF18761": 230}   # as pipeline/v140/features_v140.py
SITE_FLANK = 15           # residues each side of the piece retinal_sites() aligns (the placement flank)
SEARCH_SPACE = 5466       # fixed HMMER search space (tools/family_flag.py Z_FIXED, docs/adr/0001), so the domains of a
                          # protein do not depend on what it is searched with


@dataclass(frozen=True)
class Hit:
    """One HMMER domain hit (1-based, inclusive coordinates)."""
    model: str
    env_from: int
    env_to: int
    hmm_from: int
    hmm_to: int
    bits: float
    i_evalue: float


def hit(model, env_from, env_to, hmm_from, hmm_to, bits, i_evalue):
    """A Hit with bits and E-value at domtblout precision."""
    return Hit(model, int(env_from), int(env_to), int(hmm_from), int(hmm_to), round(float(bits), 1),
               float(f"{float(i_evalue):.1e}"))


@dataclass(frozen=True)
class Domain:
    """One rhodopsin domain: a hit, or collinear pieces of one domain merged."""
    model: str
    env_from: int
    env_to: int
    hmm_from: int
    hmm_to: int
    hmm_cov: float           # model match states covered by the pieces' alignments / model length
    bits: float              # summed score of the pieces
    i_evalue: float          # best piece
    pieces: tuple = field(default=(), compare=False)

    @property
    def n_pieces(self):
        return len(self.pieces)

    @property
    def length(self):
        return self.env_to - self.env_from + 1

    @property
    def best_piece_bits(self):
        return max((h.bits for h in self.pieces), default=self.bits)


def _merge(pieces):
    states = set()
    for h in pieces:
        states.update(range(h.hmm_from, h.hmm_to + 1))
    model = pieces[0].model
    return Domain(model=model, env_from=min(h.env_from for h in pieces), env_to=max(h.env_to for h in pieces),
                  hmm_from=min(h.hmm_from for h in pieces), hmm_to=max(h.hmm_to for h in pieces),
                  hmm_cov=round(len(states) / MODEL_LEN[model], 4), bits=round(sum(h.bits for h in pieces), 1),
                  i_evalue=min(h.i_evalue for h in pieces), pieces=tuple(pieces))


def _overlap_allowed(prev, nxt, start):
    """Model states `nxt` may share with `prev`: HMM_OVERLAP_MAX, or PF18761_OVERLAP_MAX when a PF18761 piece reaches
    the retinal site after one that ends before it, the domain then spans at most PF18761_SPAN_MAX residues and the
    later piece passes the domain E-value."""
    site = RETINAL_MATCH_STATE["PF18761"]
    if (nxt.model == "PF18761" and prev.hmm_to < site <= nxt.hmm_to and nxt.env_to - start + 1 <= PF18761_SPAN_MAX
            and nxt.i_evalue <= DOMAIN_EVALUE):
        return PF18761_OVERLAP_MAX
    return HMM_OVERLAP_MAX


def _collinear(prev, nxt, start=None):
    """Whether `nxt` continues `prev` (the last piece of a domain starting at residue `start`): later in the sequence
    and along the model, overlapping it by at most the allowed states, with at most MAX_GAP residues between them."""
    start = prev.env_from if start is None else start
    return (nxt.env_from > prev.env_from and nxt.env_to > prev.env_to and nxt.env_from - prev.env_to - 1 <= MAX_GAP
            and nxt.hmm_from >= prev.hmm_from and nxt.hmm_from > prev.hmm_to - _overlap_allowed(prev, nxt, start)
            and nxt.hmm_to > prev.hmm_to)


def model_domains(hits):
    """Domains of one model's hits."""
    groups = []
    for h in sorted((h for h in hits if h.bits >= DOM_SCORE_MIN), key=lambda h: (h.env_from, -h.env_to)):
        # a hit inside another hit's residues adds nothing; otherwise join the latest domain whose last piece this hit
        # continues, or start a domain
        if any(p.env_from <= h.env_from and h.env_to <= p.env_to for g in groups for p in g):
            continue
        for g in reversed(groups):
            if _collinear(g[-1], h, g[0].env_from):
                g.append(h)
                break
        else:
            groups.append([h])
    return [d for d in map(_merge, groups) if d.i_evalue <= DOMAIN_EVALUE]


def _shared(a, b):
    return min(a.env_to, b.env_to) - max(a.env_from, b.env_from) + 1


def _rank(d):
    """Order for resolving a region two models cover: best single hit, PF01036 on a tie, then summed score."""
    return (-d.best_piece_bits, d.model != "PF01036", -d.bits, d.env_from)


def logical_domains(hits):
    """The rhodopsin domains of one protein, in sequence order."""
    candidates = [d for model in MODEL_LEN for d in model_domains([h for h in hits if h.model == model])]
    kept = []
    for d in sorted(candidates, key=_rank):
        if all(_shared(d, k) < SEQ_OVERLAP_MIN or d.model == k.model for k in kept):
            kept.append(d)
    return sorted(kept, key=lambda d: d.env_from)


def primary_model(domains):
    """The model of the best single hit among `domains` (PF01036 on a tie), or None."""
    return min(domains, key=_rank).model if domains else None


def best_of(domains, model):
    """The best-scoring domain of `model` (the earlier one on a tie), or None."""
    return max((d for d in domains if d.model == model), key=lambda d: (d.bits, -d.env_from), default=None)


def primary(domains):
    """The best-scoring domain of the primary model, or None."""
    return best_of(domains, primary_model(domains))


def call_domain(domains, residues):
    """The domain a record's call is made from: the best-scoring domain of the primary model with a lysine at the
    retinal site, or the primary domain when none has one. `residues` gives each domain's retinal-site residue, in
    the order of `domains`."""
    model = primary_model(domains)
    intact = [d for d, residue in zip(domains, residues) if d.model == model and residue == "K"]
    return max(intact, key=lambda d: (d.bits, -d.env_from)) if intact else primary(domains)


def from_scan(doms, model):
    """Hits from one model's pyhmmer hit dict (pipeline/v140/features_v140.scan_domains, with 'i_evalue' added by
    identify/src/mrdb_identify/scoring.scan_domains)."""
    return [hit(model, d["env"][0], d["env"][1], d["ali_hmm"][0], d["ali_hmm"][1], d["score"], d["i_evalue"])
            for d in doms]


def model_name(name):
    """'PF01036.25' or 'Bac_rhodopsin'-style domtblout query accession/name -> 'PF01036'."""
    return name.split(".")[0]


def read_domtblout(path):
    """{target: [Hit]} from an hmmsearch --domtblout file."""
    out = {}
    with open(path) as f:
        for line in f:
            if line.startswith("#"):
                continue
            x = line.split()
            out.setdefault(x[0], []).append(hit(model_name(x[4]), x[19], x[20], x[15], x[16], x[13], x[12]))
    return out


def scan(fasta, hmms, threads=1, *, search_space=SEARCH_SPACE, hmmsearch="hmmsearch"):
    """{target: [Hit]} for every sequence in `fasta` with a hit to any of `hmms` (hmmsearch, all domains reported).
    E-values are for a fixed search space unless `search_space` is None (the number of sequences in `fasta`)."""
    search = [] if search_space is None else ["-Z", str(search_space), "--domZ", str(search_space)]
    hits = {}
    with tempfile.TemporaryDirectory() as tmp:
        table = os.path.join(tmp, "domains.tbl")
        for hmm in hmms:
            subprocess.run([hmmsearch, "--domtblout", table, "--cpu", str(threads), *search, str(hmm), str(fasta)],
                           check=True, stdout=subprocess.DEVNULL)
            for target, found in read_domtblout(table).items():
                hits.setdefault(target, []).extend(found)
    return hits


def segment(seq, domain, flank=0):
    """(residues of `domain` with `flank` residues each side, 1-based start of the segment in `seq`)."""
    start = max(1, domain.env_from - flank)
    return seq[start - 1:min(len(seq), domain.env_to + flank)], start


def site_piece(domain):
    """The piece of a domain whose model range is nearest the retinal match state (covering it if one does), the
    stronger on a tie; a domain without pieces is its own piece."""
    state = RETINAL_MATCH_STATE[domain.model]
    pieces = domain.pieces or (domain,)
    return min(pieces, key=lambda p: (max(p.hmm_from - state, state - p.hmm_to, 0), -p.bits, p.env_from))


def retinal_sites(seqs, domains, hmms, workdir):
    """{(acc, domain_index): (residue, position)} at the retinal match state of each domain, from hmmalign of the
    piece that covers it (site_piece) with SITE_FLANK residues each side. `domains` is {acc: [Domain]} (index 1-based,
    in list order), `hmms` is {model: path}; position is 1-based in the full sequence. (None, None) where the
    alignment leaves the state empty."""
    from features_v140 import run_hmmalign
    hmmer_bin = os.path.dirname(shutil.which("hmmalign") or "hmmalign")
    out = {}
    for model, hmm in hmms.items():
        segments = {f"{acc}#{i}": (acc, i, segment(seqs[acc], site_piece(d), SITE_FLANK))
                    for acc, ds in domains.items() for i, d in enumerate(ds, 1) if d.model == model}
        if not segments:
            continue
        aligned, ref = run_hmmalign(hmmer_bin, str(hmm), {k: part for k, (_, _, (part, _)) in segments.items()},
                                    str(workdir), f"retinal_{model}")
        column = [c for c, state in enumerate(ref) if state == "x"][RETINAL_MATCH_STATE[model] - 1]
        for key, (acc, i, (_, start)) in segments.items():
            residue = aligned[key][column]
            out[acc, i] = ((residue, start - 1 + sum(c.isalpha() for c in aligned[key][:column + 1]))
                           if residue.isalpha() and residue.isupper() else (None, None))
    return out
