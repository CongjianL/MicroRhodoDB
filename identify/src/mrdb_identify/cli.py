"""mrdb-identify: identify protein queries against a frozen MicroRhodoDB release.

  mrdb-identify fetch [v2.2.0 ...] [--from PATH] [--list]      install identification bundles
  mrdb-identify reference-sets [--release v2.2.0] [--export DIR] [--build]
  mrdb-identify proteome input.faa[.gz] -o verdicts.tsv
  mrdb-identify queries.faa -o verdicts.tsv [--json verdicts.json] [--release v2.2.0] [--threads 4]

One row per query: detection (gated 0.70 threshold), classification on the release's reference tree (MR_RT_003 with
MR_CLD3 clades up to v2.0.1, MR_RT_005 with MR_CLD5 clades from v2.1.0; the record rule), function hint (a hypothesis from the nearest E1 record in the clade with the same helix-C motif, never
an evidence level) and identical release records. --release takes a release tag (the bundle installed by `fetch`, or
the release directory when run from a repository checkout), a bundle directory, or a checkout's release directory.
Local installation: https://github.com/CongjianL/MicroRhodoDB#identify-your-own-sequences
Needs HMMER 3.4, DIAMOND 2.1.10, MAFFT 7.526 and EPA-ng 0.3.8 on PATH (workflow/envs/identify.yml).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter

from pathlib import Path
from contextlib import closing
from tempfile import NamedTemporaryFile

from . import reference_sets as refs
from . import proteome, tm
from .bundle import BundleError, connect_ro, dataset_release, sha256_file, tag_of
from .run import DEFAULT_TAG, resolve, run_identification
from .table import alignment_path, nearest_table_path, write_json, write_nearest_tsv, write_tsv
from .version import __version__

# The tool versions identification is validated with (workflow/envs/identify.yml). Another version may give other
# verdicts, so it is reported, not refused.
PINNED_TOOLS = {"hmmsearch": ("3.4", ["-h"], r"HMMER (\S+)"), "diamond": ("2.1.10", ["version"], r"version (\S+)"),
                "mafft": ("7.526", ["--version"], r"v(\d[\d.]*)"), "epa-ng": ("0.3.8", ["--version"], r"v(\d[\d.]*)")}
TOOL_NAMES = {"hmmsearch": "hmmer", "epa-ng": "epa_ng"}
STAGE_LABELS = {
    "scan": "Scanning proteins for rhodopsin domains",
    "scoring": "Detecting rhodopsin domains",
    "placement": "Placing on the reference tree",
    "nearest": "Searching nearest records",
    "tm": "Predicting TM helices",
    "writing": "Writing results",
}


def build_parser(scan=False):
    ap = argparse.ArgumentParser(prog="mrdb-identify proteome" if scan else "mrdb-identify", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("query")
    ap.add_argument("-o", "--out", default="mrdb_identify.tsv")
    ap.add_argument("--json", default=None, help="also write JSON for programs, alongside the TSV for reading")
    ap.add_argument("--release", default=None,
                    help="release tag, identification bundle directory or checkout release directory (default "
                         f"{DEFAULT_TAG}, or the release of --db)")
    ap.add_argument("--db", default=None, help="checkout release database (default: MRDB_DB, else the one in "
                                               "--release/db); not used with a bundle")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--tm", choices=tm.MODES, default=os.getenv("MRDB_TM") or "auto",
                    help="TM-helix predictor (default: MRDB_TM, else auto)")
    ap.add_argument("--tm-max", type=int, metavar="N", default=None,
                    help="predict TM helices for at most N queries with a rhodopsin domain (default: all)")
    ap.add_argument("--tm-max-length", type=int, metavar="N", default=None,
                    help="predict TM helices only where the rhodopsin domain with its 15-residue flanks has "
                         "at most N residues (default: any length)")
    ap.add_argument("--tmhmm", metavar="PATH", help="TMHMM 2.0 executable (default: MRDB_TMHMM, else tmhmm on PATH)")
    ap.add_argument("--reference-set", choices=refs.LEVELS, default="E5", help="cumulative evidence level (E3 = E1-E3)")
    ap.add_argument("--max-nearest", type=int, default=10, help="nearest records per query (1-50, default 10)")
    ap.add_argument("--evalue", type=float, default=1e-5, help="maximum E-value (0 < E <= 10, default 1e-5)")
    ap.add_argument("--min-identity", type=float, help="minimum identity in percent (0-100)")
    ap.add_argument("--no-nearest", action="store_true", help="skip searching a reference set for nearest records")
    ap.add_argument("--alignment-out", type=Path, metavar="FILE",
                    help="query alignment FASTA path (default: <out>_alignment.faa when searching nearest records)")
    ap.add_argument("--progress", type=Path, metavar="FILE", help="write the current stage to FILE as JSON")
    ap.add_argument("--workdir", default=None)
    if scan:
        limits = proteome.Limits()
        ap.add_argument("--max-proteins", type=int, default=limits.max_proteins)
        ap.add_argument("--max-bytes", type=int, default=limits.max_bytes, help="maximum decompressed FASTA bytes")
        ap.add_argument("--max-domain", type=int, help="maximum proteins with a rhodopsin domain (default: unlimited)")
        ap.add_argument("--min-length", type=int, default=limits.min_length)
        ap.add_argument("--max-length", type=int, default=limits.max_length)
        ap.add_argument("--summary", type=Path, help="summary JSON path (default: <out>_summary.json)")
    return ap


def build_fetch_parser():
    ap = argparse.ArgumentParser(prog="mrdb-identify fetch",
                                 description="Install identification bundles into the cache (MRDB_CACHE, else "
                                             "~/.cache/microrhododb). Each is checked against the SHA-256 this package "
                                             "version pins.")
    ap.add_argument("releases", nargs="*", default=[DEFAULT_TAG], help=f"release tags (default {DEFAULT_TAG})")
    ap.add_argument("--from", dest="archive", default=None,
                    help="a downloaded mrdb-identify-bundle_<tag>.tar.gz or the directory containing it")
    ap.add_argument("--list", action="store_true", help="list the known bundles and which are installed")
    return ap


def check_tools():
    versions, warnings = {}, []
    for tool, (want, args, pat) in PINNED_TOOLS.items():
        exe = shutil.which(tool)
        got = None
        if exe is not None:
            r = subprocess.run([exe, *args], capture_output=True, text=True)
            m = re.search(pat, r.stdout + r.stderr)
            got = m.group(1) if m else "unknown"
        versions[TOOL_NAMES.get(tool, tool)] = got
        if got is None:
            warnings.append(f"{tool} not found on PATH (needs {want})")
        elif got != want:
            warnings.append(f"{tool} {got} found; verdicts are validated with {want}")
    return versions, warnings


def write_progress(path, stage, step, total, **counts):
    """Replace the previous stage atomically so a reader always sees a complete JSON document."""
    stream = NamedTemporaryFile(mode="w", dir=path.parent, prefix=f".{path.name}.", delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(dict(step=step, of=total, stage=stage, label=STAGE_LABELS[stage], **counts), stream)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def fetch_main(argv):
    from .bundle import fetch, installed, installed_path, known
    a = build_fetch_parser().parse_args(argv)
    if a.list:
        for tag, pin in sorted(known().items()):
            try:
                state = "installed" if installed(tag) else "not installed"
            except BundleError as e:
                state = f"damaged ({e})"
            print(f"{tag}\t{pin['size']:>9} bytes\t{state}\t{installed_path(tag)}")
        return 0
    if a.archive and len(a.releases) != 1:
        sys.exit("--from installs one release: name it")
    for tag in a.releases:
        try:
            b = fetch(tag, archive=a.archive)
        except BundleError as e:
            sys.exit(str(e))
        print(f"{tag}: {b.scorer_root}")
    return 0


def reference_sets_main(argv):
    parser = argparse.ArgumentParser(prog="mrdb-identify reference-sets", description="List cumulative reference sets")
    parser.add_argument("--release", default=None, help=f"default {DEFAULT_TAG}")
    parser.add_argument("--export", type=Path, help="write FASTA and SHA-256 files in DIR", metavar="DIR")
    parser.add_argument("--build", action="store_true", help="prebuild all five DIAMOND databases")
    args = parser.parse_args(argv)
    try:
        bundle = resolve(args.release)
        tag = tag_of(dataset_release(bundle.db))
    except (BundleError, FileNotFoundError, ValueError) as e:
        sys.exit(str(e))
    if args.export:
        args.export.mkdir(parents=True, exist_ok=True)
    with closing(connect_ro(bundle.db)) as con:
        for level in refs.LEVELS:
            print(f"{level}\t{len(refs.members(con, level))}")
            if args.export:
                path = args.export / f"mrdb-reference-set_{tag}_{level}.faa"
                path.write_bytes(refs.fasta(con, level).encode("ascii"))
                Path(str(path) + ".sha256").write_text(f"{sha256_file(path)}  {path.name}\n")
            if args.build:
                refs.database(bundle, level)
    return 0


def check_output_directories(parser, paths):
    directories = set()
    for path in paths:
        path = Path(path)
        if path.is_dir():
            parser.error(f"output file is a directory: {path}")
        directories.update((path.parent, path.resolve().parent))
    for directory in sorted(directories):
        try:
            with NamedTemporaryFile(dir=directory, prefix=".mrdb-write-check-"):
                pass
        except OSError:
            parser.error(f"output directory must exist and be writable: {directory}")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["fetch"]:
        return fetch_main(argv[1:])
    if argv[:1] == ["reference-sets"]:
        return reference_sets_main(argv[1:])
    scan = argv[:1] == ["proteome"]
    parser = build_parser(scan)
    a = parser.parse_args(argv[1:] if scan else argv)
    if a.tm not in tm.MODES:
        parser.error(f"invalid MRDB_TM value {a.tm!r}; choose {', '.join(tm.MODES)}")
    if a.tm_max is not None and a.tm_max < 1:
        parser.error("--tm-max must be at least 1")
    if a.tm_max_length is not None and a.tm_max_length < 1:
        parser.error("--tm-max-length must be at least 1")
    if a.no_nearest and a.alignment_out is not None:
        parser.error("--alignment-out requires the nearest-record search")
    aligned = None if a.no_nearest else a.alignment_out or alignment_path(a.out)
    summary_path = None
    if scan:
        out = Path(a.out)
        a.json = a.json or str(out.with_suffix(".json"))
        summary_path = a.summary or out.with_name(f"{out.stem}_summary.json")
        paths = [out, Path(a.json), summary_path, Path(a.query)]
        paths += [p for p in (a.progress, aligned) if p is not None]
        if not a.no_nearest:
            paths.append(nearest_table_path(out))
        if len({p.resolve() for p in paths}) != len(paths):
            parser.error("the input, output and progress paths must be distinct")
    overwrite_alignment = False
    if aligned is not None:
        verdict_paths = [Path(path) for path in (a.out, a.json) if path is not None]
        other_paths = [*verdict_paths, Path(a.query), nearest_table_path(a.out)]
        if a.progress is not None:
            other_paths.append(a.progress)
        alignment_destination = aligned.resolve()
        if any(alignment_destination == path.resolve() for path in other_paths):
            parser.error("the alignment path must differ from the query and other output paths")
        overwrite_alignment = aligned.exists() or aligned.is_symlink()
        if overwrite_alignment and not all(path.is_file() for path in verdict_paths):
            parser.error(f"alignment output already exists: {aligned}; choose a new alignment path or overwrite all verdict outputs")
    outputs = [a.out, a.json, summary_path, a.progress, aligned]
    if not a.no_nearest:
        outputs.append(nearest_table_path(a.out))
    check_output_directories(parser, (path for path in outputs if path is not None))
    tools, warnings = check_tools()
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    try:
        params = None if a.no_nearest else refs.NearestSearch(a.reference_set, a.max_nearest, a.evalue, a.min_identity)
        progress = None if a.progress is None else lambda *args, **counts: write_progress(a.progress, *args, **counts)
        options = dict(nearest=params, tm_mode=a.tm, tmhmm=a.tmhmm, tm_max=a.tm_max, tm_max_length=a.tm_max_length,
                       include_alignment=True)
        if scan:
            limits = proteome.Limits(a.max_proteins, a.max_bytes, a.min_length, a.max_length, a.max_domain)
            bundle = resolve(a.release, a.db)
            if a.workdir is not None:
                Path(a.workdir).mkdir(parents=True, exist_ok=True)
            res, summary = proteome.scan(a.query, bundle, limits, threads=a.threads, workdir=a.workdir,
                                         progress=progress, **options)
        else:
            res = run_identification(a.query, db_path=a.db, release_dir=a.release, workdir=a.workdir,
                                     threads=a.threads, progress=progress, **options)
    except proteome.DomainLimitError as exc:
        print(str(exc), file=sys.stderr)
        return proteome.DOMAIN_LIMIT_EXIT
    except (BundleError, FileNotFoundError, ValueError) as e:
        sys.exit(str(e))
    if any(v.tm_status == "not_run" and v.tm_note not in (tm.DISABLED, tm.capped_note(a.tm_max),
                                                        tm.too_long_note(a.tm_max_length or 0))
           for v in res.verdicts):
        print(f"TM-helix prediction unavailable for one or more queries. {tm.INSTALL}", file=sys.stderr)
    write_tsv(res.verdicts, a.out)
    alignment_file = None
    alignment_note = res.alignment_note
    if not a.no_nearest:
        write_nearest_tsv(res.verdicts, nearest_table_path(a.out))
        try:
            if res.alignment_fasta is not None:
                stream = NamedTemporaryFile(dir=aligned.parent, mode="w", encoding="utf-8", delete=False)
                temporary = Path(stream.name)
                try:
                    with stream:
                        stream.write(res.alignment_fasta)
                    if overwrite_alignment:
                        os.replace(temporary, aligned)
                    else:
                        os.link(temporary, aligned)
                finally:
                    temporary.unlink(missing_ok=True)
                if a.json:
                    destination = aligned.resolve()
                    alignment_file = str(destination)
                    json_path = Path(a.json)
                    json_dir = json_path.parent.resolve()
                    if not json_path.is_symlink() and destination.drive == json_dir.drive:
                        alignment_file = os.path.relpath(destination, start=json_dir)
            elif overwrite_alignment:
                aligned.unlink(missing_ok=True)
        except OSError as exc:
            reason = f"Could not write the alignment output: {exc}"
            alignment_note = f"{alignment_note}. {reason}" if alignment_note else reason
    if alignment_note:
        print(f"warning: {alignment_note}", file=sys.stderr)
    print(f"{len(res.verdicts)} queries -> {a.out}")
    if a.json:
        write_json(res.verdicts, res.db, a.json, res.bundle, res.nearest_search, tools=tools,
                   tm_prediction=res.tm_prediction, alignment_faa=alignment_file, alignment_note=alignment_note)
        print(f"verdict file -> {a.json}")
    if summary_path is not None:
        proteome.write_summary(summary_path, summary)
        print(f"proteome summary -> {summary_path}")
    for k, n in sorted(Counter(v.detection for v in res.verdicts).items()):
        print(f"  {k}: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
