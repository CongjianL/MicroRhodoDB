"""The frozen scorer modules identification runs (identify/src/mrdb_identify/frozen/) are byte-identical copies of the
originals the release builds use, so an installed package scores exactly as the repository does. Change an original
and this test fails until the copy is updated (cp <original> identify/src/mrdb_identify/frozen/)."""
import ast
import os
import sys

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(REPO, "identify", "src"))
FROZEN = os.path.join(REPO, "identify", "src", "mrdb_identify", "frozen")
ORIGINALS = {
    "score_v150.py": "pipeline/v150/score_v150.py",
    "placement_assign.py": "pipeline/v150/placement_assign.py",
    "domain_trim.py": "pipeline/v150/domain_trim.py",
    "apply_clipkit_mask.py": "pipeline/v150/apply_clipkit_mask.py",
    "features_v140.py": "pipeline/v140/features_v140.py",
    "scorer_v140.py": "pipeline/v140/scorer_v140.py",
    "family_flag.py": "tools/family_flag.py",
    "helixc_motif.py": "tools/helixc_motif.py",
    "rhodopsin_domains.py": "tools/rhodopsin_domains.py",
}


def read(p):
    with open(p, "rb") as f:
        return f.read()


def test_every_frozen_module_is_a_byte_identical_copy_of_its_original():
    differ = [n for n, o in ORIGINALS.items() if read(os.path.join(FROZEN, n)) != read(os.path.join(REPO, o))]
    assert differ == [], f"update the copies: {differ}"


def test_the_frozen_directory_holds_exactly_these_copies():
    assert sorted(f for f in os.listdir(FROZEN) if f.endswith(".py")) == sorted(ORIGINALS)


def test_every_local_import_of_a_frozen_module_is_itself_frozen():
    """A frozen module that imports a repository module which is not copied would work in the checkout only."""
    local = {os.path.splitext(os.path.basename(p))[0] for p in ORIGINALS.values()}
    repo_modules = {os.path.splitext(f)[0] for d in ("pipeline/v150", "pipeline/v140", "tools")
                    for f in os.listdir(os.path.join(REPO, d)) if f.endswith(".py")}
    missing = set()
    for n in ORIGINALS:
        for node in ast.walk(ast.parse(read(os.path.join(FROZEN, n)))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module] if isinstance(node, ast.ImportFrom) and node.module else []
            missing |= {m.split(".")[0] for m in names if m.split(".")[0] in repo_modules - local}
    assert missing == set()


def test_the_bundle_lists_the_family_hmms_family_flag_reads():
    from mrdb_identify.bundle import FAMILIES
    tree = ast.parse(read(os.path.join(FROZEN, "family_flag.py")))
    (value,) = [n.value for n in tree.body if isinstance(n, ast.Assign) and
                any(getattr(t, "id", None) == "FAMILIES" for t in n.targets)]
    assert tuple(ast.literal_eval(value)) == FAMILIES
