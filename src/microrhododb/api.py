"""Read-only Python API for MicroRhodoDB v2.1.0.

A record is one unique sequence with an MRDB accession. Each UniProtKB protein
with that sequence is a source entry. Queries return pandas DataFrames unless
the method specifies a different result.

Pass db_path, set MRDB_DB, or put the core file at
releases/v2.1.0/db/microrhododb_v2.1.0.sqlite in the checkout.
Pass audit_path or set MRDB_AUDIT to use the optional audit file.
Arguments take precedence. A missing file raises FileNotFoundError.

| v1.7 | v2.0 |
| --- | --- |
| `version()`, `release_metadata(release)` | `version()`, `release_metadata()` for the open release |
| `master()` | `records()` for unique sequences, `source_entries()` for UniProtKB proteins |
| `master(include_engineered=False)`, `counted()` | `records(counted=True)` or `counted()` |
| `members()`, `candidates()` | Same names, one row per record |
| `boundary_family()`, `heliorhodopsins()`, `engineered()` | Same names, one row per record |
| `get(acc)` | `get(acc)` returns one record with all its source entries |
| `fasta(accs)` | `fasta(accs)` returns one sequence per MRDB accession |
| `function_evidence()`, `call_conflicts()` | Same names, one row per record |
| `publications(acc)` | `publications(acc)` for active links, `measurements(acc)` for measured properties |
| `data_dictionary()`, `novel_family_candidates()` | Same names, read from the core file |
| `loco_validation()`, `novel_family_funnel()` | Same names, require the audit file |
| `close()` | `close()` or use a context manager |
"""

import hashlib
import os
import sqlite3
from pathlib import Path

import pandas as pd

__version__ = "2.1.0"
SCHEMA_REVISION = "v210.1"
SCHEMA_REVISIONS = ("v200.1", SCHEMA_REVISION)   # v2.0.x files have every table and column this module reads

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "releases/v2.1.0/db/microrhododb_v2.1.0.sqlite"

MEMBER_STATUSES = ("typeI_member_core", "typeI_member_architecture_supported", "typeI_member_curated")
CANDIDATE_STATUSES = ("typeI_candidate", "typeI_candidate_architecture_supported", "typeI_candidate_unresolved")
OTHER_STATUSES = ("boundary_family", "heliorhodopsin", "decoy_or_rejected")
EVIDENCE_LEVELS = ("E1", "E2", "E3", "E4", "E5")

_RECORDS = """
    SELECT *
    FROM record JOIN membership USING (mrdb_acc) JOIN function_call USING (mrdb_acc)
    LEFT JOIN (
        SELECT mrdb_acc, clade_id, subclade_id, placement_qc_flag
        FROM clade_assignment WHERE is_current = 1
    ) USING (mrdb_acc)
    WHERE 1=1
"""


def _resolve(path, argument, variable, default=None):
    if path is None:
        # An empty variable (MRDB_AUDIT="") counts as unset.
        path, argument = os.getenv(variable) or None, variable
    if path is None:
        if default is None:
            return None
        path, argument = default, f"default (pass db_path or set {variable})"
    if not Path(path).is_file():
        raise FileNotFoundError(f"MicroRhodoDB database not found: {argument}={path}")
    return str(Path(path).resolve())


def _read_only(path):
    # Escape URI characters in filenames before adding SQLite's mode parameter.
    return Path(path).as_uri() + "?mode=ro"


class MicroRhodoDB:
    """Open a core file and optionally attach its audit file, both read-only."""

    def __init__(self, db_path=None, audit_path=None):
        self.db_path = _resolve(db_path, "db_path", "MRDB_DB", DEFAULT_DB_PATH)
        self.audit_path = _resolve(audit_path, "audit_path", "MRDB_AUDIT")
        self.con = sqlite3.connect(_read_only(self.db_path), uri=True)
        try:
            self._check_schema("main", "record")
            if self.audit_path:
                self.con.execute("ATTACH DATABASE ? AS audit", (_read_only(self.audit_path),))
                self._check_schema("audit", "loco_validation")
                self._check_audit_matches_core()
        except Exception:
            self.close()
            raise

    def _check_schema(self, schema, required_table):
        # The two files share a revision. Check their roles before reading metadata.
        table_count = self.con.execute(
            f"SELECT count(*) FROM {schema}.sqlite_schema WHERE type = 'table' AND name IN ('release_metadata', ?)",
            (required_table,),
        ).fetchone()[0]
        if table_count == 2:
            revision = self.con.execute(
                f"SELECT value FROM {schema}.release_metadata WHERE key = 'schema_revision'"
            ).fetchone()
            if revision and revision[0] in SCHEMA_REVISIONS:
                return
        kind = "core" if schema == "main" else "audit"
        raise ValueError(f"Expected a MicroRhodoDB {kind} file with schema {' or '.join(SCHEMA_REVISIONS)}. "
                         "Read v1.x databases with microrhododb==1.7.3.")

    def _check_audit_matches_core(self):
        # The audit file names the release and the SHA-256 of the core file it was built with.
        meta = dict(self.con.execute("SELECT key, value FROM audit.release_metadata"))
        version = self.con.execute("SELECT value FROM main.release_metadata WHERE key = 'version'").fetchone()
        if version is None or meta.get("version") != version[0]:
            raise ValueError(f"The audit file is for release {meta.get('version')}, "
                             f"the core file for {version[0] if version else None}.")
        bound = meta.get("core_sha256")
        if not isinstance(bound, str) or len(bound) != 64 or any(ch not in "0123456789abcdef" for ch in bound):
            raise ValueError("The audit file does not name the SHA-256 of its core file (release_metadata "
                             "core_sha256 is missing or invalid).")
        digest = hashlib.sha256()
        with open(self.db_path, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                digest.update(block)
        if digest.hexdigest() != bound:
            raise ValueError("The audit file was built from a different core file "
                             f"(core_sha256 {bound[:12]}..., core file {digest.hexdigest()[:12]}...).")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        """Close both files."""
        self.con.close()

    def _q(self, sql, params=()):
        return pd.read_sql_query(sql, self.con, params=params)

    def version(self):
        """Return a dict with the API version, schema revision and database release."""
        md = dict(self.con.execute("SELECT key, value FROM release_metadata"))
        return {"api": __version__, "schema_revision": md["schema_revision"], "database_release": md["version"]}

    def release_metadata(self):
        """Return key and value rows for the open release."""
        return self._q("SELECT key, value FROM release_metadata ORDER BY key")

    def records(self, membership_status=None, evidence_level=None, *, counted=None, engineered=None):
        """Return one row per record with membership, function and current clade.

        A status or level can be a string or a collection of strings. Filters
        intersect. Counted records exclude engineered constructs.
        """
        sql = _RECORDS
        params = []
        for column, values in (("membership_status", membership_status), ("evidence_level", evidence_level)):
            if values is not None:
                values = [values] if isinstance(values, str) else list(values)
                sql += f" AND {column} IN ({','.join('?' for _ in values)})"
                params.extend(values)
        if counted is not None:
            sql += " AND is_engineered = ?"
            params.append(not counted)
        if engineered is not None:
            sql += " AND is_engineered = ?"
            params.append(engineered)
        return self._q(sql + " ORDER BY mrdb_acc", params)

    def counted(self):
        """Return all counted records."""
        return self.records(counted=True)

    def engineered(self):
        """Return all engineered records."""
        return self.records(engineered=True)

    def members(self, include_engineered=True):
        """Return Type-I member records."""
        return self.records(MEMBER_STATUSES, counted=None if include_engineered else True)

    def candidates(self, include_engineered=True):
        """Return Type-I candidate records."""
        return self.records(CANDIDATE_STATUSES, counted=None if include_engineered else True)

    def boundary_family(self, include_engineered=True):
        """Return boundary family records."""
        return self.records("boundary_family", counted=None if include_engineered else True)

    def heliorhodopsins(self, include_engineered=True):
        """Return heliorhodopsin records."""
        return self.records("heliorhodopsin", counted=None if include_engineered else True)

    def source_entries(self, mrdb_acc=None):
        """Return all source entries or those of one MRDB accession."""
        sql = "SELECT * FROM source_entry"
        if mrdb_acc is None:
            return self._q(sql + " ORDER BY source_acc")
        return self._q(sql + " WHERE mrdb_acc = ? ORDER BY source_acc", (mrdb_acc,))

    def get(self, acc):
        """Return a record dict with a list of source_entries, or None if unknown.

        An MRDB accession and any of its UniProtKB accessions give the same result.
        """
        cursor = self.con.cursor()
        cursor.row_factory = sqlite3.Row
        row = cursor.execute(_RECORDS + """
            AND (mrdb_acc = ? OR mrdb_acc = (SELECT mrdb_acc FROM source_entry WHERE source_acc = ?))
        """, (acc, acc)).fetchone()
        if row is None:
            return None
        entries = cursor.execute(
            "SELECT * FROM source_entry WHERE mrdb_acc = ? ORDER BY source_acc", (row["mrdb_acc"],)
        )
        return {**row, "source_entries": [dict(entry) for entry in entries]}

    def fasta(self, accs=None):
        """Return FASTA text in MRDB order. Accept MRDB or UniProtKB accessions."""
        sql = "SELECT mrdb_acc, sequence FROM record"
        params = []
        if accs is not None:
            params = [accs] if isinstance(accs, str) else list(accs)
            if not params:
                return ""
            placeholders = ",".join("(?)" for _ in params)
            sql = f"WITH wanted(acc) AS (VALUES {placeholders}) " + sql + """
                WHERE mrdb_acc IN wanted
                   OR mrdb_acc IN (SELECT mrdb_acc FROM source_entry WHERE source_acc IN wanted)
            """
        rows = self.con.execute(sql + " ORDER BY mrdb_acc", params)
        return "".join(f">{acc}\n{sequence}\n" for acc, sequence in rows)

    def function_evidence(self, level=None, func_class=None, include_engineered=False):
        """Return function calls and their evidence for counted records by default."""
        sql = "SELECT function_call.*, is_engineered FROM function_call JOIN record USING (mrdb_acc) WHERE 1=1"
        params = []
        if not include_engineered:
            sql += " AND is_engineered = 0"
        if level is not None:
            sql += " AND evidence_level = ?"
            params.append(level)
        if func_class is not None:
            sql += " AND func_class = ?"
            params.append(func_class)
        return self._q(sql + " ORDER BY mrdb_acc", params)

    def call_conflicts(self):
        """Return records flagged for a function call conflict."""
        return self._q(_RECORDS + " AND call_conflict = 1 ORDER BY mrdb_acc")

    def _by_accession(self, sql, acc, order):
        params = ()
        if acc is not None:
            sql += " WHERE (mrdb_acc = ? OR source_acc = ?)"
            params = (acc, acc)
        return self._q(sql + " ORDER BY " + order, params)

    def measurements(self, acc=None):
        """Return measurements for all records, one record or one assayed source entry."""
        return self._by_accession("""
            SELECT mrdb_acc, measurement.* FROM measurement JOIN source_entry USING (source_acc)
        """, acc, "measurement_id")

    def publications(self, acc=None):
        """Return active publication links per measurement for a record or source entry."""
        return self._by_accession("""
            SELECT mrdb_acc, source_acc, measurement_id, link_role, counts_as_support,
                   verdict, caveat, publication.*
            FROM measurement JOIN source_entry USING (source_acc)
            JOIN (SELECT * FROM measurement_publication WHERE is_active = 1) USING (measurement_id)
            JOIN publication USING (publication_id)
        """, acc, "measurement_id, publication_id")

    def data_dictionary(self, object_name=None):
        """Describe all core objects or the columns of one object."""
        if object_name is None:
            return self._q("SELECT * FROM data_dictionary ORDER BY object_type, object_name, ordinal")
        return self._q("SELECT * FROM data_dictionary WHERE object_name = ? ORDER BY ordinal", (object_name,))

    def novel_family_candidates(self):
        """Return the watchlist of candidates outside the record set."""
        return self._q("SELECT * FROM watchlist_candidate")

    def _require_audit(self):
        if self.audit_path is None:
            raise RuntimeError("An audit file is required. Pass audit_path or set MRDB_AUDIT.")

    def loco_validation(self, release_set="1.6.0"):
        """Read leave-one-clade-out validation from the audit file."""
        self._require_audit()
        return self._q("SELECT * FROM audit.loco_validation WHERE release_set = ?", (release_set,))

    def novel_family_funnel(self):
        """Read novel family screening counts from the audit file."""
        self._require_audit()
        return self._q("SELECT * FROM audit.novel_family_funnel")
