"""Check the download formats, reproducibility and release pins."""
import csv
import gzip
import hashlib
import io
import os
import re
import subprocess
import tarfile
import zlib
from collections import Counter
from pathlib import Path

import pytest

from tools.build_download_archives import build
from tools.build_discovery_downloads import EXPERIMENTAL, FETCH, INDEX, METADATA, build_experimental, build_tables


ROOT = Path(__file__).resolve().parents[1]
TAG = "v1.7.0"
RELEASE = ROOT / "releases" / TAG
NAMES = [f"mrdb-detection-hmms_{TAG}", f"mrdb-refpkg-MR_RT_003_{TAG}", "mrdb-refpkg-MR_RT_005_v2.1.0"]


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
        assert manifest == (ROOT / "refpkg" / name.split("-")[2][:9] / "SHA256SUMS").read_bytes()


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


@pytest.fixture(scope="module")
def discovery(tmp_path_factory):
    db = Path(os.environ.get("MRDB_DB", RELEASE / "db" / "microrhododb_v1.7.0.sqlite"))
    if not db.is_file():
        pytest.skip("v1.7.0 release DB unavailable; set MRDB_DB")
    out = tmp_path_factory.mktemp("discovery")
    pdb_ids = build_tables(ROOT, db, out)
    return db, out, pdb_ids


def read_tsv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        return reader.fieldnames, list(reader)


def check_asset(out, name):
    data = (out / name).read_bytes()
    sha = digest(data)
    assert (out / f"{name}.sha256").read_text() == f"{sha}  {name}\n"
    assert f"| `{name}` | {len(data)} | `{sha}` |" in (ROOT / "BINARIES.md").read_text()
    return data


def test_record_metadata(discovery):
    _, out, _ = discovery
    fields, rows = read_tsv(out / METADATA)
    assert fields == (
        "mrdb_acc source_acc protein_name organism organism_id tax_domain gtdb_taxonomy lineage length "
        "membership_status evidence_level func_class function_basis helixC_motif motif_class retinal_site_residue "
        "clade_id clade_name subclade_id is_engineered wild_type_acc pdb_ids rep_pdb_id rep_resolution_A "
        "afdb_model_id afdb_global_plddt"
    ).split()
    assert len({row["source_acc"] for row in rows}) == len(rows) == 5466
    assert rows == sorted(rows, key=lambda row: (row["mrdb_acc"], row["source_acc"]))
    for row in rows:
        ids = row["pdb_ids"].split(";")
        assert ids == sorted(set(ids))
    assert any(row["pdb_ids"] == row["rep_resolution_A"] == row["afdb_model_id"] == "" for row in rows)


def test_structure_index(discovery):
    _, out, pdb_ids = discovery
    fields, rows = read_tsv(out / INDEX)
    assert fields == (
        "mrdb_acc source_acc structure_type structure_id method resolution_A has_retinal ligands year mean_plddt url"
    ).split()
    keys = [tuple(row[field] for field in fields[:4]) for row in rows]
    assert keys == sorted(set(keys))
    assert Counter(row["structure_type"] for row in rows) == {"experimental": 472, "alphafold": 4397, "predicted": 2}
    assert len(pdb_ids) == 438
    for row in rows:
        if row["structure_type"] == "experimental":
            assert row["url"] == f"https://www.rcsb.org/structure/{row['structure_id']}"
        elif row["structure_type"] == "alphafold":
            assert row["url"].startswith(f"https://alphafold.ebi.ac.uk/files/{row['structure_id']}-model_")
        else:
            assert row["url"].endswith(f"/structures/{row['structure_id']}.pdb")


def test_discovery_rebuild(discovery, tmp_path):
    db, out, _ = discovery
    build_tables(ROOT, db, tmp_path)
    for name in (METADATA, INDEX, FETCH):
        assert check_asset(out, name) == (tmp_path / name).read_bytes()
        sidecar = f"{name}.sha256"
        assert (out / sidecar).read_bytes() == (tmp_path / sidecar).read_bytes()


def test_experimental_archive(discovery, tmp_path):
    _, out, pdb_ids = discovery
    cache = ROOT / "work/downloads/rcsb"
    if not cache.is_dir():
        pytest.skip("RCSB cache unavailable")
    name = f"{EXPERIMENTAL}.tar.gz"
    (tmp_path / INDEX).write_bytes((out / INDEX).read_bytes())
    build_experimental(out, cache, pdb_ids)
    build_experimental(tmp_path, cache, pdb_ids)
    data = check_asset(out, name)
    assert data[4:8] == bytes(4)  # gzip mtime
    assert data == (tmp_path / name).read_bytes()
    assert (out / f"{name}.sha256").read_bytes() == (tmp_path / f"{name}.sha256").read_bytes()
    with tarfile.open(out / name) as archive:
        assert archive.getnames() == sorted(archive.getnames())
        assert {m.name for m in archive if m.isfile()} == {
            f"{EXPERIMENTAL}/{INDEX}", f"{EXPERIMENTAL}/README.md",
            *(f"{EXPERIMENTAL}/structures/{pdb_id}.cif.gz" for pdb_id in pdb_ids),
        }
        for m in archive.getmembers():
            assert (m.mtime, m.uid, m.gid, m.uname, m.gname) == (0, 0, 0, "", "")
        assert archive.extractfile(f"{EXPERIMENTAL}/{INDEX}").read() == (out / INDEX).read_bytes()
        readme = archive.extractfile(f"{EXPERIMENTAL}/README.md").read().decode()
        assert "CC0 1.0" in readme and (cache / "fetched-date.txt").read_text().strip() in readme
        for pdb_id in pdb_ids:
            file = f"{pdb_id}.cif.gz"
            assert archive.extractfile(f"{EXPERIMENTAL}/structures/{file}").read() == (cache / file).read_bytes()


def test_fetch_script_selects_alphafold_downloads(discovery, tmp_path):
    _, out, _ = discovery
    fields, rows = read_tsv(out / INDEX)
    samples = {row["structure_type"]: row for row in rows}
    index = tmp_path / "sample.tsv"
    with index.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(samples.values())

    curl = tmp_path / "curl"
    curl.write_text('''#!/bin/sh
while [ "$#" -gt 1 ]; do
    if [ "$1" = --output ]; then output=$2; shift; fi
    shift
done
printf '%s\\n' "$1" > "$output"
''')
    curl.chmod(0o755)
    models = tmp_path / "my models"
    result = subprocess.run(["sh", out / FETCH, index, models], check=True, capture_output=True, text=True,
                            env={**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"})
    assert "AlphaFold Protein Structure Database" in result.stdout and "CC BY 4.0" in result.stdout
    url = samples["alphafold"]["url"]
    model, = models.iterdir()
    assert model.name == url.rsplit("/", 1)[1] and model.read_text() == url + "\n"


def test_fetch_script_keeps_going_after_a_failed_download_and_reports_it(discovery, tmp_path):
    _, out, _ = discovery
    fields, rows = read_tsv(out / INDEX)
    alphafold = [row for row in rows if row["structure_type"] == "alphafold"][:3]
    index = tmp_path / "sample.tsv"
    with index.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(alphafold)
    bad = alphafold[0]["url"]
    curl = tmp_path / "curl"
    curl.write_text("#!/bin/sh\n"
                    "for a; do url=$a; done\n"
                    "while [ \"$#\" -gt 1 ]; do\n"
                    "    if [ \"$1\" = --output ]; then output=$2; shift; fi\n"
                    "    shift\n"
                    "done\n"
                    f"[ \"$url\" = \"{bad}\" ] && exit 22\n"
                    "printf '%s\\n' \"$url\" > \"$output\"\n")
    curl.chmod(0o755)
    models = tmp_path / "models"
    result = subprocess.run(["sh", out / FETCH, index, models], capture_output=True, text=True,
                            env={**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"})
    assert result.returncode == 1 and "1 model(s) could not be downloaded" in result.stderr
    assert sorted(m.name for m in models.iterdir()) == sorted(r["url"].rsplit("/", 1)[1] for r in alphafold[1:])
