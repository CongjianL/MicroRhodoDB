#!/usr/bin/env python3
"""Rebuild MicroRhodoDB-Env v0.3.0 from the frozen v0.2.0 SQLite file."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from v200_lib import DICTIONARY_DDL, Build, build_dictionary, ident, readonly_uri, sha256

RELEASE = "0.3.0"
SCHEMA = "env030.1"
BASE = "0.2.0"
BASE_SHA256 = "6272b17e9d99ea2604e6ea2fc7bdc12298e7748eeb12dfcefe474ab11d78e961"

VIEWS = {
    "v_env_typeI": "env_status LIKE 'typeI_%' OR (env_status = 'in_microrhododb' AND mrdb_status LIKE 'typeI_%')",
    "v_env_heliorhodopsin": """env_status = 'heliorhodopsin_like'
        OR (env_status = 'in_microrhododb' AND mrdb_status = 'heliorhodopsin')""",
}

HISTORICAL_ANNOTATIONS = ("mrdb_status", "mrdb_clade_id", "mrdb_func_class", "mrdb_evidence_level")
LEGACY_ARCHIVES = {
    "release_metadata": "legacy_release_metadata",
    "data_dictionary": "legacy_data_dictionary",
}
LEGACY_NAMES = {
    "env_record": "env_sequence",
    "occurrence": "env_protein",
    "genome": "env_genome",
    "scan_parameter": "scan_parameter",
    "mrdb_annotation_history": "env_sequence",
    **{archive: name for name, archive in LEGACY_ARCHIVES.items()},
}


def add_data(b):
    b.add("env_record", """
        env_acc TEXT PRIMARY KEY, seq_sha256 TEXT NOT NULL UNIQUE, scan_seq_id TEXT, n_proteins INTEGER,
        prefilter_class TEXT, release_mrdb_acc TEXT, sequence TEXT NOT NULL, membership_score REAL,
        membership_category TEXT, provisional_status TEXT, typei_detected_070 INTEGER CHECK (typei_detected_070 IN (0, 1)),
        novel_family_hit TEXT, novel_family_evalue REAL, pf01036_bits REAL,
        has_retinal_lysine INTEGER CHECK (has_retinal_lysine IN (0, 1)), hmm_cov REAL, helixc_motif TEXT,
        motif_class TEXT, nn_mrdb_acc TEXT, nn_identity REAL, nn_clade_id TEXT, nn_func_class TEXT,
        rt003_clade_id_lg_g4 TEXT, rt003_clade_id_lg_r4 TEXT, rt003_clade_id_primary TEXT,
        rt003_clade_lwr_lg_g4 TEXT, rt003_clade_lwr_lg_r4 TEXT, rt003_clade_lwr_primary TEXT,
        rt003_clade_call_qc_lg_g4 TEXT, rt003_clade_call_qc_lg_r4 TEXT, rt003_clade_call_qc_primary TEXT,
        ht001_clade_id TEXT, ht001_clade_lwr REAL, ht001_clade_call_qc TEXT, collections TEXT,
        env_status TEXT NOT NULL, length INTEGER NOT NULL
    """, """
        SELECT env_acc, seq_sha256, scan_seq_id, n_proteins, prefilter_class, release_mrdb_acc, sequence,
               membership_score, membership_category, provisional_status,
               CASE typeI_detected_070 WHEN 'yes' THEN 1 WHEN 'no' THEN 0 ELSE typeI_detected_070 END,
               novel_family_hit, novel_family_evalue, pf01036_bits, has_retinal_lysine, hmm_cov, helixC_motif,
               motif_class, nn_mrdb_acc, nn_identity, nn_clade_id, nn_func_class,
               rt003_clade_id_LG_G4, rt003_clade_id_LG_R4, rt003_clade_id_primary,
               rt003_clade_lwr_LG_G4, rt003_clade_lwr_LG_R4, rt003_clade_lwr_primary,
               rt003_clade_call_qc_LG_G4, rt003_clade_call_qc_LG_R4, rt003_clade_call_qc_primary,
               ht001_clade_id, ht001_clade_lwr, ht001_clade_call_qc, collections, env_status, length
        FROM base.env_sequence
    """, "env_sequence")
    b.add("genome", """
        genome_collection TEXT, genome_accession TEXT, gtdb_taxonomy TEXT, gtdb_domain TEXT, gtdb_phylum TEXT,
        gtdb_class TEXT, gtdb_order TEXT, gtdb_family TEXT, gtdb_genus TEXT, gtdb_species TEXT, genome_type TEXT,
        checkm2_completeness REAL, checkm2_contamination REAL, catalogue_completeness REAL,
        catalogue_contamination REAL, is_high_quality INTEGER CHECK (is_high_quality IN (0, 1)),
        habitat_keyword TEXT, n_typei INTEGER, n_helio INTEGER, n_other INTEGER, quality_tool TEXT NOT NULL,
        PRIMARY KEY (genome_collection, genome_accession)
    """, """
        SELECT source_collection, genome, gtdb_taxonomy, gtdb_domain, gtdb_phylum, gtdb_class, gtdb_order,
               gtdb_family, gtdb_genus, gtdb_species, genome_type,
               CASE WHEN quality_tool = 'CheckM2 (GTDB R232 metadata)' THEN completeness END,
               CASE WHEN quality_tool = 'CheckM2 (GTDB R232 metadata)' THEN contamination END,
               CASE WHEN quality_tool <> 'CheckM2 (GTDB R232 metadata)' THEN completeness END,
               CASE WHEN quality_tool <> 'CheckM2 (GTDB R232 metadata)' THEN contamination END,
               is_high_quality, habitat_keyword, n_typeI, n_helio, n_other, quality_tool
        FROM base.env_genome
    """, "env_genome")
    b.add("occurrence", """
        genome_collection TEXT, protein_id TEXT, env_acc TEXT NOT NULL REFERENCES env_record(env_acc),
        genome_accession TEXT NOT NULL, contig TEXT, gene_num INTEGER, start INTEGER, end INTEGER,
        strand INTEGER CHECK (strand IN (-1, 1)),
        is_partial INTEGER NOT NULL CHECK (is_partial IN (0, 1)),
        partial_code TEXT NOT NULL CHECK (partial_code IN ('00', '01', '10', '11') AND is_partial = (partial_code <> '00')),
        contig_n_genes INTEGER, edge_dist INTEGER, prefilter_class TEXT, call TEXT,
        PRIMARY KEY (genome_collection, protein_id),
        FOREIGN KEY (genome_collection, genome_accession) REFERENCES genome (genome_collection, genome_accession)
    """, """
        SELECT source_collection, source_protein, env_acc, genome, contig, gene_num, start, end, strand,
               partial <> '00', partial, contig_n_genes, edge_dist, prefilter_class, call
        FROM base.env_protein
    """, "env_protein")
    b.add("scan_parameter", """
        genome_collection TEXT, key TEXT, value TEXT, PRIMARY KEY (genome_collection, key)
    """, "SELECT source_collection, key, value FROM base.scan_parameter", "scan_parameter")
    b.con.execute("CREATE INDEX ix_occurrence_record ON occurrence(env_acc)")
    b.con.execute("CREATE INDEX ix_occurrence_genome ON occurrence(genome_collection, genome_accession)")
    b.con.execute("CREATE INDEX ix_env_record_mrdb ON env_record(release_mrdb_acc)")


def add_history(b):
    annotations = ", ".join(HISTORICAL_ANNOTATIONS)
    has_annotation = " OR ".join(f"{column} IS NOT NULL" for column in HISTORICAL_ANNOTATIONS)
    b.add("mrdb_annotation_history", """
        env_acc TEXT PRIMARY KEY REFERENCES env_record(env_acc), mrdb_status TEXT, mrdb_clade_id TEXT,
        mrdb_func_class TEXT, mrdb_evidence_level TEXT
    """, f"SELECT env_acc, {annotations} FROM base.env_sequence WHERE {has_annotation}", "env_sequence")
    b.add("legacy_release_metadata", "key TEXT PRIMARY KEY, value TEXT",
          "SELECT * FROM base.release_metadata", "release_metadata")
    b.add("legacy_data_dictionary", DICTIONARY_DDL, "SELECT * FROM base.data_dictionary", "data_dictionary")


def legacy_query(con, name):
    """Return a v0.2.0 projection using only the new release file."""
    if name in LEGACY_ARCHIVES:
        return f"SELECT * FROM {LEGACY_ARCHIVES[name]}"
    if name in (*VIEWS, "v_env_prevalence_phylum"):
        return f"SELECT * FROM {ident(name)}"
    columns = [column for (column,) in con.execute("""
        SELECT column_name FROM legacy_data_dictionary WHERE object_name = ? ORDER BY ordinal
    """, (name,))]
    if name == "env_sequence":
        source = "env_record AS r LEFT JOIN mrdb_annotation_history AS h USING (env_acc)"
        overrides = {
            "typeI_detected_070": "CASE r.typei_detected_070 WHEN 1 THEN 'yes' WHEN 0 THEN 'no' END",
            "has_retinal_lysine": "CAST(r.has_retinal_lysine AS TEXT)",
            **{column: f"h.{column}" for column in HISTORICAL_ANNOTATIONS},
        }
        default = "r"
    elif name == "env_protein":
        source = "occurrence AS o JOIN env_record AS r USING (env_acc)"
        overrides = {
            "source_protein": "o.protein_id", "source_collection": "o.genome_collection",
            "genome": "o.genome_accession", "strand": "CAST(o.strand AS TEXT)", "partial": "o.partial_code",
            "length": "r.length", "seq_sha256": "r.seq_sha256", "release_mrdb_acc": "r.release_mrdb_acc",
        }
        default = "o"
    elif name == "env_genome":
        source = "genome AS g"
        overrides = {
            "source_collection": "g.genome_collection", "genome": "g.genome_accession",
            "completeness": "coalesce(g.checkm2_completeness, g.catalogue_completeness)",
            "contamination": "coalesce(g.checkm2_contamination, g.catalogue_contamination)",
        }
        default = "g"
    elif name == "scan_parameter":
        source = "scan_parameter AS s"
        overrides = {"source_collection": "s.genome_collection"}
        default = "s"
    else:
        raise ValueError(f"No reconstruction query for {name}")
    projection = ", ".join(
        f"{overrides.get(column, f'{default}.{ident(column.lower())}')} AS {ident(column)}"
        for column in columns
    )
    return f"SELECT {projection} FROM {source}"


def add_views(con):
    records = legacy_query(con, "env_sequence")
    for name, predicate in VIEWS.items():
        con.execute(f"CREATE VIEW {ident(name)} AS SELECT * FROM ({records}) WHERE {predicate}")
    con.execute("""
        CREATE VIEW v_env_prevalence_phylum AS
        SELECT genome_collection AS source_collection, gtdb_domain, gtdb_phylum, count(*) AS n_genomes,
               sum(is_high_quality) AS n_high_quality,
               sum(is_high_quality AND n_typei > 0) AS n_hq_with_typeI,
               sum(is_high_quality AND n_helio > 0) AS n_hq_with_helio,
               round(1.0 * sum(is_high_quality AND n_typei > 0) / nullif(sum(is_high_quality), 0), 4) AS frac_hq_with_typeI,
               round(1.0 * sum(is_high_quality AND n_helio > 0) / nullif(sum(is_high_quality), 0), 4) AS frac_hq_with_helio
        FROM genome GROUP BY 1, 2, 3
    """)


def add_metadata(b):
    b.add("release_metadata", "key TEXT PRIMARY KEY, value TEXT NOT NULL", f"""
        SELECT key, value FROM legacy_release_metadata
        WHERE key IN ('name', 'description', 'sources', 'scored_against', 'envpkg_sha256sums', 'license')
        UNION ALL VALUES ('version', '{RELEASE}'), ('schema_revision', '{SCHEMA}'),
                         ('base_release', '{BASE}'), ('base_release_sha256', '{BASE_SHA256}')
    """, "release_metadata")
    b.create("data_dictionary", DICTIONARY_DDL, "legacy_data_dictionary")

    table_descriptions = {
        "env_record": ("core", "One row per unique environmental sequence, with the published Env scan and placements."),
        "occurrence": ("core", "One row per protein detected in a scanned genome, with coordinates and Prodigal flags."),
        "genome": ("core", "One row per scanned genome, with source taxonomy, quality, habitat and rhodopsin counts."),
        "mrdb_annotation_history": ("history", "MicroRhodoDB annotations copied into the Env v0.2.0 release."),
        "legacy_release_metadata": ("history", "Release metadata as published in Env v0.2.0."),
        "legacy_data_dictionary": ("history", "Data dictionary as published in Env v0.2.0."),
        "release_metadata": ("provenance", "Release identity, schema revision, base checksum and original scan provenance."),
    }
    renamed_columns = {
        "genome_collection": "source_collection", "genome_accession": "genome", "protein_id": "source_protein",
        "partial_code": "partial",
    }
    new_definitions = {
        ("env_record", "release_mrdb_acc"): ("Core MRDB accession for an identical sequence, if linked in the scan.", "MRDB accession"),
        ("env_record", "typei_detected_070"): ("Frozen scan flag for Type-I detection at the 0.70 threshold.", "0 | 1"),
        ("env_record", "has_retinal_lysine"): ("Frozen scan flag for a retinal-binding lysine.", "0 | 1"),
        ("occurrence", "is_partial"): ("Whether Prodigal reports a protein extending past either contig end.", "0 | 1"),
        ("genome", "checkm2_completeness"): ("Genome completeness measured by CheckM2 in GTDB R232.", "%"),
        ("genome", "checkm2_contamination"): ("Genome contamination measured by CheckM2 in GTDB R232.", "%"),
        ("genome", "catalogue_completeness"): ("Genome completeness reported by the MGnify catalogue.", "%"),
        ("genome", "catalogue_contamination"): ("Genome contamination reported by the MGnify catalogue.", "%"),
    }
    old_tables = {name: (group, description) for name, group, description in b.con.execute("""
        SELECT DISTINCT object_name, object_group, object_description FROM legacy_data_dictionary
    """)}
    old_columns = {(name, column): (definition, units) for name, column, definition, units in b.con.execute("""
        SELECT object_name, lower(column_name), definition, units_or_values FROM legacy_data_dictionary
    """)}
    tables, definitions = {}, {}
    for name, kind in b.con.execute("SELECT name, type FROM sqlite_schema WHERE type IN ('table', 'view') ORDER BY name"):
        previous = LEGACY_NAMES.get(name, name)
        group, description = table_descriptions[name] if name in table_descriptions else old_tables[previous]
        if kind == "view":
            description = f"Deprecated Env v0.2.0 view. {description}"
        tables[(name,)] = {"group": group, "description": description}
        for _, column, *_ in b.con.execute(f"PRAGMA table_info({ident(name)})"):
            definition_key = (name, column)
            if definition_key in new_definitions:
                definition, units = new_definitions[definition_key]
            else:
                old_column = renamed_columns.get(column, column).lower()
                definition, units = old_columns[(previous, old_column)]
            definitions[definition_key] = {"definition": definition, "units_or_values": units}
    return build_dictionary(b.con, None, None, RELEASE, extra_tables=tables, extra_columns=definitions)


def build(base, out):
    if out.resolve() == base.resolve() or (out.exists() and out.samefile(base)):
        raise ValueError("Env output must be a different file from the frozen input")
    digest = sha256(base)
    if digest != BASE_SHA256:
        raise ValueError(f"Expected Env v{BASE} SHA-256 {BASE_SHA256}, got {digest}")
    print(f"Verified Env v{BASE} SHA-256 {digest}")

    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".env030-", dir=out.parent) as directory:
        tmp = Path(directory) / "env.sqlite"
        with closing(sqlite3.connect(tmp, uri=True)) as con:
            con.execute("PRAGMA foreign_keys = ON")
            con.execute("ATTACH DATABASE ? AS base", (readonly_uri(base),))
            con.execute("BEGIN")
            b = Build(con, print)
            add_data(b)
            add_history(b)
            add_views(con)
            column_count, object_count = add_metadata(b)
            violations = con.execute("PRAGMA main.foreign_key_check").fetchmany(10)
            if violations:
                raise ValueError(f"Foreign-key violations (first ten) {violations}")
            con.commit()
            con.execute("DETACH DATABASE base")
            con.execute("VACUUM")
            integrity = con.execute("PRAGMA integrity_check").fetchall()
            if integrity != [("ok",)]:
                raise ValueError(f"Integrity check failed: {integrity}")
        tmp.replace(out)
    print(f"Dictionary: {column_count} columns across {object_count} objects")
    print(f"Integrity and foreign keys OK. Wrote {out} ({out.stat().st_size:,} bytes), SHA-256 {sha256(out)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--out-db", type=Path, required=True)
    args = parser.parse_args()
    build(args.base, args.out_db)


if __name__ == "__main__":
    main()
