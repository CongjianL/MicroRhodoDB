"""Seams A-C of identification on Colab (notebooks/mrdb_identify_colab.ipynb).

A. The notebook file: the privacy notice comes before any code, it installs the tagged package version (never main),
   it stores no outputs, and its mrdb-identify command line is accepted by the CLI's own parser.
B. workflow/envs/identify.yml, the small environment the notebook installs: every pin equals the pin in
   workflow/envs/mrdb.lock.yml, and it provides every package identification imports and every tool it runs.
C. Opt-in (MRDB_IDENTIFY_ENV_SOLVE=1, needs the network and micromamba): identify.yml resolves on linux-64, Colab's
   platform, to exactly its pins, and pyhmmer has a CPython 3.11 manylinux wheel.

D, run on Colab once after tagging, is a manual release check in MAINTENANCE.md. Terms: GLOSSARY.md.
"""
import ast
import os
import re
import shlex
import sys

import pytest

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LOCK = os.path.join(REPO, "workflow", "envs", "mrdb.lock.yml")
ENV = os.path.join(REPO, "workflow", "envs", "identify.yml")


def read(path):
    with open(path) as f:
        return f.read()


def pins(path):
    """{package: version} for conda (`  - name=ver`) and pip (`      - name==ver`) lines."""
    out = {}
    for line in read(path).splitlines():
        m = re.match(r"^\s+- ([A-Za-z0-9_.\-]+)(==|=)([^\s=#]+)\s*$", line)
        if m:
            out[m.group(1).lower()] = m.group(3)
    return out


# --- B. the environment -------------------------------------------------------------------------------------------

def test_every_pin_in_the_identify_environment_equals_the_lock():
    lock, env = pins(LOCK), pins(ENV)
    assert env, "identify.yml pins nothing"
    assert {k: v for k, v in env.items() if lock.get(k) != v} == {}


# Conda package that provides each third-party top-level import, and the package of each tool run.py calls.
PROVIDES = {"numpy": "numpy", "pandas": "pandas", "scipy": "scipy", "Bio": "biopython", "ete3": "ete3",
            "pyhmmer": "pyhmmer"}
TOOLS = {"hmmalign": "hmmer", "diamond": "diamond", "mafft": "mafft", "epa-ng": "epa-ng"}
LOCAL = [os.path.join(REPO, d) for d in ("src", "pipeline/v150", "pipeline/v140", "tools")]
RUN = os.path.join(REPO, "src", "microrhododb", "identify", "run.py")


def _local(name, here):
    """Path of a repository module, or None for the standard library and third-party packages."""
    if name.startswith("."):
        base = os.path.dirname(here)
        name = name.lstrip(".")
        cands = [os.path.join(base, *name.split(".")) + ".py", os.path.join(base, name, "__init__.py")] if name else []
    else:
        cands = [os.path.join(d, *name.split(".")) + ".py" for d in LOCAL]
        cands += [os.path.join(d, *name.split("."), "__init__.py") for d in LOCAL]
    return next((c for c in cands if os.path.exists(c)), None)


def imported_packages():
    """Third-party top-level names imported by identification: the microrhododb package, the modules it imports
    (transitively) and the scripts run.py runs, found by reading their source."""
    run_src = read(RUN)
    pkg = os.path.join(REPO, "src", "microrhododb")
    todo = [os.path.join(pkg, f) for f in os.listdir(pkg) if f.endswith(".py")]
    todo += [os.path.join(pkg, "identify", f) for f in os.listdir(os.path.join(pkg, "identify")) if f.endswith(".py")]
    todo += [p for s in re.findall(r'"([a-z_0-9]+\.py)"', run_src) for p in [_local(s[:-3], RUN)] if p]
    seen, third = set(), set()
    while todo:
        f = os.path.abspath(todo.pop())
        if f in seen:
            continue
        seen.add(f)
        for node in ast.walk(ast.parse(read(f))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mod = "." * node.level + (node.module or "")
                names = [mod] if node.module else [mod + a.name for a in node.names]
            for n in names:
                p = _local(n, f)
                if p:
                    todo.append(p)
                elif not n.startswith(".") and n.split(".")[0] not in sys.stdlib_module_names:
                    third.add(n.split(".")[0])
    return third


def test_the_identify_environment_provides_every_import_and_tool():
    env = pins(ENV)
    third = imported_packages()
    assert {"numpy", "pandas", "pyhmmer"} <= third          # the walk reaches the frozen scorer
    assert sorted(third - set(PROVIDES)) == [], "an import with no known conda package: add it to PROVIDES"
    assert sorted(PROVIDES[m] for m in third if PROVIDES[m] not in env) == []
    assert sorted(p for t, p in TOOLS.items() if p not in env) == []


# --- A. the notebook ----------------------------------------------------------------------------------------------

NOTEBOOK = os.path.join(REPO, "notebooks", "mrdb_identify_colab.ipynb")


def notebook():
    import nbformat
    nb = nbformat.read(NOTEBOOK, as_version=4)
    nbformat.validate(nb)
    return nb


def package_version():
    m = re.search(r'^version\s*=\s*"([^"]+)"', read(os.path.join(REPO, "pyproject.toml")), re.M)
    return m.group(1)


def test_the_privacy_notice_comes_before_any_code():
    first = notebook().cells[0]
    assert first.cell_type == "markdown"
    text = first.source.lower()
    assert "privacy" in text and "google" in text and "unpublished" in text


def test_it_installs_the_tagged_package_version_never_main():
    src = "\n".join(c.source for c in notebook().cells)
    assert re.findall(r'^MRDB_TAG = "([^"]+)"$', src, re.M) == [f"v{package_version()}"]
    assert re.search(r"--branch \"?\$?\{?MRDB_TAG", src), "the clone must check out MRDB_TAG"
    assert re.findall(r"\bmain\b|\bmaster\b|\bHEAD\b", src) == []
    assert re.findall(r"micromamba/linux-64/latest|/latest/", src) == [], "micromamba must be pinned too"


def test_it_stores_no_outputs():
    code = [c for c in notebook().cells if c.cell_type == "code"]
    assert code
    assert [(c.execution_count, len(c.outputs)) for c in code if c.execution_count or c.outputs] == []


def test_its_command_line_is_accepted_by_mrdb_identify():
    sys.path.insert(0, os.path.join(REPO, "src"))
    from microrhododb.identify.cli import build_parser
    src = "\n".join(c.source for c in notebook().cells if c.cell_type == "code")
    calls = re.findall(r"-m microrhododb\.identify ([^\"']*)[\"']", src)
    assert len(calls) == 1
    a = build_parser().parse_args(shlex.split(calls[0]))
    assert (a.query, a.out, a.json) == ("queries.faa", "verdicts.tsv", "verdicts.json")
    assert 'open("queries.faa", "w")' in src             # the sequences cell writes the file the command reads
    assert [f for f in ("verdicts.tsv", "verdicts.json") if f'files.download("{f}")' not in src] == []


# --- C. opt-in: the environment resolves on Colab's platform ------------------------------------------------------

SOLVE = os.environ.get("MRDB_IDENTIFY_ENV_SOLVE") == "1"
COLAB_GLIBC = "2.35"    # Colab runs Ubuntu 22.04; the solver cannot detect the C library of another platform


@pytest.mark.skipif(not SOLVE, reason="set MRDB_IDENTIFY_ENV_SOLVE=1 (needs the network and micromamba)")
def test_the_identify_environment_resolves_on_linux_64_to_its_pins(tmp_path):
    import json
    import shutil
    import subprocess
    mamba = shutil.which("micromamba")
    assert mamba, "micromamba not on PATH"
    r = subprocess.run([mamba, "create", "--dry-run", "--json", "--yes", "-r", str(tmp_path), "-n", "solve",
                        "--platform", "linux-64", "-f", ENV], capture_output=True, text=True,
                       env={**os.environ, "CONDA_OVERRIDE_GLIBC": COLAB_GLIBC})
    d = json.loads(r.stdout)
    assert d["success"], d.get("solver_problems")
    linked = {x["name"]: x["version"] for x in d["actions"]["LINK"]}
    conda = {k: v for k, v in pins(ENV).items() if k != "pyhmmer"}
    assert {k: linked.get(k) for k, v in conda.items() if linked.get(k) != v} == {}


@pytest.mark.skipif(not SOLVE, reason="set MRDB_IDENTIFY_ENV_SOLVE=1 (needs the network)")
def test_pyhmmer_has_a_cpython_3_11_linux_wheel():
    import json
    import urllib.request
    v = pins(ENV)["pyhmmer"]
    with urllib.request.urlopen(f"https://pypi.org/pypi/pyhmmer/{v}/json", timeout=60) as r:
        files = [u["filename"] for u in json.load(r)["urls"]]
    assert [f for f in files if "cp311" in f and "manylinux" in f and "x86_64" in f]


def test_the_readme_and_the_identify_page_open_the_notebook_at_the_tag():
    want = f"https://colab.research.google.com/github/CongjianL/MicroRhodoDB/blob/v{package_version()}/notebooks/" \
           "mrdb_identify_colab.ipynb"
    for f in ("README.md", "web/src/pages/IdentifyPage.tsx"):
        links = re.findall(r"https://colab\.research\.google\.com/[^\s\"')\]>]+", read(os.path.join(REPO, f)))
        assert links and set(links) == {want}, f
