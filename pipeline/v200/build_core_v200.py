#!/usr/bin/env python3
"""Build the MicroRhodoDB v2.0.0 core SQLite from the immutable v1.7.0 release.

  1. Verify the v1.7.0 SHA-256 and attach the input read-only.
  2. Create STRICT tables and migrate records, source entries, calls and definitions.
  3. Migrate evidence, structures, phylogeny, the watchlist and genome context.
  4. Create derived views, controlled vocabularies, provenance and the data dictionary.
  5. Check integrity and foreign keys, then VACUUM and publish the finished file.
"""

import argparse
import logging
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from v200_lib import Build, build_dictionary, export_dictionary, read_definitions, readonly_uri, sha256

RELEASE = "2.0.0"
SCHEMA = "v200.1"
RELEASE_DATE = "2026-12-13"
BASE = "1.7.0"
BASE_SHA256 = "06d2bd8b50bb86c3b7652f20fd514e37cf4ab0afe445f6c378aa12ebfacd0974"
DEFINITIONS = Path(__file__).resolve().parents[2] / "curation" / "v200"


def add_records(b):
    b.add("taxon", """
        taxid INTEGER PRIMARY KEY, tax_domain TEXT, lineage TEXT
    """, """
        SELECT organism_id, tax_domain, lineage FROM (
            SELECT *, row_number() OVER (PARTITION BY organism_id ORDER BY source_acc) AS first_entry
            FROM base.protein
        ) WHERE first_entry = 1
    """, "protein", "Use the first source accession by taxid as the lineage baseline")
    b.add("taxon_gtdb", """
        taxid INTEGER PRIMARY KEY REFERENCES taxon, gtdb_release TEXT, gtdb_d TEXT, gtdb_p TEXT,
        gtdb_c TEXT, gtdb_o TEXT, gtdb_f TEXT, gtdb_g TEXT, gtdb_s TEXT, gtdb_taxonomy TEXT,
        agreement REAL, n_genomes INTEGER, match_level TEXT
    """, """
        SELECT DISTINCT organism_id, gtdb_release, gtdb_d, gtdb_p, gtdb_c, gtdb_o, gtdb_f,
                        gtdb_g, gtdb_s, gtdb_taxonomy, gtdb_agreement, gtdb_n_genomes, gtdb_match_level
        FROM base.gtdb_taxonomy
    """, "gtdb_taxonomy", "Collapse identical mappings keyed by taxid")
    # Declare both sides before inserting into the circular record/source-entry relationship.
    b.create("source_entry", """
        source_acc TEXT PRIMARY KEY, mrdb_acc TEXT NOT NULL REFERENCES record,
        source_database TEXT, source_release TEXT, protein_name TEXT, organism TEXT,
        taxid INTEGER NOT NULL REFERENCES taxon, reviewed INTEGER CHECK (reviewed IN (0, 1)),
        is_seed INTEGER CHECK (is_seed IN (0, 1)), pfam TEXT, kegg TEXT, refseq TEXT,
        is_partial INTEGER CHECK (is_partial IN (0, 1)), provenance_note TEXT, lineage_override TEXT,
        pdb_crossrefs TEXT,
        UNIQUE (mrdb_acc, source_acc)
    """, "protein, sequence_source, accession_map, taxon", "Keep the source entry and any noncanonical lineage")
    b.add("record", """
        mrdb_acc TEXT PRIMARY KEY, sequence_sha256 TEXT NOT NULL UNIQUE, sequence TEXT NOT NULL,
        length INTEGER NOT NULL, representative_source_acc TEXT NOT NULL, first_release TEXT NOT NULL,
        is_engineered INTEGER NOT NULL CHECK (is_engineered IN (0, 1)), wild_type_acc TEXT REFERENCES source_entry,
        FOREIGN KEY (mrdb_acc, representative_source_acc) REFERENCES source_entry (mrdb_acc, source_acc)
            DEFERRABLE INITIALLY DEFERRED
    """, """
        SELECT a.mrdb_acc, a.sequence_sha256, p.sequence, p.length, a.representative_source_acc,
               a.first_release, f.is_engineered, f.wild_type_acc
        FROM base.mrdb_accession a
        JOIN base.protein p ON p.source_acc = a.representative_source_acc
        JOIN base.function_evidence f USING (source_acc)
    """, "mrdb_accession, protein, function_evidence", "Select each published representative source entry")
    b.con.execute("""
        INSERT INTO source_entry
        SELECT p.source_acc, a.mrdb_acc, s.source_database, s.source_release, p.protein_name, p.organism,
               p.organism_id, p.reviewed, p.is_seed, p.pfam, p.kegg, p.refseq, s.is_partial,
               s.provenance_note, CASE WHEN p.lineage IS NOT t.lineage THEN p.lineage END, p.pdb
        FROM base.protein p JOIN base.accession_map a USING (source_acc)
        JOIN base.sequence_source s USING (source_acc) JOIN taxon t ON t.taxid = p.organism_id
        ORDER BY p.source_acc
    """)
    b.add("accession_registry", """
        accession TEXT, release_added TEXT,
        kind TEXT NOT NULL CHECK (kind IN ('record', 'source_entry')),
        status TEXT NOT NULL CHECK (status IN ('current', 'retired')),
        replaced_by TEXT, PRIMARY KEY (accession, release_added)
    """, """
        SELECT mrdb_acc, first_release, 'record', 'current', NULL FROM base.mrdb_accession
        UNION ALL
        SELECT source_acc, release_added, 'source_entry', CASE is_current WHEN 1 THEN 'current' ELSE 'retired' END, NULL
        FROM base.accession_map
    """, "accession_map, mrdb_accession", "Combine source and MRDB accessions and their first releases")


def add_definitions(b):
    b.add("status_definition", """
        status TEXT PRIMARY KEY, status_group TEXT NOT NULL, is_member INTEGER NOT NULL CHECK (is_member IN (0, 1)),
        is_candidate INTEGER NOT NULL CHECK (is_candidate IN (0, 1)), definition TEXT NOT NULL
    """, "SELECT status, status_group, is_member, is_candidate, definition FROM base.status_definition",
          "status_definition")
    b.add("func_class_definition", "func_class TEXT PRIMARY KEY, definition TEXT NOT NULL",
          "SELECT func_class, definition FROM base.func_class_definition", "func_class_definition")
    b.add("evidence_level_definition", "evidence_level TEXT PRIMARY KEY, definition TEXT NOT NULL", """
        VALUES ('E1', 'Direct experimental assay of a source entry for the record.'),
               ('E2', 'Transfer from an experimental E1 reference at at least 90% identity and 80% coverage in the same level-1 clade.'),
               ('E3', 'Concordant helix-C motif and phylogenetic clade evidence.'),
               ('E4', 'Function inferred from a motif or a documented legacy or curated rule.'),
               ('E5', 'No supported function call. This level is also assigned to candidate records by policy.')
    """, "data_dictionary (function_evidence.evidence_level)", "Enumerate the frozen evidence ladder")


def add_calls(b):
    b.add("membership", """
        mrdb_acc TEXT PRIMARY KEY REFERENCES record, membership_status TEXT NOT NULL REFERENCES status_definition,
        boundary_subtype TEXT, status_reason TEXT, membership_score REAL, architecture_class TEXT, arch_route TEXT,
        retinal_site_residue TEXT, covers_tm7 INTEGER CHECK (covers_tm7 IN (0, 1)),
        nearest_fulllength_homolog TEXT REFERENCES source_entry, homolog_identity REAL, provisional_inference TEXT
    """, """
        SELECT r.mrdb_acc, m.membership_status, m.boundary_subtype, m.status_reason, m.membership_score,
               m.architecture_class, m.arch_route, m.retinal_site_residue, m.covers_TM7,
               m.nearest_fulllength_homolog, m.homolog_identity, m.provisional_inference
        FROM record r JOIN base.membership m ON m.source_acc = r.representative_source_acc
    """, "membership, record", "Use the representative membership fields")
    b.add("function_call", """
        mrdb_acc TEXT PRIMARY KEY REFERENCES record, func_class TEXT NOT NULL REFERENCES func_class_definition,
        evidence_level TEXT NOT NULL REFERENCES evidence_level_definition, basis TEXT, helixc_motif TEXT,
        motif_class TEXT REFERENCES func_class_definition, exp_class TEXT, e2_ref TEXT REFERENCES source_entry,
        e2_identity REAL, clade_function TEXT REFERENCES func_class_definition, override_rule TEXT,
        call_conflict INTEGER CHECK (call_conflict IN (0, 1)), call_conflict_exact INTEGER CHECK (call_conflict_exact IN (0, 1)),
        call_conflict_detail TEXT
    """, """
        WITH e1_reference AS (
            SELECT p.mrdb_acc, min(f.source_acc) AS source_acc
            FROM base.function_evidence f JOIN base.protein p USING (source_acc)
            WHERE f.evidence_level = 'E1'
            GROUP BY p.mrdb_acc
        )
        SELECT r.mrdb_acc, f.func_class, e.evidence_level, e.basis, f.helixC_motif, f.motif_class,
               e.exp_class, e.e2_ref, e.e2_identity, f.clade_function, f.override_rule,
               f.call_conflict, f.call_conflict_exact, f.call_conflict_detail
        FROM record r JOIN base.function_evidence f ON f.source_acc = r.representative_source_acc
        LEFT JOIN e1_reference x ON x.mrdb_acc = r.mrdb_acc AND f.evidence_level = 'E2'
        JOIN base.function_evidence e ON e.source_acc = coalesce(x.source_acc, f.source_acc)
    """, "function_evidence, protein, record", "Use representative values and the E1 entry for mixed E1/E2 evidence fields")
    b.add("record_qc", """
        mrdb_acc TEXT PRIMARY KEY REFERENCES record, hmm_cov REAL,
        has_retinal_lysine INTEGER CHECK (has_retinal_lysine IN (0, 1)),
        complete_core INTEGER CHECK (complete_core IN (0, 1)), arch_primary TEXT
    """, """
        SELECT r.mrdb_acc, q.hmm_cov, q.has_retinal_lysine, q.complete_core, q.arch_primary
        FROM record r JOIN base.qc_feature q ON q.source_acc = r.representative_source_acc
    """, "qc_feature, record", "Use the representative QC results")
    b.add("record_architecture_flag", """
        mrdb_acc TEXT REFERENCES record, flag TEXT, PRIMARY KEY (mrdb_acc, flag)
    """, """
        SELECT r.mrdb_acc, q.flag
        FROM record r JOIN base.protein_architecture_flag q ON q.source_acc = r.representative_source_acc
    """, "protein_architecture_flag, record", "Use the representative architecture flags")
    cluster_queries = [
        f"""SELECT r.mrdb_acc, '{level}', d.{level}_cluster, d.{level}_is_rep
            FROM record r JOIN base.redundancy d ON d.source_acc = r.representative_source_acc"""
        for level in ("std_90", "intermediate", "backbone")
    ]
    b.add("cluster_membership", """
        mrdb_acc TEXT REFERENCES record, level TEXT CHECK (level IN ('std_90', 'intermediate', 'backbone')),
        cluster_id TEXT, is_representative INTEGER CHECK (is_representative IN (0, 1)),
        PRIMARY KEY (mrdb_acc, level)
    """, " UNION ALL ".join(cluster_queries), "redundancy, record", "Unpivot the representative non-exact clusters")
    b.add("novel_family_flag", """
        mrdb_acc TEXT PRIMARY KEY REFERENCES record, novel_family_hit TEXT, family_evalue REAL,
        family_bits REAL, pf01036_bits REAL
    """, """
        SELECT r.mrdb_acc, f.novel_family_hit, f.family_evalue, f.family_bits, f.pf01036_bits
        FROM record r JOIN base.novel_family_flag f ON f.source_acc = r.representative_source_acc
    """, "novel_family_flag, record", "Use the representative family-HMM result")


def add_experiments(b):
    b.add("characterized_entry", """
        source_acc TEXT PRIMARY KEY REFERENCES source_entry, protein_label TEXT, exp_class TEXT,
        exp_class_basis TEXT, mapping_identity TEXT, e1_eligible INTEGER CHECK (e1_eligible IN (0, 1)),
        e1_exclusion_reason TEXT, curation_note TEXT
    """, """
        SELECT source_acc, protein_label, exp_class, exp_class_basis, mapping_identity, e1_eligible,
               e1_exclusion_reason, coalesce(v160_curation_note, v150_curation_note)
        FROM base.characterized_protein
    """, "characterized_protein")
    b.add("measurement", """
        measurement_id INTEGER PRIMARY KEY, source_acc TEXT NOT NULL REFERENCES characterized_entry,
        property TEXT NOT NULL, value_text TEXT, value_num REAL, unit TEXT, conditions TEXT,
        assay_type TEXT, evidence_basis TEXT, snippet TEXT, source_pmid TEXT
    """, """
        WITH published_assertion AS (
            SELECT assertion_id, source_acc, assertion,
                   CASE WHEN count(DISTINCT evidence_basis) = 1 THEN min(evidence_basis) END AS evidence_basis,
                   CASE WHEN count(DISTINCT snippet) = 1 THEN min(snippet) END AS snippet
            FROM base.assertion_publication
            GROUP BY assertion_id, source_acc, assertion
        ), observations AS (
            SELECT a.source_acc, fields.property,
                   CASE fields.property WHEN 'transported_ion' THEN a.transported_ion
                                        WHEN 'transport_direction' THEN a.transport_direction END AS value_text,
                   NULL AS value_num, NULL AS unit, NULL AS conditions, a.assay_type,
                   p.evidence_basis, p.snippet, NULL AS source_pmid, a.assertion_id AS source_order
            FROM base.tier_a_assertion a JOIN published_assertion p USING (assertion_id)
            CROSS JOIN (SELECT 'transported_ion' AS property UNION ALL SELECT 'transport_direction') fields
            WHERE CASE fields.property WHEN 'transported_ion' THEN a.transported_ion
                                       WHEN 'transport_direction' THEN a.transport_direction END <> ''
            UNION ALL
            SELECT c.source_acc, fields.property,
                   CASE fields.property WHEN 'function_class' THEN c.exp_class
                                        WHEN 'transported_ion' THEN c.ion
                                        WHEN 'transport_direction' THEN c.direction
                                        WHEN 'photocycle' THEN c.photocycle_note END,
                   CASE WHEN fields.property = 'lambda_max' THEN c.lambda_max_nm END,
                   CASE WHEN fields.property = 'lambda_max' THEN 'nm' END,
                   CASE WHEN fields.property = 'lambda_max' THEN c.lambda_max_conditions END,
                   c.assay_type, c.evidence_basis, c.snippet,
                   CASE WHEN fields.property = 'lambda_max' THEN c.lambda_max_source_pmid END, 0
            FROM base.characterized_protein c
            CROSS JOIN (SELECT 'function_class' AS property UNION ALL SELECT 'transported_ion'
                        UNION ALL SELECT 'transport_direction' UNION ALL SELECT 'lambda_max'
                        UNION ALL SELECT 'photocycle') fields
            WHERE CASE fields.property WHEN 'function_class' THEN c.exp_class
                                       WHEN 'transported_ion' THEN c.ion
                                       WHEN 'transport_direction' THEN c.direction
                                       WHEN 'photocycle' THEN c.photocycle_note
                                       WHEN 'lambda_max' THEN c.lambda_max_nm END NOT IN ('', 'NA')
        )
        SELECT p.assertion_id, p.source_acc,
               CASE WHEN e.evidence_subtype = 'A-B' THEN 'photocycle'
                    WHEN e.evidence_subtype = 'A-S' THEN 'structure_function_assay'
                    WHEN p.assertion = 'lambda-max / spectral value (compilation)' THEN 'lambda_max'
                    ELSE 'function_class' END,
               coalesce(a.assertion, p.assertion), NULL, NULL, NULL, a.assay_type, p.evidence_basis, p.snippet, NULL
        FROM published_assertion p
        LEFT JOIN base.tier_a_assertion a USING (assertion_id)
        LEFT JOIN base.tier_a_evidence e USING (assertion_id)
        UNION ALL
        SELECT (SELECT max(assertion_id) FROM published_assertion)
                   + row_number() OVER (ORDER BY source_acc, property, source_order),
               source_acc, property, value_text, value_num, unit, conditions, assay_type, evidence_basis, snippet, source_pmid
        FROM observations
    """, "characterized_protein, tier_a_evidence, tier_a_assertion, assertion_publication",
          "Keep publication-linked assertion IDs and unpivot structured experimental observations")
    b.add("publication", """
        publication_id INTEGER PRIMARY KEY, doi TEXT, pmid INTEGER, title TEXT, journal TEXT, year INTEGER
    """, "SELECT publication_id, doi, pmid, title, journal, year FROM base.publication", "publication")
    b.add("measurement_publication", """
        measurement_id INTEGER REFERENCES measurement, publication_id INTEGER REFERENCES publication,
        link_role TEXT, verdict TEXT, snippet TEXT, snippet_verified INTEGER CHECK (snippet_verified IN (0, 1)),
        is_active INTEGER CHECK (is_active IN (0, 1)), counts_as_support INTEGER CHECK (counts_as_support IN (0, 1)),
        curator_decision TEXT, curator_note TEXT, decided_by TEXT, decided_at TEXT, caveat TEXT,
        evidence_basis TEXT, assertion_override TEXT, PRIMARY KEY (measurement_id, publication_id)
    """, """
        SELECT l.assertion_id, l.publication_id, l.link_role, l.verdict, l.snippet, l.snippet_verified_in_retrieved_text,
               l.is_active, l.counts_as_support, l.curator_decision, l.curator_note, l.decided_by, l.decided_at, l.caveat,
               l.evidence_basis, CASE WHEN l.assertion IS NOT m.value_text THEN l.assertion END
        FROM base.assertion_publication l JOIN measurement m ON m.measurement_id = l.assertion_id
    """, "assertion_publication, measurement, publication")
    b.add("seed", """
        source_acc TEXT PRIMARY KEY REFERENCES source_entry, subfamily TEXT, func_class TEXT
    """, "SELECT acc, subfamily, func_class FROM base.seed", "seed")


def add_structures(b):
    b.add("residue_feature", """
        mrdb_acc TEXT REFERENCES record, ref_system TEXT CHECK (ref_system = 'BR'), ref_position INTEGER,
        residue TEXT, seq_position INTEGER, pf01036_match_state INTEGER, PRIMARY KEY (mrdb_acc, ref_system, ref_position)
    """, """
        SELECT r.mrdb_acc, 'BR', p.br_position, p.residue, p.seq_position, p.pf01036_match_state
        FROM record r JOIN base.retinal_pocket p ON p.source_acc = r.representative_source_acc
    """, "retinal_pocket, record", "Use representative pocket residues in bacteriorhodopsin numbering")
    b.add("afdb_model", """
        source_acc TEXT PRIMARY KEY REFERENCES source_entry, model_id TEXT, status TEXT, version INTEGER,
        global_plddt REAL, seq_match INTEGER CHECK (seq_match IN (0, 1)), seq_start INTEGER, seq_end INTEGER,
        model_url TEXT, model_created TEXT
    """, """
        SELECT source_acc, model_id, status, version, global_plddt, seq_match, seq_start, seq_end, model_url, model_created
        FROM base.afdb_model
    """, "afdb_model")
    b.add("afdb_residue_plddt", """
        source_acc TEXT REFERENCES afdb_model, ref_position INTEGER, plddt REAL NOT NULL,
        PRIMARY KEY (source_acc, ref_position)
    """, """
        SELECT source_acc, br_position, afdb_plddt FROM base.retinal_pocket WHERE afdb_plddt IS NOT NULL
    """, "retinal_pocket, afdb_model", "Keep per-source-entry pLDDT observations with scores")
    b.add("pdb_structure", """
        pdb_id TEXT PRIMARY KEY, method TEXT, resolution REAL, title TEXT, ligands TEXT,
        has_retinal INTEGER CHECK (has_retinal IN (0, 1)), year INTEGER
    """, "SELECT pdb_id, method, resolution, title, ligands, has_retinal, year FROM base.pdb_structure",
          "pdb_structure")
    b.add("source_entry_pdb", """
        source_acc TEXT REFERENCES source_entry, pdb_id TEXT REFERENCES pdb_structure, PRIMARY KEY (source_acc, pdb_id)
    """, "SELECT source_acc, pdb_id FROM base.protein_pdb", "protein_pdb")
    b.add("source_entry_structure", """
        source_acc TEXT PRIMARY KEY REFERENCES source_entry, fusion_type TEXT, fusion_partner_domains TEXT,
        representative_pdb_id TEXT,
        FOREIGN KEY (source_acc, representative_pdb_id) REFERENCES source_entry_pdb (source_acc, pdb_id)
    """, """
        SELECT source_acc, fusion_type, fusion_partner_domains, rep_pdb_id FROM base.structure
    """, "structure", "Keep frozen source-level annotations and the representative PDB choice")
    b.add("predicted_structure", """
        mrdb_acc TEXT REFERENCES record, method TEXT, mean_plddt REAL, pdb_file TEXT, note TEXT,
        subfamily TEXT, PRIMARY KEY (mrdb_acc, method)
    """, """
        SELECT r.mrdb_acc, s.method, s.mean_plddt, s.pdb_file, s.note, s.subfamily
        FROM base.predicted_structure s JOIN record r ON r.representative_source_acc = s.source_acc
    """, "predicted_structure, record", "Rekey predicted models from each representative to its record")


def add_phylogeny(b):
    b.add("tree", """
        tree_id TEXT PRIMARY KEY, method TEXT, model TEXT, log_likelihood REAL, checksum TEXT, role TEXT,
        unrooted INTEGER CHECK (unrooted IN (0, 1)), note TEXT
    """, """
        SELECT tree_id, method, model, log_likelihood, treefile_md5, status, unrooted, note
        FROM base.reference_tree WHERE tree_id IN ('MR_RT_003', 'MR_RT_004')
    """, "reference_tree", "Keep the canonical and supplementary trees")
    b.add("tree_node", """
        tree_id TEXT REFERENCES tree, node_id TEXT, kind TEXT NOT NULL, label TEXT, source_acc TEXT REFERENCES source_entry,
        tip_accession TEXT, sh_alrt REAL, ufboot REAL, branch_length REAL,
        PRIMARY KEY (tree_id, node_id), UNIQUE (tree_id, tip_accession)
    """, """
        SELECT t.tree_id, n.node_id, n.kind, n.label, s.source_acc, n.source_acc, n.sh_alrt, n.ufboot, n.branch_length
        FROM tree t JOIN base.tree_node n USING (tree_id) LEFT JOIN source_entry s USING (source_acc)
    """, "tree_node, tree, source_entry", "Keep tree-local node IDs and preserve external tip accessions")
    b.add("tree_edge", """
        tree_id TEXT REFERENCES tree, edge_id TEXT, parent_node TEXT NOT NULL, child_node TEXT NOT NULL, length REAL,
        PRIMARY KEY (tree_id, edge_id),
        FOREIGN KEY (tree_id, parent_node) REFERENCES tree_node (tree_id, node_id),
        FOREIGN KEY (tree_id, child_node) REFERENCES tree_node (tree_id, node_id)
    """, """
        SELECT t.tree_id, e.edge_id, e.parent_node, e.child_node, e.length
        FROM tree t JOIN base.tree_edge e USING (tree_id)
    """, "tree_edge, tree")
    b.add("clade", """
        clade_id TEXT PRIMARY KEY, tree_id TEXT NOT NULL REFERENCES tree, scheme TEXT, level INTEGER,
        parent_clade_id TEXT, parent_label TEXT, name TEXT, naming_basis TEXT, name_basis_type TEXT,
        ufboot REAL, sh_alrt REAL, jaccard_run2 REAL, jaccard_run3 REAL, jaccard_midpoint_rooting REAL,
        min_cross_replicate_jaccard REAL, UNIQUE (tree_id, clade_id),
        FOREIGN KEY (tree_id, parent_clade_id) REFERENCES clade (tree_id, clade_id)
    """, """
        SELECT c.clade_id, c.tree_id, c.scheme, c.level, p.clade_id,
               CASE WHEN p.clade_id IS NULL THEN c.parent_clade_id END,
               c.name, c.naming_basis, c.name_basis_type, c.ufboot, c.sh_alrt, c.jaccard_run2,
               c.jaccard_run3, c.jaccard_midpoint_rooting, c.min_cross_replicate_jaccard
        FROM tree t JOIN base.clade c USING (tree_id)
        LEFT JOIN base.clade p ON p.tree_id = c.tree_id AND p.clade_id = c.parent_clade_id
    """, "clade, tree", "Split the backbone parent label from formal clade references")
    b.add("clade_tip", """
        tree_id TEXT REFERENCES tree, source_acc TEXT, clade_id TEXT, subclade_id TEXT, clade_label TEXT,
        PRIMARY KEY (tree_id, source_acc),
        FOREIGN KEY (tree_id, source_acc) REFERENCES tree_node (tree_id, tip_accession),
        FOREIGN KEY (tree_id, clade_id) REFERENCES clade (tree_id, clade_id),
        FOREIGN KEY (tree_id, subclade_id) REFERENCES clade (tree_id, clade_id)
    """, """
        SELECT t.tree_id, t.source_acc, c.clade_id, t.subclade_id,
               CASE WHEN c.clade_id IS NULL THEN t.clade_id END
        FROM tree x JOIN base.clade_tip t USING (tree_id)
        LEFT JOIN clade c ON c.tree_id = t.tree_id AND c.clade_id = t.clade_id
    """, "clade_tip, clade, tree", "Keep all clade tips, including external accessions and the backbone label")
    add_clade_assignments(b)
    b.add("clade_function_consensus", """
        level TEXT, group_id TEXT REFERENCES clade, n_records INTEGER, n_e1 INTEGER,
        top_frac REAL, consensus_status TEXT, clade_function TEXT REFERENCES func_class_definition,
        e1_classes TEXT, PRIMARY KEY (level, group_id)
    """, """
        SELECT level, group_id, n_records, n_E1, top_frac, consensus_status, clade_function, E1_classes
        FROM base.clade_function_consensus
    """, "clade_function_consensus")
    b.add("clade_crosswalk", """
        clade_id TEXT REFERENCES clade, scheme TEXT, other_id TEXT, n_shared INTEGER,
        frac_of_mr_cld3 REAL, frac_of_other REAL, level TEXT, parent_clade_id TEXT REFERENCES clade,
        other_clade_id TEXT REFERENCES clade, PRIMARY KEY (clade_id, scheme, other_id)
    """, """
        SELECT x.clade_id, x.scheme, x.other_id, x.n_shared, x.frac_of_mr_cld3, x.frac_of_other, x.level,
               x.parent_clade_id, c.clade_id
        FROM base.clade_crosswalk x LEFT JOIN clade c ON c.scheme = x.scheme AND c.clade_id = x.other_id
    """, "clade_crosswalk, clade", "Link formal core clades and keep legacy and external target IDs")


def add_clade_assignments(b):
    b.add("clade_assignment", """
        mrdb_acc TEXT REFERENCES record, tree_id TEXT REFERENCES tree, model TEXT, basis TEXT NOT NULL,
        clade_id TEXT, subclade_id TEXT, clade_lwr REAL, subclade_lwr REAL, best_edge TEXT, best_lwr REAL,
        best_pendant REAL, n_credible95 INTEGER, lwr_weighted_pendant REAL, clade_call TEXT, subclade_call TEXT,
        placement_qc TEXT, clade_call_qc TEXT, placement_qc_flag TEXT, is_current INTEGER CHECK (is_current IN (0, 1)),
        clade_label TEXT, subclade_label TEXT, placement_clade_id TEXT, placement_clade_label TEXT,
        placement_subclade_id TEXT, PRIMARY KEY (mrdb_acc, tree_id, model),
        FOREIGN KEY (tree_id, clade_id) REFERENCES clade (tree_id, clade_id),
        FOREIGN KEY (tree_id, subclade_id) REFERENCES clade (tree_id, clade_id),
        FOREIGN KEY (tree_id, best_edge) REFERENCES tree_edge (tree_id, edge_id),
        FOREIGN KEY (tree_id, placement_clade_id) REFERENCES clade (tree_id, clade_id),
        FOREIGN KEY (tree_id, placement_subclade_id) REFERENCES clade (tree_id, clade_id)
    """, """
        WITH assignment_key AS (
            SELECT r.mrdb_acc, r.representative_source_acc AS source_acc, p.tree_id, p.model_tag AS model
            FROM record r JOIN base.placement p ON p.source_acc = r.representative_source_acc
            JOIN tree t ON t.tree_id = p.tree_id
            UNION
            SELECT s.mrdb_acc, n.source_acc, n.tree_id, 'Q_pfam_F_R9'
            FROM tree_node n JOIN source_entry s USING (source_acc)
            JOIN record r ON r.representative_source_acc = s.source_acc
            WHERE n.kind = 'tip'
        ), assignments AS (
            SELECT k.*,
                   coalesce(rc.source, CASE WHEN ct.source_acc IS NOT NULL THEN 'reference_tip'
                                            WHEN n.source_acc IS NOT NULL THEN 'outgroup_tip'
                                            ELSE 'placement' END) AS basis,
                   CASE WHEN rc.source_acc IS NOT NULL THEN rc.clade_id
                        WHEN ct.source_acc IS NOT NULL THEN coalesce(ct.clade_id, ct.clade_label)
                        ELSE p.clade_id END AS raw_clade_id,
                   CASE WHEN rc.source_acc IS NOT NULL THEN rc.subclade_id
                        WHEN ct.source_acc IS NOT NULL THEN ct.subclade_id
                        ELSE p.subclade_id END AS raw_subclade_id,
                   CASE WHEN rc.source_acc IS NOT NULL THEN rc.clade_lwr ELSE p.clade_lwr END AS clade_lwr,
                   p.subclade_lwr, p.best_edge, p.best_lwr, p.best_pendant, p.n_credible95, p.lwr_weighted_pendant,
                   CASE WHEN rc.source_acc IS NOT NULL THEN rc.clade_call ELSE p.clade_call END AS clade_call,
                   p.subclade_call, p.placement_qc, p.clade_call_qc, rc.placement_qc_flag,
                   CASE WHEN k.tree_id = 'MR_RT_003' AND k.model = 'Q_pfam_F_R9' THEN 1 ELSE 0 END AS is_current,
                   p.clade_id AS raw_placement_clade_id, p.subclade_id AS placement_subclade_id
            FROM assignment_key k
            LEFT JOIN base.placement p ON (p.source_acc, p.tree_id, p.model_tag) = (k.source_acc, k.tree_id, k.model)
            LEFT JOIN base.record_clade rc ON rc.source_acc = k.source_acc
                AND k.tree_id = 'MR_RT_003' AND k.model = 'Q_pfam_F_R9'
            LEFT JOIN tree_node n ON (n.source_acc, n.tree_id) = (k.source_acc, k.tree_id) AND k.model = 'Q_pfam_F_R9'
            LEFT JOIN clade_tip ct ON (ct.source_acc, ct.tree_id) = (n.tip_accession, n.tree_id)
        )
        SELECT a.mrdb_acc, a.tree_id, a.model, a.basis, c.clade_id, sc.clade_id, a.clade_lwr, a.subclade_lwr,
               a.best_edge, a.best_lwr, a.best_pendant, a.n_credible95, a.lwr_weighted_pendant, a.clade_call,
               a.subclade_call, a.placement_qc, a.clade_call_qc, a.placement_qc_flag, a.is_current,
               CASE WHEN c.clade_id IS NULL THEN a.raw_clade_id END,
               CASE WHEN sc.clade_id IS NULL THEN a.raw_subclade_id END,
               pc.clade_id, CASE WHEN pc.clade_id IS NULL THEN a.raw_placement_clade_id END, a.placement_subclade_id
        FROM assignments a
        LEFT JOIN clade c ON (c.tree_id, c.clade_id) = (a.tree_id, a.raw_clade_id)
        LEFT JOIN clade sc ON (sc.tree_id, sc.clade_id) = (a.tree_id, a.raw_subclade_id)
        LEFT JOIN clade pc ON (pc.tree_id, pc.clade_id) = (a.tree_id, a.raw_placement_clade_id)
    """, "placement, record_clade, record, tree_node, clade_tip",
          "Combine each representative's placements and tip calls, keeping the placement and curated clade labels")


def add_watchlist(b):
    b.add("foldseek_query", """
        query_id TEXT PRIMARY KEY, family TEXT, source_id TEXT, chain TEXT, residue_range TEXT, title TEXT,
        retrieved_at_utc TEXT
    """, "SELECT query_id, family, source_id, chain, residue_range, title, retrieved_at_utc FROM base.foldseek_query",
          "foldseek_query")
    b.add("foldseek_hit", """
        target_id TEXT PRIMARY KEY, source_db TEXT, length INTEGER, architecture TEXT,
        best_query TEXT REFERENCES foldseek_query, best_query_family TEXT, best_bits REAL, best_evalue REAL,
        best_prob REAL, her_bits REAL, nearest_corpus_acc TEXT REFERENCES record, nearest_corpus_pid REAL,
        nearest_corpus_qcov REAL, helixc_motif_pairwise_br TEXT, retinal_k_pairwise_br_unverified TEXT,
        pf01036_hmmsearch_evalue TEXT, taxonomy TEXT, scorer_membership_score REAL, scorer_provisional_status TEXT,
        scorer_typei_detected_070 INTEGER CHECK (scorer_typei_detected_070 IN (0, 1)),
        scorer_has_retinal_lysine INTEGER CHECK (scorer_has_retinal_lysine IN (0, 1)), family_flag TEXT,
        family_flag_bits REAL, scorer_pf01036_bits REAL, scorer_nn_source_acc TEXT REFERENCES source_entry,
        scorer_nn_identity REAL, scorer_nn_clade_id TEXT REFERENCES clade, watchlist_tier TEXT,
        sequence TEXT, to_watchlist INTEGER CHECK (to_watchlist IN (0, 1)), nearest_corpus_label TEXT
    """, """
        SELECT target_id, source_db, h.length, architecture, best_query, best_query_family, best_bits, best_evalue,
               best_prob, her_bits, r.mrdb_acc, nearest_corpus_pid, nearest_corpus_qcov,
               helixC_motif_pairwise_BR, retinal_K_pairwise_BR_unverified, pf01036_hmmsearch_evalue, taxonomy,
               scorer_membership_score, scorer_provisional_status,
               CASE scorer_typeI_detected_070 WHEN 'yes' THEN 1 WHEN 'no' THEN 0 ELSE scorer_typeI_detected_070 END,
               scorer_has_retinal_lysine, family_flag, family_flag_bits, scorer_pf01036_bits, scorer_nn_source_acc,
               scorer_nn_identity, scorer_nn_clade_id, watchlist_tier, h.sequence, to_watchlist,
               CASE WHEN r.mrdb_acc IS NULL THEN h.nearest_corpus_acc END
        FROM base.foldseek_hit h LEFT JOIN record r ON r.mrdb_acc = h.nearest_corpus_acc
    """, "foldseek_hit, foldseek_query, record, source_entry, clade")
    b.add("watchlist_candidate", """
        family TEXT, source_db TEXT, query_accession TEXT REFERENCES foldseek_query, resolved_accession TEXT,
        identifier TEXT REFERENCES foldseek_hit, description TEXT, species TEXT, taxonomy_id INTEGER,
        architecture TEXT, score REAL, evalue REAL, seq_length INTEGER,
        has_retinal_k INTEGER CHECK (has_retinal_k IN (0, 1)), mapali_window TEXT,
        PRIMARY KEY (family, source_db, query_accession, identifier)
    """, """
        SELECT family, source_db, query_accession, resolved_accession, identifier, description, species, taxonomy_id,
               architecture, score, evalue, seq_length, has_retinalK, mapali_window
        FROM base.novel_family_candidate
    """, "novel_family_candidate, foldseek_query, foldseek_hit", "Keep each distinct target within a query")


def add_genomes(b):
    b.add("genome", """
        genome_collection TEXT, genome_accession TEXT, gtdb_taxonomy TEXT, gtdb_domain TEXT, gtdb_phylum TEXT,
        gtdb_class TEXT, gtdb_order TEXT, gtdb_family TEXT, gtdb_genus TEXT, gtdb_species TEXT, genome_type TEXT,
        checkm2_completeness REAL, checkm2_contamination REAL, is_high_quality INTEGER CHECK (is_high_quality IN (0, 1)),
        habitat_keyword TEXT, n_typei INTEGER, n_helio INTEGER, n_other INTEGER,
        PRIMARY KEY (genome_collection, genome_accession)
    """, """
        SELECT genome_collection, genome_accession, gtdb_taxonomy, gtdb_domain, gtdb_phylum, gtdb_class,
               gtdb_order, gtdb_family, gtdb_genus, gtdb_species, genome_type, checkm2_completeness,
               checkm2_contamination, is_high_quality, habitat_keyword, n_typeI, n_helio, n_other
        FROM base.species_rhodopsin_profile
    """, "species_rhodopsin_profile")
    b.add("occurrence", """
        genome_collection TEXT, protein_id TEXT, mrdb_acc TEXT NOT NULL REFERENCES record,
        genome_accession TEXT NOT NULL, contig TEXT, gene_num INTEGER, start INTEGER, end INTEGER, strand INTEGER,
        is_partial INTEGER CHECK (is_partial IN (0, 1)), contig_n_genes INTEGER, edge_dist INTEGER, match_basis TEXT,
        PRIMARY KEY (genome_collection, protein_id),
        FOREIGN KEY (genome_collection, genome_accession) REFERENCES genome (genome_collection, genome_accession)
    """, """
        SELECT genome_collection, protein_id, mrdb_acc, genome_accession, contig, gene_num, start, end, strand,
               CASE WHEN partial = '00' THEN 0 ELSE partial END, contig_n_genes, edge_dist, match_basis
        FROM base.genome_occurrence
    """, "genome_occurrence, genome, record", "Normalize the frozen '00' completeness flag and link genome metadata")
    b.add("scan_parameter", """
        genome_collection TEXT, key TEXT, value TEXT, PRIMARY KEY (genome_collection, key)
    """, "SELECT genome_collection, key, value FROM base.env_scan_parameter", "env_scan_parameter")


def add_views(b):
    b.con.execute("""
        CREATE VIEW structure AS
        WITH pdb_counts AS (
            SELECT l.source_acc, count(*) AS n_pdb_structures, sum(p.has_retinal) AS n_structures_with_retinal
            FROM source_entry_pdb l JOIN pdb_structure p USING (pdb_id) GROUP BY l.source_acc
        ), best_resolution AS (
            SELECT l.source_acc, p.pdb_id, p.resolution,
                   row_number() OVER (
                       PARTITION BY l.source_acc
                       ORDER BY p.resolution, p.pdb_id IS NOT s.representative_pdb_id, p.pdb_id
                   ) AS rank
            FROM source_entry_pdb l JOIN pdb_structure p USING (pdb_id)
            JOIN source_entry_structure s USING (source_acc)
            WHERE p.resolution IS NOT NULL
        )
        SELECT s.source_acc, q.arch_primary, s.fusion_type, s.fusion_partner_domains,
               CAST(n.n_pdb_structures IS NOT NULL AS INTEGER) AS has_experimental_structure, n.n_pdb_structures,
               p.pdb_id AS rep_pdb_id, p.method AS rep_method, p.resolution AS rep_resolution_a,
               p.has_retinal AS rep_has_retinal, n.n_structures_with_retinal, b.pdb_id AS highest_res_pdb_id,
               b.resolution AS highest_res_a
        FROM source_entry_structure s JOIN source_entry e USING (source_acc) JOIN record_qc q USING (mrdb_acc)
        LEFT JOIN pdb_counts n USING (source_acc)
        LEFT JOIN pdb_structure p ON p.pdb_id = s.representative_pdb_id
        LEFT JOIN best_resolution b ON b.source_acc = s.source_acc AND b.rank = 1
    """)
    # The historical Python code added the scores left to right, then rounded to two decimal places.
    # SQLite SUM uses a compensated accumulator. For the midpoint comparison split the binary mean
    # at 2^40 to compare to the exact decimal threshold without rounding the threshold to a REAL.
    b.con.execute("""
        CREATE VIEW retinal_pocket_summary AS
        WITH RECURSIVE pocket AS (
            SELECT mrdb_acc, group_concat(residue, '' ORDER BY ref_position) AS pocket_string_br,
                   sum(residue <> '-') AS n_pocket_observed
            FROM residue_feature WHERE ref_system = 'BR' GROUP BY mrdb_acc
        ), scores AS (
            SELECT source_acc, plddt, row_number() OVER (PARTITION BY source_acc ORDER BY ref_position) AS pos,
                   count(*) OVER (PARTITION BY source_acc) AS n
            FROM afdb_residue_plddt
        ), running AS (
            SELECT source_acc, pos, n, plddt AS total, plddt AS minimum FROM scores WHERE pos = 1
            UNION ALL
            SELECT r.source_acc, s.pos, r.n, r.total + s.plddt, min(r.minimum, s.plddt)
            FROM running r JOIN scores s ON s.source_acc = r.source_acc AND s.pos = r.pos + 1
        ), means AS (
            SELECT source_acc, minimum, total / n AS mean FROM running WHERE pos = n
        ), cent AS (
            SELECT *, CAST(mean * 100 AS INTEGER) AS cents, CAST(mean * 1099511627776 AS INTEGER) AS high
            FROM means
        ), distance_from_midpoint AS (
            SELECT *, (200 * high - (2 * cents + 1) * 1099511627776)
                       + ((mean * 1099511627776 - high) * 200) AS distance
            FROM cent
        )
        SELECT s.source_acc, p.pocket_string_br, p.n_pocket_observed,
               CAST(m.status = 'ok' AS INTEGER) AS has_afdb_model,
               (d.cents + (d.distance > 0 OR (d.distance = 0 AND d.cents % 2 = 1))) / 100.0 AS pocket_mean_plddt,
               d.minimum AS pocket_min_plddt
        FROM source_entry s JOIN pocket p USING (mrdb_acc) JOIN afdb_model m USING (source_acc)
        LEFT JOIN distance_from_midpoint d USING (source_acc)
    """)
    b.con.execute("""
        CREATE VIEW v_prevalence_phylum AS
        SELECT genome_collection, gtdb_domain, gtdb_phylum, count(*) AS n_species,
               sum(is_high_quality) AS n_high_quality,
               sum(is_high_quality AND n_typei > 0) AS n_hq_with_typei,
               sum(is_high_quality AND n_helio > 0) AS n_hq_with_helio,
               round(1.0 * sum(is_high_quality AND n_typei > 0) / nullif(sum(is_high_quality), 0), 4) AS frac_hq_with_typei,
               round(1.0 * sum(is_high_quality AND n_helio > 0) / nullif(sum(is_high_quality), 0), 4) AS frac_hq_with_helio,
               sum(n_typei > 0) AS n_with_typei_any_quality, sum(n_helio > 0) AS n_with_helio_any_quality
        FROM genome GROUP BY genome_collection, gtdb_domain, gtdb_phylum
    """)
    b.con.execute("""
        CREATE VIEW v_record_counts AS
        SELECT count(*) AS n_records, sum(is_engineered = 0) AS n_counted_records,
               sum(is_engineered) AS n_engineered_records, sum(n_entries) AS n_source_entries,
               sum(CASE WHEN is_engineered = 0 THEN n_entries ELSE 0 END) AS n_counted_source_entries,
               sum(CASE WHEN is_engineered = 1 THEN n_entries ELSE 0 END) AS n_engineered_source_entries
        FROM record JOIN (SELECT mrdb_acc, count(*) AS n_entries FROM source_entry GROUP BY mrdb_acc) USING (mrdb_acc)
    """)
    b.con.execute("""
        CREATE VIEW v_clade_counts AS
        WITH tips AS (
            SELECT clade_id, count(*) AS n_tips FROM (
                SELECT clade_id FROM clade_tip UNION ALL SELECT subclade_id FROM clade_tip
            ) GROUP BY clade_id
        ), assigned AS (
            SELECT clade_id, count(*) AS n_records_assigned, sum(f.evidence_level = 'E1') AS n_e1 FROM (
                SELECT clade_id, mrdb_acc FROM clade_assignment WHERE model = 'Q_pfam_F_R9'
                UNION
                SELECT subclade_id, mrdb_acc FROM clade_assignment WHERE model = 'Q_pfam_F_R9'
            ) JOIN function_call f USING (mrdb_acc) GROUP BY clade_id
        )
        SELECT c.clade_id, coalesce(t.n_tips, 0) AS n_tips,
               coalesce(a.n_records_assigned, 0) AS n_records_assigned, coalesce(a.n_e1, 0) AS n_e1
        FROM clade c LEFT JOIN tips t USING (clade_id) LEFT JOIN assigned a USING (clade_id)
    """)
    b.con.execute("""
        CREATE VIEW v_status_counts AS
        SELECT s.status, count(m.mrdb_acc) AS n_records_incl_engineered,
               sum(CASE WHEN r.is_engineered = 0 THEN 1 ELSE 0 END) AS n_records
        FROM status_definition s LEFT JOIN membership m ON m.membership_status = s.status
        LEFT JOIN record r USING (mrdb_acc) GROUP BY s.status
    """)
    b.con.execute("""
        CREATE VIEW v_func_class_counts AS
        SELECT s.func_class, count(f.mrdb_acc) AS n_records_incl_engineered,
               sum(CASE WHEN r.is_engineered = 0 THEN 1 ELSE 0 END) AS n_records
        FROM func_class_definition s LEFT JOIN function_call f USING (func_class)
        LEFT JOIN record r USING (mrdb_acc) GROUP BY s.func_class
    """)


# IDs, free-text annotations and external taxonomies are outside the release vocabulary.
# Definition-table references (for example membership.membership_status) use their own tables.
CONTROLLED = {
    "accession_registry": "kind status",
    "source_entry": "source_database source_release",
    "taxon": "tax_domain",
    "taxon_gtdb": "gtdb_release match_level",
    "status_definition": "status_group",
    "membership": "boundary_subtype status_reason architecture_class arch_route retinal_site_residue provisional_inference",
    "function_call": "basis exp_class override_rule",
    "record_qc": "arch_primary",
    "record_architecture_flag": "flag",
    "cluster_membership": "level",
    "novel_family_flag": "novel_family_hit",
    "characterized_entry": "exp_class exp_class_basis e1_exclusion_reason",
    "measurement": "property unit evidence_basis",
    "measurement_publication": "link_role verdict curator_decision evidence_basis",
    "seed": "subfamily func_class",
    "residue_feature": "ref_system residue",
    "afdb_model": "status",
    "pdb_structure": "method",
    "source_entry_structure": "fusion_type",
    "predicted_structure": "method subfamily",
    "tree": "role model",
    "tree_node": "kind",
    "clade": "scheme level parent_label name_basis_type",
    "clade_tip": "clade_label",
    "clade_assignment": "basis model clade_call subclade_call placement_qc clade_call_qc placement_qc_flag "
                        "clade_label subclade_label placement_clade_label",
    "clade_function_consensus": "level consensus_status",
    "clade_crosswalk": "scheme level",
    "foldseek_query": "family",
    "foldseek_hit": "source_db architecture best_query_family retinal_k_pairwise_br_unverified "
                    "scorer_provisional_status family_flag watchlist_tier nearest_corpus_label",
    "watchlist_candidate": "family source_db description architecture",
    "genome": "genome_collection genome_type habitat_keyword",
    "occurrence": "genome_collection strand match_basis",
    "scan_parameter": "genome_collection",
    "structure": "arch_primary fusion_type rep_method",
}
ENUM_DEFINITIONS = {
    ("accession_registry", "kind", "record"): "Stable MRDB accession for one unique sequence.",
    ("accession_registry", "kind", "source_entry"): "Accession issued by the source database.",
    ("accession_registry", "status", "current"): "Accession present in this release.",
    ("accession_registry", "status", "retired"): "Previously issued accession that is no longer current.",
    ("clade_assignment", "basis", "reference_tip"): "The representative is a tip with a clade-tip annotation.",
    ("clade_assignment", "basis", "placement"): "The representative was placed against the reference tree.",
    ("clade_assignment", "basis", "outgroup_tip"): "The representative is a reference tip outside the annotated ingroup.",
    ("occurrence", "strand", "-1"): "The gene is on the reverse strand.",
    ("occurrence", "strand", "1"): "The gene is on the forward strand.",
    ("measurement", "property", "lambda_max"): "Wavelength of the absorption maximum.",
    ("measurement", "property", "function_class"): "Experimental functional class or the original assay assertion.",
    ("measurement", "property", "transported_ion"): "Ion reported by the transport assay.",
    ("measurement", "property", "transport_direction"): "Direction reported by the transport assay.",
    ("measurement", "property", "photocycle"): "Photocycle or retinal-binding observation reported by the assay.",
    ("measurement", "property", "structure_function_assay"): "Structural assertion about the assayed protein.",
}


def add_metadata(b, tdefs, cdefs):
    b.create("vocabulary", """
        table_name TEXT, column_name TEXT, value TEXT, definition TEXT NOT NULL,
        PRIMARY KEY (table_name, column_name, value)
    """, "core tables and views, column_definitions_v200.tsv", "Catalog the controlled values of the release")
    b.add("release_metadata", "key TEXT PRIMARY KEY, value TEXT NOT NULL", f"""
        VALUES ('version', '{RELEASE}'), ('schema_revision', '{SCHEMA}'), ('base_release', '{BASE}'),
               ('base_release_sha256', '{BASE_SHA256}'), ('release_date', '{RELEASE_DATE}'),
               ('source_releases', (SELECT group_concat(DISTINCT source_release ORDER BY source_release) FROM source_entry))
    """, "v1.7.0 SQLite, source_entry", "Record the build identity and distinct source releases")
    b.create("build_provenance", """
        table_name TEXT PRIMARY KEY, source_data TEXT NOT NULL, script TEXT NOT NULL, algorithm TEXT NOT NULL,
        params TEXT NOT NULL, release TEXT NOT NULL
    """, "core build", "Record one transformation per core table")
    b.create("data_dictionary", """
        object_name TEXT, object_type TEXT NOT NULL, object_group TEXT, object_description TEXT,
        n_rows INTEGER NOT NULL, ordinal INTEGER NOT NULL, column_name TEXT, declared_type TEXT,
        is_primary_key INTEGER NOT NULL CHECK (is_primary_key IN (0, 1)), definition TEXT NOT NULL,
        units_or_values TEXT, definition_scope TEXT, release TEXT, PRIMARY KEY (object_name, column_name)
    """, "table_definitions_v200.tsv, column_definitions_v200.tsv", "Introspect the schema and merge curated definitions")

    terms = read_definitions(cdefs, ("table_name", "column_name"))
    vocabulary = dict(ENUM_DEFINITIONS)
    for table, columns in CONTROLLED.items():
        for column in columns.split():
            term = terms.get((table, column)) or terms.get(("*", column), {})
            for (value,) in b.con.execute(f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL"):
                key = (table, column, str(value))
                if key not in vocabulary:
                    label = str(value) if value != "" else "(empty string)"
                    vocabulary[key] = f"{label}. {term.get('definition', '')}".rstrip()
    flag_columns = [("structure", "has_experimental_structure"), ("structure", "rep_has_retinal"),
                    ("retinal_pocket_summary", "has_afdb_model")]
    for table, ddl in b.con.execute("SELECT name, sql FROM sqlite_schema WHERE type = 'table'"):
        flag_columns.extend((table, col) for col in re.findall(r"CHECK \((\w+) IN \(0, 1\)\)", ddl))
    for table, column in flag_columns:
        vocabulary[(table, column, "0")] = "Flag clear."
        vocabulary[(table, column, "1")] = "Flag set."
    for column, labels in {"object_type": ("table", "view"), "definition_scope": ("table", "shared")}.items():
        for label in labels:
            vocabulary[("data_dictionary", column, label)] = {
                ("object_type", "table"): "Stored table.",
                ("object_type", "view"): "Derived SQLite view.",
                ("definition_scope", "table"): "Column definition specific to this object.",
                ("definition_scope", "shared"): "Column definition shared across several objects.",
            }[(column, label)]
    b.con.executemany("INSERT INTO vocabulary VALUES (?, ?, ?, ?)",
                      [(*key, definition) for key, definition in sorted(vocabulary.items())])
    b.con.executemany("INSERT INTO build_provenance VALUES (?, ?, ?, ?, ?, ?)", [
        (table, sources, "pipeline/v200/build_core_v200.py", method, f"base_release_sha256={BASE_SHA256}", RELEASE)
        for table, (sources, method) in sorted(b.provenance.items())
    ])
    rows, objects = build_dictionary(b.con, tdefs, cdefs, RELEASE)
    b.log(f"data_dictionary: {rows:,} columns across {objects} objects")


def build(base, out, tdefs, cdefs, log):
    digest = sha256(base)
    if digest != BASE_SHA256:
        raise ValueError(f"Expected v{BASE} SHA-256 {BASE_SHA256}, got {digest}")
    log(f"Verified v{BASE} SHA-256 {digest}")

    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".v200-", dir=out.parent) as directory:
        tmp = Path(directory) / "core.sqlite"
        with closing(sqlite3.connect(tmp, uri=True)) as con:
            con.execute("PRAGMA foreign_keys = ON")
            con.execute("ATTACH DATABASE ? AS base", (readonly_uri(base),))
            con.execute("BEGIN")
            con.execute("PRAGMA defer_foreign_keys = ON")
            b = Build(con, log)
            add_records(b)
            add_definitions(b)
            add_calls(b)
            add_experiments(b)
            add_structures(b)
            add_phylogeny(b)
            add_watchlist(b)
            add_genomes(b)
            add_views(b)
            add_metadata(b, tdefs, cdefs)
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
    log(f"Integrity OK, foreign keys OK. Wrote {out} ({out.stat().st_size:,} bytes), SHA-256 {sha256(out)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True, help="Immutable MicroRhodoDB v1.7.0 SQLite input")
    parser.add_argument("--out-db", type=Path, required=True)
    parser.add_argument("--tdefs", type=Path, default=DEFINITIONS / "table_definitions_v200.tsv")
    parser.add_argument("--cdefs", type=Path, default=DEFINITIONS / "column_definitions_v200.tsv")
    parser.add_argument("--dict-tsv", type=Path, help="Optional flat export of the core data dictionary")
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    paths = [args.base, args.tdefs, args.cdefs, args.out_db, args.log]
    if args.dict_tsv:
        paths.append(args.dict_tsv)
    for i, path in enumerate(paths):
        if any(path.resolve() == other.resolve() or (path.exists() and other.exists() and path.samefile(other))
               for other in paths[:i]):
            parser.error(f"Each input and output must be a different file: {path}")
    args.log.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=args.log, filemode="w", level=logging.INFO, format="%(message)s", encoding="utf-8")
    build(args.base, args.out_db, args.tdefs, args.cdefs, logging.info)
    if args.dict_tsv:
        args.dict_tsv.parent.mkdir(parents=True, exist_ok=True)
        export_dictionary(args.out_db, args.dict_tsv)


if __name__ == "__main__":
    main()
