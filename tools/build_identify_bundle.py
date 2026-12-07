#!/usr/bin/env python3
"""Build the identification bundle of a release (src/microrhododb/identify/bundle.py, docs/adr/0002).

    python tools/build_identify_bundle.py releases/v1.7.0 [--db PATH] [-o work/identify_bundles] [--pin]

Writes mrdb-identify-bundle_<tag>.tar.gz and prints its size and SHA-256. --pin records them in
src/microrhododb/identify/bundles.json, the checksums `mrdb-identify fetch` accepts. The release database is read,
never written.
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from microrhododb.identify.bundle import build, sha256_file  # noqa: E402
from microrhododb.identify.run import release_db  # noqa: E402

PINS = ROOT / "src" / "microrhododb" / "identify" / "bundles.json"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("release_dir")
    ap.add_argument("--db", default=None, help="release database (default: the one in RELEASE_DIR/db)")
    ap.add_argument("--refpkg", default=str(ROOT / "refpkg" / "MR_RT_003"))
    ap.add_argument("-o", "--out", default=str(ROOT / "work" / "identify_bundles"))
    ap.add_argument("--pin", action="store_true", help="record the archive in bundles.json")
    a = ap.parse_args()
    db = a.db or release_db(a.release_dir, None)
    out = build(a.release_dir, db, a.refpkg, a.out)
    pin = {"file": out.name, "sha256": sha256_file(out), "size": os.path.getsize(out)}
    tag = out.name[len("mrdb-identify-bundle_"): -len(".tar.gz")]
    print(f"{out}\t{pin['size']}\t{pin['sha256']}")
    if a.pin:
        pins = json.loads(PINS.read_text())
        pins[tag] = pin
        PINS.write_text(json.dumps(dict(sorted(pins.items())), indent=1) + "\n")
        print(f"pinned {tag} in {PINS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
