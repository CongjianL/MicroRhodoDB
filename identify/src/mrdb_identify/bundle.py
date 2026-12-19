"""Identification bundles: the files of one release that identification reads (GLOSSARY.md, docs/adr/0002).

A bundle is a directory

    MANIFEST.json                  format, release, source database SHA-256, SHA-256 and size of every other file
    scorer/...                     the release's frozen scorer files (seeds, Pfam HMMs, family HMMs)
    refpkg/MR_RT_003/...           the reference tree files placement reads
    db/identify.sqlite             the slim identification database: the rows identification reads, copied from
                                   the release database unchanged

shipped as mrdb-identify-bundle_<tag>.tar.gz. build() makes one from a repository checkout; fetch() downloads one,
checks it against the SHA-256 pinned in bundles.json and unpacks it into the cache; Bundle.open() checks every file
against the manifest. Release databases are read, never written (docs/adr/0001).
"""
from contextlib import closing

import gzip
import hashlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import urllib.request
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

FORMAT = "microrhododb-identify-bundle"
FORMAT_VERSION = "1.0.0"
MANIFEST = "MANIFEST.json"
DB_FILE = "db/identify.sqlite"
REFPKG = "refpkg/MR_RT_003"
PRIMARY_MODEL = "model_Q_pfam_F_R9.full.txt"
EVAL_TREE = "eval_Q_pfam_F_R9.treefile"
FAMILIES = ("MerMAID", "bestrhodopsin", "schizorhodopsin", "viral_rhodopsin", "xenorhodopsin")  # family_flag.py
SCORER_FILES = ("seeds.faa", "seed_meta.tsv", "PF01036.25.hmm", "PF18761.8.hmm",
                *(f"family_hmms/{f}.hmm" for f in FAMILIES))
REFPKG_FILES = ("hmm/PF01036.25.hmm", "hmm/PF18761.8.hmm", "alignment/MR_RT_003.msa.faa",
                "alignment/MR_RT_003.trim.faa.log", f"placement_models/{PRIMARY_MODEL}",
                f"placement_models/{EVAL_TREE}", "tips_annot.tsv", "clades/MR_CLD3_tips.tsv")

# Download locations, tried in order: {base}/{tag}/{file}.
# MRDB_BUNDLE_BASE_URLS (space-separated) replaces the list.
PROJECT_DOWNLOADS = "https://microrhododb.org/downloads"
GITHUB_DOWNLOADS = "https://github.com/CongjianL/MicroRhodoDB/releases/download"

# The rows identification reads (run.py, frozen/helixc_motif.py, api.MicroRhodoDB.version), copied unchanged. Columns
# are declared without types, so SQLite applies no type affinity and every value keeps its stored type.
SLIM_TABLES = {
    "protein": ("source_acc", "sequence"),
    "v_master": ("source_acc", "mrdb_acc", "membership_status", "func_class", "evidence_level", "clade_id",
                 "subclade_id", "helixC_motif", "is_engineered"),
    "record_clade": ("source_acc", "source"),
    "release_metadata": ("release", "key", "value"),
}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def tag_of(release):
    """'1.7.0' or 'v1.7.0' -> 'v1.7.0'."""
    return release if release.startswith("v") else f"v{release}"


def archive_name(tag):
    return f"mrdb-identify-bundle_{tag}.tar.gz"


class BundleError(Exception):
    pass


@dataclass(frozen=True)
class Bundle:
    """The files one identification reads. `manifest_sha256` is None for a release directory of a repository checkout
    (no manifest); then the source database is the full release database itself."""
    scorer_root: Path        # the directory that holds scorer/ (family_flag.flags takes it as its release argument)
    refpkg: Path
    db: Path
    manifest_sha256: str = None
    _source_db_sha256: str = None

    @property
    def scorer(self):
        return self.scorer_root / "scorer"

    @property
    def source_db_sha256(self):
        """SHA-256 of the release database the identification stands for (the full one, also for a slim bundle)."""
        return self._source_db_sha256 or sha256_file(self.db)

    def provenance(self):
        """The verdict file's `bundle` field (schema 1.1.0)."""
        if self.manifest_sha256 is None:
            return None
        return {"format_version": FORMAT_VERSION, "manifest_sha256": self.manifest_sha256}

    @classmethod
    def from_release_dir(cls, release_dir, db, refpkg):
        return cls(scorer_root=Path(release_dir), refpkg=Path(refpkg), db=Path(db))

    @classmethod
    def open(cls, root):
        """A bundle directory, after checking every file against its manifest."""
        root = Path(root)
        mpath = root / MANIFEST
        if not mpath.is_file():
            raise BundleError(f"{root} is not an identification bundle (no {MANIFEST})")
        want = {DB_FILE, *(f"scorer/{f}" for f in SCORER_FILES), *(f"{REFPKG}/{f}" for f in REFPKG_FILES)}
        try:
            raw = mpath.read_bytes()
            m = json.loads(raw)
            if m["format"] != FORMAT or m["format_version"] != FORMAT_VERSION:
                raise BundleError(f"{mpath}: not a {FORMAT} {FORMAT_VERSION} manifest")
            if set(m["files"]) != want:
                raise BundleError(f"{mpath}: unexpected file list")
            source_sha = m["source_database"]["sha256"]
            if any(not isinstance(s, str) or not s for s in (source_sha, m["release_tag"], m["dataset_release"])):
                raise BundleError(f"{mpath}: invalid release metadata")
            for rel in sorted(want):
                meta = m["files"][rel]
                p = root / rel
                if not p.is_file() or p.stat().st_size != meta["size"] or sha256_file(p) != meta["sha256"]:
                    raise BundleError(f"{p} is missing or differs from {MANIFEST}; fetch the bundle again")
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise BundleError(f"{mpath}: cannot verify identification bundle; fetch the bundle again") from e
        return cls(scorer_root=root, refpkg=root / REFPKG, db=root / DB_FILE,
                   manifest_sha256=hashlib.sha256(raw).hexdigest(),
                   _source_db_sha256=source_sha)


# ------------------------------------------------------------------------------------------------------------ build

def build_slim_db(src, dest):
    """The slim identification database: the SLIM_TABLES rows of `src`, unchanged, in a fixed order."""
    dest = Path(dest)
    if dest.exists():
        dest.unlink()
    con = sqlite3.connect(dest)
    try:
        con.execute("attach database ? as s", (Path(src).resolve().as_uri() + "?mode=ro",))
        for t, cols in SLIM_TABLES.items():
            c = ", ".join(cols)
            con.execute(f"create table {t} ({c})")
            con.execute(f"insert into {t} select {c} from s.{t} order by {c}")
        con.execute("create index protein_source_acc on protein(source_acc)")
        con.execute("create index v_master_source_acc on v_master(source_acc)")
        con.execute("create index record_clade_source_acc on record_clade(source_acc)")
        con.commit()
        con.execute("detach database s")
        con.execute("vacuum")
    finally:
        con.close()


def connect_ro(db):
    return sqlite3.connect(Path(db).resolve().as_uri() + "?mode=ro", uri=True)


def parse_version(value):
    """'2.1.0' or 'v2.1.0' -> (2, 1, 0); ValueError for anything else (NULL, '', '2.1', 'abc')."""
    parts = str(value).removeprefix("v").split(".") if isinstance(value, str) else []
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"release version {value!r} is not major.minor.patch")
    return tuple(map(int, parts))


def release_versions(db):
    """{version: stored value} for every 'version' row of a database's release_metadata, which has the columns
    (release, key, value) in v1 releases and identification bundles and (key, value) in v2 core files. A database
    whose release cannot be read raises ValueError, so it is never identified under the wrong release's rules."""
    try:
        with closing(connect_ro(db)) as con:
            columns = {row[1] for row in con.execute("PRAGMA table_info(release_metadata)")}
            if not {"key", "value"} <= columns:
                raise ValueError(f"{db}: no release_metadata table with key and value columns")
            values = [v for (v,) in con.execute("SELECT value FROM release_metadata WHERE key = 'version'")]
    except sqlite3.Error as e:
        raise ValueError(f"{db}: cannot read the release version ({e})") from e
    if not values:
        raise ValueError(f"{db}: release_metadata names no version")
    try:
        return {parse_version(v): v for v in values}
    except ValueError as e:
        raise ValueError(f"{db}: {e}") from e


def dataset_release(db):
    """The release a database is: its newest version (v1 layouts also keep the versions they descend from)."""
    versions = release_versions(db)
    return versions[max(versions)]


def build(release_dir, db, refpkg, out_dir):
    """Write mrdb-identify-bundle_<tag>.tar.gz for the release database `db` into `out_dir`; returns its path.
    The archive is a function of its inputs: entries sorted, fixed mtimes, owners and modes, gzip without a time."""
    release_dir, refpkg, out_dir = Path(release_dir), Path(refpkg), Path(out_dir)
    release = dataset_release(db)
    tag = tag_of(release)
    top = archive_name(tag)[: -len(".tar.gz")]
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mrdb_bundle_") as tmp:
        stage = Path(tmp) / top
        for rel in SCORER_FILES:
            _copy(release_dir / "scorer" / rel, stage / "scorer" / rel)
        for rel in REFPKG_FILES:
            _copy(refpkg / rel, stage / REFPKG / rel)
        (stage / DB_FILE).parent.mkdir(parents=True)
        build_slim_db(db, stage / DB_FILE)
        files = {}
        for p in sorted(stage.rglob("*")):
            if p.is_file():
                files[p.relative_to(stage).as_posix()] = {"sha256": sha256_file(p), "size": p.stat().st_size}
        manifest = {"format": FORMAT, "format_version": FORMAT_VERSION, "release_tag": tag, "dataset_release": release,
                    "source_database": {"file": Path(db).name, "sha256": sha256_file(db),
                                        "size": Path(db).stat().st_size},
                    "files": files}
        (stage / MANIFEST).write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
        out = out_dir / archive_name(tag)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            for p in [stage, *sorted(stage.rglob("*"))]:
                info = tar.gettarinfo(str(p), arcname=p.relative_to(Path(tmp)).as_posix())
                info.mtime, info.uid, info.gid, info.uname, info.gname = 0, 0, 0, "", ""
                info.mode = 0o755 if p.is_dir() else 0o644
                if p.is_file():
                    with open(p, "rb") as f:
                        tar.addfile(info, f)
                else:
                    tar.addfile(info)
        with open(out, "wb") as f, gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0, compresslevel=9) as gz:
            gz.write(buf.getvalue())
    return out


def _copy(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


# ------------------------------------------------------------------------------------------------------ cache, fetch

def cache_dir():
    """MRDB_CACHE, else $XDG_CACHE_HOME/microrhododb, else ~/.cache/microrhododb."""
    if os.environ.get("MRDB_CACHE"):
        return Path(os.environ["MRDB_CACHE"])
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "microrhododb"


def installed_path(tag):
    return cache_dir() / "bundles" / tag_of(tag)


def installed(tag):
    """The installed bundle of a release, checked, or None if it is not installed."""
    p = installed_path(tag)
    return Bundle.open(p) if (p / MANIFEST).is_file() else None


def known():
    """{tag: {"file", "sha256", "size"}}: the bundles this package version accepts (bundles.json)."""
    return json.loads(resources.files(__package__).joinpath("bundles.json").read_text())


def base_urls():
    env = os.environ.get("MRDB_BUNDLE_BASE_URLS")
    if env:
        return env.split()
    return [u for u in (PROJECT_DOWNLOADS, GITHUB_DOWNLOADS) if u]


def _download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "mrdb-identify"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)


def fetch(release, archive=None, log=None):
    """Install the bundle of `release` into the cache and return it. `archive` is a local .tar.gz or the directory
    containing it. With no local source, try each base URL in turn. The archive must match the size and SHA-256
    pinned in bundles.json."""
    log = log or (lambda s: print(s, file=sys.stderr))
    tag = tag_of(release)
    pins = known()
    if tag not in pins:
        raise BundleError(f"no identification bundle is known for {tag}; known: {', '.join(sorted(pins))}")
    pin = pins[tag]
    dest = installed_path(tag)
    try:
        have = installed(tag)
    except BundleError:
        have = None   # damaged: replaced below
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".fetch_", dir=dest.parent) as tmp:
        got, errors = None, []
        if archive:
            path = Path(archive)
            sources = [path / pin["file"] if path.is_dir() else path]
        else:
            sources = [f"{b.rstrip('/')}/{tag}/{pin['file']}" for b in base_urls()]
        for src in sources:
            local = Path(tmp) / pin["file"]
            try:
                if isinstance(src, Path):
                    shutil.copyfile(src, local)
                else:
                    log(f"downloading {src}")
                    _download(src, local)
            except OSError as e:
                errors.append(f"{src}: {e}")
                continue
            size, sha = local.stat().st_size, sha256_file(local)
            if (size, sha) != (pin["size"], pin["sha256"]):
                errors.append(f"{src}: size {size}, SHA-256 {sha}; expected {pin['size']}, {pin['sha256']}")
                continue
            got = local
            break
        if got is None:
            raise BundleError(f"could not get the {tag} bundle:\n  " + "\n  ".join(errors))
        top = pin["file"][: -len(".tar.gz")]
        with tarfile.open(got) as tar:
            names = tar.getnames()
            if any(n != top and not n.startswith(top + "/") for n in names):
                raise BundleError(f"{pin['file']}: unexpected paths in the archive")
            if hasattr(tarfile, "data_filter"):
                tar.extractall(tmp, filter="data")
            elif all(m.isfile() or m.isdir() for m in tar.getmembers()) and not any(".." in n.split("/") for n in names):
                tar.extractall(tmp)
            else:
                raise BundleError(f"{pin['file']}: unexpected entries in the archive")
        new = Bundle.open(Path(tmp) / top)
        if have is not None and have.manifest_sha256 == new.manifest_sha256:
            return have
        if dest.exists():
            shutil.rmtree(dest)
        os.replace(Path(tmp) / top, dest)
    return Bundle.open(dest)
