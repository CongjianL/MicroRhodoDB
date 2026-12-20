"""Build the checksummed download archives from the frozen repository files: the v1.7.0 detection profiles, and the
reference packages of v1.7.0 (MR_RT_003) and v2.1.0 (MR_RT_005)."""
import argparse
import gzip
import hashlib
import io
import tarfile
from pathlib import Path


TAG = "v1.7.0"
REFERENCE_PACKAGES = (("MR_RT_003", "v1.7.0"), ("MR_RT_005", "v2.1.0"))
DETECTION_README = """# Detection HMMs and seed sequences (MicroRhodoDB v1.7.0)

PF01036.25.hmm and PF18761.8.hmm are the Pfam domain profiles used in detection.
The family_hmms directory contains family-specific HMMs and the FASTA sequences
used to build them. seeds.faa contains the protein sequences for the detection
similarity search. seed_meta.tsv describes those seeds.

To scan proteins with the profiles and build the seed database, use HMMER 3.4
and DIAMOND 2.1.10 from this directory:

    cat PF*.hmm family_hmms/*.hmm > detection.hmm
    hmmpress detection.hmm
    hmmscan detection.hmm queries.faa
    diamond makedb --in seeds.faa -d seeds

For identification, mrdb-identify needs the identification bundle. Install it
with `mrdb-identify fetch v1.7.0`. To check the files in this download, run
`sha256sum -c SHA256SUMS` from this directory.
"""


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def checked_files(root, prefix=""):
    files = {}
    for line in (root / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        name = name.removeprefix("./")
        if not name.startswith(prefix):
            continue
        data = (root / name).read_bytes()
        if sha256(data) != digest:
            raise ValueError(f"SHA-256 mismatch: {root / name}")
        files[name.removeprefix(prefix)] = data
    return files


def write_archive(out, top, files):
    members = {Path(top) / name: data for name, data in files.items()}
    for path in list(members):
        for parent in path.parents:
            if parent != Path("."):
                members[parent] = None
    archive = out / f"{top}.tar.gz"
    with io.BytesIO() as buffer:
        with tarfile.open(fileobj=buffer, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            for path in sorted(members, key=lambda p: p.as_posix()):
                data = members[path]
                # TarInfo defaults to zero mtime/uid/gid and empty uname/gname.
                info = tarfile.TarInfo(path.as_posix())
                if data is None:
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o755
                    tar.addfile(info)
                else:
                    info.mode, info.size = 0o644, len(data)
                    tar.addfile(info, io.BytesIO(data))
        with archive.open("wb") as stream, gzip.GzipFile(
            filename="", mode="wb", fileobj=stream, mtime=0, compresslevel=9
        ) as gz:
            gz.write(buffer.getbuffer())
    checksum = f"{sha256(archive.read_bytes())}  {archive.name}\n"
    (out / f"{archive.name}.sha256").write_text(checksum, encoding="ascii")
    return checksum


def build(repo, out):
    release = repo / "releases" / TAG
    scorer = release / "scorer"
    detection = checked_files(release, "scorer/")
    actual = {p.relative_to(scorer).as_posix() for p in scorer.rglob("*") if p.is_file()}
    if actual != set(detection):
        raise ValueError(f"scorer file list differs from SHA256SUMS: {sorted(actual ^ set(detection))}")
    detection["README.md"] = DETECTION_README.encode("utf-8")
    detection["SHA256SUMS"] = "".join(
        f"{sha256(data)}  {name}\n" for name, data in sorted(detection.items())
    ).encode("utf-8")
    out.mkdir(parents=True, exist_ok=True)
    print(write_archive(out, f"mrdb-detection-hmms_{TAG}", detection), end="")
    for tree, tag in REFERENCE_PACKAGES:
        refpkg = repo / "refpkg" / tree
        reference = checked_files(refpkg)
        reference["SHA256SUMS"] = (refpkg / "SHA256SUMS").read_bytes()
        print(write_archive(out, f"mrdb-refpkg-{tree}_{tag}", reference), end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--out", type=Path, default=Path("work/downloads"))
    args = parser.parse_args()
    build(args.repo, args.out)
