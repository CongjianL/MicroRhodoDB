#!/usr/bin/env python
"""Write the model of an IQ-TREE run as an EPA-ng model string that places sequences under that same model.

pipeline/v150/iqtree_to_raxml_model.py stays as it is (it made the strings behind the MR_RT_003 and MR_RT_004
placements). Compared with it, and checked by likelihood against IQ-TREE 2.3.6 with EPA-ng 0.3.8:

- frequencies are IQ-TREE's own (+FU). With +FC EPA-ng counts every gap as 1/20 of each amino acid, which flattens the
  base frequencies of a gappy alignment (MR_RT_005: Ala 0.081 instead of 0.106, 1,378 log units);
- free rates are written as CATEGORIES categories of equal weight, each rate repeated in proportion to its weight.
  EPA-ng reads the weights, uses them for the reference tree, and then places every query with equal weights;
- the invariant category of +I+R is written as +IU. The old script counted it as the first rate category and so dropped
  the last, fastest one.

For run1 of MR_RT_005 (-188410.4 in IQ-TREE) EPA-ng then gives -188413.8, against -189834.2 with the old string.

`check` places copies of reference tips and fails unless EPA-ng's likelihoods of the tree and of the copies match the
IQ-TREE likelihood: a copy of a tip adds next to nothing to it.

Usage: epa_model_v210.py model RUN.iqtree modelprotein.cpp                       -> prints the model string
       epa_model_v210.py check RUN.iqtree TREE REF_MSA MODEL_FILE [epa-ng]       -> exit 1 if they disagree
"""
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "v150"))

CATEGORIES = 40
TOLERANCE = 10.0  # log units; the errors described above are 44 to 1,400


def rate_categories(report):
    """(proportion of invariant sites, [(rate, weight)]) of the rate table in an .iqtree report."""
    table = report.split("Category  Relative_rate  Proportion")[1]
    rows = []
    for line in table.splitlines()[1:]:
        f = line.split()
        if len(f) != 3 or not f[0].isdigit():
            break
        rows.append((float(f[1]), float(f[2])))
    if abs(sum(w for _, w in rows) - 1) > 0.002:
        raise SystemExit(f"rate categories add up to {sum(w for _, w in rows):.4f}, not 1")
    return sum(w for r, w in rows if r == 0), [(r, w) for r, w in rows if r > 0]


def equal_weight(rows, n=CATEGORIES):
    """n rates of equal weight standing for weighted ones: the remainders go to the largest fractions, mean rate 1."""
    total = sum(w for _, w in rows)
    exact = [n * w / total for _, w in rows]
    count = [int(x) for x in exact]
    for i in sorted(range(len(rows)), key=lambda i: count[i] - exact[i])[:n - sum(count)]:
        count[i] += 1
    rates = [r for (r, _), c in zip(rows, count) for _ in range(c)]
    mean = sum(rates) / n
    return [r / mean for r in rates]


def model_string(report, cpp):
    model = (re.search(r"Best-fit model[^:]*: (\S+)", report) or re.search(r"Model of substitution: (\S+)", report))[1]
    base, *parts = model.split("+")
    if base.upper() == "Q.PFAM" and "F" not in parts:
        raise SystemExit("Q.pfam without +F needs the model's own frequencies, which this script does not read")
    if base.upper() == "Q.PFAM":
        from iqtree_to_raxml_model import qpfam
        out = "PROTGTR{" + "/".join(f"{x:.9f}" for x in qpfam(cpp)) + "}"
    elif base in ("LG", "WAG", "JTT"):
        out = base
    else:
        raise SystemExit(f"unsupported model {model}")
    known = re.compile(r"F|I|R\d+|G\d*")
    if not all(known.fullmatch(p) for p in parts) or ("I" in parts and not any(p[0] == "R" for p in parts)):
        raise SystemExit(f"unsupported model {model}")
    if "F" in parts:
        pi = re.findall(r"^\s*pi\(\w\) = ([\d.]+)", report, flags=re.M)
        if len(pi) != 20:
            raise SystemExit("no 20 amino-acid frequencies in the report")
        out += "+FU{" + "/".join(pi) + "}"
    for p in parts:
        if p[0] == "R":
            invariant, rows = rate_categories(report)
            if len(rows) != int(p[1:]) or bool(invariant) != ("I" in parts):
                raise SystemExit(f"the rate table does not fit {model}")
            rates = equal_weight(rows)
            n = len(rates)
            out += f"+R{n}{{" + "/".join(f"{r:.6f}" for r in rates) + "}{" + "/".join([f"{1 / n:.10g}"] * n) + "}"
            out += f"+IU{{{invariant:g}}}" if invariant else ""
        elif p[0] == "G":
            out += f"+G{p[1:] or 4}{{{re.search(r'Gamma shape alpha: ([0-9.]+)', report)[1]}}}"
    return out


def read_fasta(path):
    seqs, k = {}, None
    for line in open(path):
        if line.startswith(">"):
            k = line[1:].split()[0]
            seqs[k] = ""
        else:
            seqs[k] += line.strip().upper()
    return seqs


def check(report, tree, msa, model, epa="epa-ng"):
    """(IQ-TREE, EPA-ng reference tree, [EPA-ng tree plus a copy of a tip]) log-likelihoods. One thread: with four,
    EPA-ng 0.3.8 can crash on a larger tree (seen on MR_RT_004, 872 tips)."""
    want = float(re.search(r"Log-likelihood of the tree: (-[\d.]+)", report)[1])
    ref = read_fasta(msa)
    with tempfile.TemporaryDirectory() as td:
        with open(f"{td}/ref.faa", "w") as f:
            f.writelines(f">{k}\n{s}\n" for k, s in ref.items())
        with open(f"{td}/copies.faa", "w") as f:
            f.writelines(f">copy_{k}\n{ref[k]}\n" for k in sorted(ref)[:: max(1, len(ref) // 8)])
        log = subprocess.run([epa, "--verbose", "--no-pre-mask", "--ref-msa", f"{td}/ref.faa", "--tree", tree,
                              "--query", f"{td}/copies.faa", "--model", model, "--threads", "1", "--outdir", td,
                              "--redo"], capture_output=True, text=True, check=True).stdout
        got = float(re.search(r"Reference tree log-likelihood: (-[\d.]+)", log)[1])
        j = json.load(open(f"{td}/epa_result.jplace"))
    at = j["fields"].index("likelihood")
    return want, got, [max(r[at] for r in p["p"]) for p in j["placements"]]


def main():
    mode, report = sys.argv[1], open(sys.argv[2]).read()
    if mode == "model":
        print(model_string(report, sys.argv[3]))
        return
    want, got, copies = check(report, sys.argv[3], sys.argv[4], open(sys.argv[5]).read().strip(), *sys.argv[6:7])
    print(f"log-likelihood: IQ-TREE {want:.2f}; EPA-ng tree {got:.2f}; EPA-ng with a copied tip "
          f"{min(copies):.2f} to {max(copies):.2f} ({len(copies)} copies)")
    if any(abs(x - want) > TOLERANCE for x in (got, *copies)):
        raise SystemExit("EPA-ng does not use the model of the IQ-TREE run")


if __name__ == "__main__":
    main()
