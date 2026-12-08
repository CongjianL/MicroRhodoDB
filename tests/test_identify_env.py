"""Verify the pinned environment for the identification image and local conda installs."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

ENVS = Path(__file__).resolve().parents[1] / "workflow" / "envs"
LOCK = ENVS / "mrdb.lock.yml"
ENV = ENVS / "identify.yml"


def pins(path):
    """Read conda (`name=ver`) and pip (`name==ver`) package pins."""
    out = {}
    for line in path.read_text().splitlines():
        match = re.match(r"^\s+- ([A-Za-z0-9_.\-]+)(==|=)([^\s=#]+)\s*$", line)
        if match:
            out[match.group(1).lower()] = match.group(3)
    return out


def test_every_pin_in_the_identify_environment_equals_the_lock():
    lock, env = pins(LOCK), pins(ENV)
    assert env, "identify.yml pins nothing"
    assert {k: v for k, v in env.items() if lock.get(k) != v} == {}


@pytest.mark.skipif(os.environ.get("MRDB_IDENTIFY_ENV_SOLVE") != "1",
                    reason="set MRDB_IDENTIFY_ENV_SOLVE=1 (needs the network and micromamba)")
def test_the_identify_environment_resolves_on_linux_64_to_its_pins(tmp_path):
    mamba = shutil.which("micromamba")
    assert mamba, "micromamba not on PATH"
    result = subprocess.run(
        [mamba, "create", "--dry-run", "--json", "--yes", "-r", str(tmp_path), "-n", "solve",
         "--platform", "linux-64", "-f", str(ENV)],
        capture_output=True, text=True,
        # Keep the glibc target the same when solving from a different platform.
        env={**os.environ, "CONDA_OVERRIDE_GLIBC": "2.35"},
    )
    solved = json.loads(result.stdout)
    assert solved["success"], solved.get("solver_problems")
    linked = {package["name"]: package["version"] for package in solved["actions"]["LINK"]}
    conda = {name: version for name, version in pins(ENV).items() if name != "pyhmmer"}
    assert {name: linked.get(name) for name, version in conda.items() if linked.get(name) != version} == {}
