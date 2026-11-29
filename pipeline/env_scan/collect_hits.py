#!/usr/bin/env python3
"""Collect the GTDB/MGnify hmmsearch prefilter output into one hit table and a FASTA for the frozen scorer.

Per protein: best full-sequence bit score and E-value for each of the 7 profiles, HMM coverage of the best
PF01036/PF18761 domain, and a prefilter class:
  pfam_typeI   PF01036 full-sequence score >= GA 24.6 and above the PF18761 score
  pfam_helio   PF18761 score >= GA 26.7 and above the PF01036 score
  family_only  no Pfam hit at GA, but a family HMM with E <= 1e-10 (the scorer's family-flag E-value); for the
               bestrhodopsin model the best domain must also cover >= 50 positions of its rhodopsin part
               (HMM 133-750: PF01036 aligns to 133-366 and 523-750 in all 4 seeds; 760-1206 is the bestrophin
               domain, which alone matches ordinary bestrophins)
  weak         everything else (kept in the table, not passed on)
Sequences are deduplicated on the SHA-256 of the upper-cased sequence without '*', the same normalisation as
`redundancy.exact_nr`, and matched against the release FASTA so records already in MicroRhodoDB are marked.

Usage: collect_hits.py <scan_dir with gtdb/ and mgnify/> <release sequences FASTA> <out_dir>
Writes: hits.tsv (one row per protein), unique_seqs.tsv (one row per sequence), scorer_input.faa
(unique pfam_typeI/pfam_helio/family_only sequences not in the release, named by sequence hash prefix).
"""
import collections
import glob
import hashlib
import os
import sys

GA = {"Bac_rhodopsin": 24.6, "Heliorhodopsin": 26.7}
FAMILY_E = 1e-10
BESTRHODOPSIN_RHODOPSIN_PART = (133, 750)   # HMM positions; see the docstring
MIN_OVERLAP = 50
MODELS = ["Bac_rhodopsin", "Heliorhodopsin", "bestrhodopsin.aln", "MerMAID.aln", "schizorhodopsin.aln",
          "viral_rhodopsin.aln", "xenorhodopsin.aln"]


def read_fasta(path):
    name, seq = None, []
    with open(path) as f:
        for line in f:
            if line.startswith(">"):
                if name is not None:
                    yield name, "".join(seq)
                name, seq = line[1:].split()[0], []
            else:
                seq.append(line.strip())
    if name is not None:
        yield name, "".join(seq)


def seq_hash(s):
    return hashlib.sha256(s.upper().replace("*", "").encode()).hexdigest()


def genome_of(source, protein):
    if source == "gtdb":                       # RS_GCF_000016525.1|NC_009515.1_1
        return protein.split("|")[0]
    return protein.rsplit("_", 1)[0]           # MGYG000000001_00001


def parse_domtbl(path):
    """Per (protein, model): full-sequence E/score and the best domain's HMM coverage."""
    best = {}
    with open(path) as f:
        for line in f:
            if line.startswith("#"):
                continue
            c = line.split()
            prot, qlen_model, model = c[0], int(c[5]), c[3]
            full_e, full_sc, dom_sc = float(c[6]), float(c[7]), float(c[13])
            hmm_from, hmm_to = int(c[15]), int(c[16])
            k = (prot, model)
            cov = (hmm_to - hmm_from + 1) / qlen_model
            if k not in best or dom_sc > best[k][2]:
                best[k] = (full_e, full_sc, dom_sc, round(cov, 3), hmm_from, hmm_to)
    return best


def family_support(r):
    """True if a family HMM (not PF01036/PF18761) supports a rhodopsin domain at E <= FAMILY_E."""
    for m in MODELS[2:]:
        if m not in r or r[m][0] > FAMILY_E:
            continue
        if m == "bestrhodopsin.aln":
            lo, hi = BESTRHODOPSIN_RHODOPSIN_PART
            if min(hi, r[m][5]) - max(lo, r[m][4]) + 1 < MIN_OVERLAP:
                continue
        return True
    return False


def main():
    scan, release_fa, out = sys.argv[1:4]
    os.makedirs(out, exist_ok=True)
    release = {seq_hash(s): n for n, s in read_fasta(release_fa)}

    rows, seqs = {}, {}
    sources = [("gtdb", f) for f in sorted(glob.glob(f"{scan}/gtdb/chunk_*.domtbl"))] + \
              [("mgnify", f) for f in sorted(glob.glob(f"{scan}/mgnify/*.domtbl"))]
    if not sources:
        sys.exit(f"no .domtbl files under {scan}/gtdb or {scan}/mgnify")
    for src, dom in sources:
        unit = os.path.basename(dom)[: -len(".domtbl")]
        for (prot, model), v in parse_domtbl(dom).items():
            r = rows.setdefault(prot, {"protein": prot, "source": src, "unit": unit,
                                       "genome": genome_of(src, prot)})
            r[model] = v
        for n, s in read_fasta(dom[: -len(".domtbl")] + ".hits.faa"):
            seqs[n] = s

    missing = set(rows) - set(seqs)
    if missing:
        sys.exit(f"{len(missing)} hit proteins have no sequence, e.g. {sorted(missing)[:3]}")

    by_hash = collections.defaultdict(list)
    with open(f"{out}/hits.tsv", "w") as o:
        cols = ["protein", "source", "unit", "genome", "length", "seq_sha256", "in_release_as", "prefilter_class"]
        for m in MODELS:
            cols += [f"{m}_evalue", f"{m}_score", f"{m}_hmm_cov"]
        o.write("\t".join(cols) + "\n")
        for prot in sorted(rows):
            r, s = rows[prot], seqs[prot]
            h = seq_hash(s)
            sc = {m: (r[m][1] if m in r else float("-inf")) for m in MODELS}
            if sc["Bac_rhodopsin"] >= GA["Bac_rhodopsin"] and sc["Bac_rhodopsin"] > sc["Heliorhodopsin"]:
                cls = "pfam_typeI"
            elif sc["Heliorhodopsin"] >= GA["Heliorhodopsin"] and sc["Heliorhodopsin"] >= sc["Bac_rhodopsin"]:
                cls = "pfam_helio"
            elif family_support(r):
                cls = "family_only"
            else:
                cls = "weak"
            by_hash[h].append((prot, cls))
            vals = [prot, r["source"], r["unit"], r["genome"], str(len(s.replace("*", ""))), h,
                    release.get(h, ""), cls]
            for m in MODELS:
                vals += [f"{r[m][0]:.3g}", f"{r[m][1]:.1f}", str(r[m][3])] if m in r else ["", "", ""]
            o.write("\t".join(vals) + "\n")

    n_out = 0
    with open(f"{out}/unique_seqs.tsv", "w") as u, open(f"{out}/scorer_input.faa", "w") as fa:
        u.write("seq_sha256\tseq_id\tn_proteins\tprefilter_class\tin_release_as\trepresentative_protein\n")
        for h, members in sorted(by_hash.items()):
            classes = {c for _, c in members}
            cls = next(c for c in ("pfam_typeI", "pfam_helio", "family_only", "weak") if c in classes)
            rep = sorted(p for p, c in members if c == cls)[0]
            sid = f"ENV_{h[:16]}"
            u.write(f"{h}\t{sid}\t{len(members)}\t{cls}\t{release.get(h, '')}\t{rep}\n")
            if cls != "weak" and h not in release:
                fa.write(f">{sid} {rep}\n{seqs[rep].replace('*', '')}\n")
                n_out += 1

    cnt = collections.Counter((rows[p]["source"], c) for h in by_hash for p, c in by_hash[h])
    print(f"{len(rows)} hit proteins, {len(by_hash)} unique sequences, {n_out} sent to the scorer")
    for (src, c), n in sorted(cnt.items()):
        print(f"  {src:7s} {c:12s} {n}")


if __name__ == "__main__":
    main()
