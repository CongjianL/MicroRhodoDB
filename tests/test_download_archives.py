"""Rebuild the two downloads and compare them with the frozen files and published pins."""
import gzip
import hashlib
import io
import re
import tarfile
import zlib
from pathlib import Path

import pytest

from tools.build_download_archives import build


ROOT = Path(__file__).resolve().parents[1]
TAG = "v1.7.0"
RELEASE = ROOT / "releases" / TAG
REFERENCE = ROOT / "refpkg/MR_RT_003"
NAMES = [f"mrdb-detection-hmms_{TAG}", f"mrdb-refpkg-MR_RT_003_{TAG}"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sums(text):
    return {name.removeprefix("./"): sha for sha, name in (line.split(maxsplit=1) for line in text.splitlines())}


def pins(name):
    match = re.search(rf"^\| `{re.escape(name)}\.tar\.gz` \| (\d+) \| `([0-9a-f]{{64}})` \| `([0-9a-f]{{64}})` \|$",
                      (ROOT / "BINARIES.md").read_text(), re.M)
    assert match, name
    size, compressed, stream = match.groups()
    return int(size), compressed, stream


@pytest.fixture(scope="module")
def downloads(tmp_path_factory):
    out = tmp_path_factory.mktemp("downloads")
    build(ROOT, out)
    return out


@pytest.mark.parametrize("name", NAMES)
def test_archive_contents(downloads, name):
    archive = downloads / f"{name}.tar.gz"
    data = archive.read_bytes()
    assert (downloads / f"{archive.name}.sha256").read_text() == f"{digest(data)}  {archive.name}\n"
    assert digest(gzip.decompress(data)) == pins(name)[2]
    with tarfile.open(archive) as tar:
        members = tar.getmembers()
        assert tar.getnames() == sorted(tar.getnames())
        for member in members:
            assert member.name == name or member.name.startswith(name + "/")
            assert (member.mtime, member.uid, member.gid, member.uname, member.gname) == (0, 0, 0, "", "")
            assert member.mode == (0o755 if member.isdir() else 0o644)
        files = {m.name.removeprefix(name + "/"): tar.extractfile(m).read() for m in members if m.isfile()}
    manifest = files.pop("SHA256SUMS")
    actual = {path: digest(content) for path, content in files.items()}
    assert actual == sums(manifest.decode())
    if name == NAMES[0]:
        actual.pop("README.md")
        assert actual == {p.removeprefix("scorer/"): h for p, h in sums((RELEASE / "SHA256SUMS").read_text()).items()
                          if p.startswith("scorer/")}
    else:
        assert manifest == (REFERENCE / "SHA256SUMS").read_bytes()


@pytest.mark.parametrize("name", NAMES)
def test_compressed_archive_pin(downloads, name):
    data = (downloads / f"{name}.tar.gz").read_bytes()
    size, compressed, stream = pins(name)
    raw = gzip.decompress(data)
    assert digest(raw) == stream
    canonical = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=canonical, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(raw)
    assert canonical.getvalue() == data
    if digest(canonical.getvalue()) != compressed:
        pytest.skip(f"Local zlib {zlib.ZLIB_RUNTIME_VERSION} encodes the verified tar stream differently")
    assert len(data) == size and digest(data) == compressed
