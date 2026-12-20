"""EPA-ng model strings must carry the model of the IQ-TREE run (pipeline/v210/epa_model_v210.py)."""
import importlib
import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "refpkg/MR_RT_003"
PI = "\n".join(f"  pi({a}) = 0.0500" for a in "ARNDCQEGHILKMFPSTWYV")
TABLE = """{model}
{pi}
 Category  Relative_rate  Proportion
  0         0              0.0200
  1         0.5            0.2300
  2         1.1800         0.7500

MAXIMUM LIKELIHOOD TREE
  3         9              0.9
"""


@pytest.fixture(scope="module")
def mod():
    sys.path.insert(0, str(ROOT / "pipeline/v210"))
    yield importlib.import_module("epa_model_v210")
    sys.path.remove(str(ROOT / "pipeline/v210"))


def numbers(string, tag):
    return [float(x) for x in re.search(re.escape(tag) + r"\{([^}]*)\}", string)[1].split("/")]


def test_invariant_category_is_not_a_free_rate(mod):
    report = TABLE.format(model="Best-fit model according to BIC: LG+F+I+R2", pi=PI)
    s = mod.model_string(report, None)
    rates = numbers(s, "+R40")
    assert s.startswith("LG+FU{0.0500/") and s.endswith("+IU{0.02}") and len(rates) == 40
    assert len(set(rates)) == 2 and min(rates) > 0                       # both rates, the fastest included
    assert rates.count(max(rates)) == 31 and abs(sum(rates) / 40 - 1) < 1e-5     # 0.75 / 0.98 of 40
    assert set(re.findall(r"\}\{([^}]*)\}", s)[0].split("/")) == {"0.025"}


def test_reports_that_do_not_fit_are_refused(mod):
    for model in ("LG+F+R2", "LG+F+I+R3", "LG+F+I+G4", "LG+FO+R2", "Q.pfam+I+R2"):
        with pytest.raises(SystemExit):
            mod.model_string(TABLE.format(model=f"Best-fit model according to BIC: {model}", pi=PI), None)
    with pytest.raises(SystemExit, match="add up"):
        mod.model_string(TABLE.format(model="Model of substitution: LG+I+R2", pi=PI).replace("0.7500", "0.5000"), None)


@pytest.mark.skipif(not shutil.which("epa-ng"), reason="needs epa-ng")
def test_likelihood_check_tells_the_strings_apart(mod):
    """The string behind the published placements fails the check; the same model written by this script passes it."""
    report = (PKG / "tree/run1.iqtree").read_text()
    tree, msa = (str(PKG / p) for p in ("placement_models/eval_Q_pfam_F_R9.treefile", "alignment/ref_for_placement.trim.faa"))
    old = (PKG / "placement_models/model_Q_pfam_F_R9.full.txt").read_text().strip()
    _, rates = mod.rate_categories(report)
    r = mod.equal_weight(rates)
    pi = re.findall(r"^\s*pi\(\w\) = ([\d.]+)", report, flags=re.M)
    new = old.split("+FC")[0] + "+FU{" + "/".join(pi) + "}+R40{" + "/".join(map(str, r)) + "}{" + "/".join(["0.025"] * 40) + "}"
    want, got, copies = mod.check(report, tree, msa, new)
    assert all(abs(x - want) < mod.TOLERANCE for x in (got, *copies))
    want, got, copies = mod.check(report, tree, msa, old)
    assert abs(got - want) > 1000 and abs(max(copies) - got) > 50


@pytest.mark.skipif(not shutil.which("epa-ng"), reason="needs epa-ng")
def test_the_model_behind_the_mr_rt_005_placements(mod):
    """The shipped string is the one of the shipped IQ-TREE report, and EPA-ng gives that run's likelihood with it."""
    place = ROOT / "refpkg/MR_RT_005/placement"
    report, string = ((place / f"model/Q_pfam_F_I_R8.{x}").read_text() for x in ("iqtree", "epa.txt"))
    _, rates = mod.rate_categories(report)
    assert numbers(string, "+R40") == pytest.approx(mod.equal_weight(rates), abs=1e-6)
    want, got, copies = mod.check(report, str(place / "model/Q_pfam_F_I_R8.treefile"), str(place / "ref.trim.faa"),
                                  string.strip())
    assert all(abs(x - want) < mod.TOLERANCE for x in (got, *copies))
