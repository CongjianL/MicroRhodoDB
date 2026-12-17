#!/usr/bin/env python
"""Pack a Parquet export directory into one reproducible .tar.gz release asset.

The archive holds `parquet/<name>` for every *.parquet file and MANIFEST.tsv, in file name order, with zero
timestamps, uid/gid 0 and mode 0644, gzip level 9 and no stored file name, so the same export always gives the
same SHA-256. Every member is read back and compared with its source.

    python tools/pack_parquet_archive.py work/v200_rebuild/parquet work/v200_rebuild/microrhododb_v2.0.1_parquet.tar.gz
"""
import argparse
import gzip
import hashlib
import tarfile
from pathlib import Path


def pack(src: Path, out: Path) -> str:
    files = sorted(f for f in src.iterdir() if f.is_file() and (f.suffix == ".parquet" or f.name == "MANIFEST.tsv"))
    if not any(f.name == "MANIFEST.tsv" for f in files):
        raise SystemExit(f"{src}: MANIFEST.tsv missing")
    with out.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=9) as gz, \
            tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for f in files:
            info = tarfile.TarInfo(f"parquet/{f.name}")
            info.size, info.mtime, info.mode, info.uid, info.gid = f.stat().st_size, 0, 0o644, 0, 0
            with f.open("rb") as fp:
                tar.addfile(info, fp)
    with tarfile.open(out) as t:
        names = [m.name for m in t.getmembers()]
        if names != [f"parquet/{f.name}" for f in files]:
            raise SystemExit("archive member list differs from the export")
        for m in t.getmembers():
            if t.extractfile(m).read() != (src / Path(m.name).name).read_bytes():
                raise SystemExit(f"{m.name}: archive content differs from the export")
    return hashlib.sha256(out.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("src", type=Path, help="Parquet export directory (with MANIFEST.tsv)")
    ap.add_argument("out", type=Path, help="archive to write (.tar.gz)")
    a = ap.parse_args()
    digest = pack(a.src, a.out)
    print(f"{a.out}\t{a.out.stat().st_size}\t{digest}")


if __name__ == "__main__":
    main()
