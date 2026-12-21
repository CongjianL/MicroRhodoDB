"""Core projections used to store and replay the differences from v1.7.0.

Each projection supplies the recoverable columns of one published table. Unlisted
columns start at NULL. The audit builder records only differences from these
projections and any differences in row presence.
"""

from dataclasses import dataclass

from v200_lib import ident


@dataclass(frozen=True)
class Projection:
    keys: str
    select: str
    entry_fields: str = ""
    legacy_filter: str = ""

    def sql(self, core, audit):
        return self.select.replace("$core.", core + ".").replace("$audit.", audit + ".")


LEGACY_TREES = "tree_id IN ('MR_RT_001', 'MR_RT_002')"
# The two trees of v1.7.0 that the core holds, and the canonical placement of v1.7.0. Later releases add trees and move
# clade_assignment.is_current to them.
V170_TREES = "tree_id IN ('MR_RT_003', 'MR_RT_004')"
V170_CURRENT = "a.tree_id = 'MR_RT_003' AND a.model = 'Q_pfam_F_R9'"
# The last publication-linked assertion of v1.7.0; its structured observations follow it. Later releases append both kinds.
V170_LAST_ASSERTION = "243"
PROJECTIONS = {
    "accession_map": Projection("source_acc", """
        SELECT s.source_acc, s.mrdb_acc, s.source_database, a.release_added, (a.status = 'current') AS is_current
        FROM $core.source_entry s JOIN $core.accession_registry a ON a.accession = s.source_acc
    """),
    "afdb_model": Projection("source_acc", "SELECT * FROM $core.afdb_model"),
    "assertion_publication": Projection("assertion_id publication_id", """
        SELECT m.measurement_id AS assertion_id, m.source_acc, coalesce(l.assertion_override, m.value_text) AS assertion,
               l.*, l.snippet_verified AS snippet_verified_in_retrieved_text
        FROM $core.measurement_publication l JOIN $core.measurement m USING (measurement_id)
    """),
    "characterized_protein": Projection("source_acc", """
        WITH observations AS (
            SELECT source_acc, property, min(measurement_id) AS measurement_id
            FROM $core.measurement WHERE measurement_id > """ + V170_LAST_ASSERTION + """
            GROUP BY source_acc, property
        )
        SELECT c.*, s.organism, f.assay_type, f.evidence_basis, f.snippet,
               ion.value_text AS ion, dir.value_text AS direction, wave.value_num AS lambda_max_nm,
               wave.conditions AS lambda_max_conditions, wave.source_pmid AS lambda_max_source_pmid,
               cycle.value_text AS photocycle_note, r.is_engineered
        FROM $core.characterized_entry c JOIN $core.source_entry s USING (source_acc) JOIN $core.record r USING (mrdb_acc)
        LEFT JOIN observations x ON x.source_acc = c.source_acc AND x.property = 'function_class'
        LEFT JOIN $core.measurement f ON f.measurement_id = x.measurement_id
        LEFT JOIN observations i ON i.source_acc = c.source_acc AND i.property = 'transported_ion'
        LEFT JOIN $core.measurement ion ON ion.measurement_id = i.measurement_id
        LEFT JOIN observations d ON d.source_acc = c.source_acc AND d.property = 'transport_direction'
        LEFT JOIN $core.measurement dir ON dir.measurement_id = d.measurement_id
        LEFT JOIN observations w ON w.source_acc = c.source_acc AND w.property = 'lambda_max'
        LEFT JOIN $core.measurement wave ON wave.measurement_id = w.measurement_id
        LEFT JOIN observations y ON y.source_acc = c.source_acc AND y.property = 'photocycle'
        LEFT JOIN $core.measurement cycle ON cycle.measurement_id = y.measurement_id
    """),
    "clade": Projection("clade_id", """
        SELECT c.*, coalesce(c.parent_clade_id, c.parent_label) AS old_parent, n.n_tips, n.n_records_assigned,
               n.n_e1, f.top_frac, f.consensus_status, f.clade_function AS e1_function_consensus,
               f.e1_classes AS e1_classes_records
        FROM $core.clade c JOIN $core.v_clade_counts n USING (clade_id)
        LEFT JOIN $core.clade_function_consensus f ON f.group_id = c.clade_id
        WHERE c.""" + V170_TREES),
    "clade_crosswalk": Projection("clade_id scheme other_id", "SELECT * FROM $core.clade_crosswalk WHERE scheme <> 'MR_CLD5'"),
    "clade_function_consensus": Projection("level group_id", f"""
        SELECT f.* FROM $core.clade_function_consensus f JOIN $core.clade c ON c.clade_id = f.group_id WHERE c.{V170_TREES}
    """),
    "clade_tip": Projection("tree_id source_acc", """
        SELECT tree_id, source_acc, coalesce(clade_id, clade_label) AS clade_id, subclade_id FROM $core.clade_tip
        WHERE """ + V170_TREES),
    "curation_v160_decision": Projection("decision_id", """
        SELECT CAST(decision_id AS INTEGER) AS decision_id, source_acc, mrdb_acc, field AS field_changed,
               old_value, new_value, rationale, decided_by, decided_at
        FROM $audit.curation_decision WHERE release = '1.6.0'
    """),
    "curation_v161_decision": Projection("decision_id", """
        SELECT * FROM $audit.curation_decision WHERE release = '1.6.1'
    """),
    "curation_v162_decision": Projection("decision_id", """
        SELECT * FROM $audit.curation_decision WHERE release = '1.6.2'
    """),
    "curation_v170_decision": Projection("decision_id", """
        SELECT *, object AS object_id FROM $audit.curation_decision WHERE release = '1.7.0'
    """),
    "curator_spotcheck_decision": Projection("row_id", """
        SELECT *, CAST(decision_id AS INTEGER) AS row_id, rule AS decision, rationale AS curator_note
        FROM $audit.curation_decision WHERE release = '1.5.0'
    """),
    "env_scan_parameter": Projection("genome_collection key", "SELECT * FROM $core.scan_parameter"),
    "foldseek_hit": Projection("target_id", """
        SELECT h.*, coalesce(h.nearest_corpus_acc, h.nearest_corpus_label) AS old_nearest,
               CASE h.scorer_typei_detected_070 WHEN 1 THEN 'yes' WHEN 0 THEN 'no' END AS old_detected
        FROM $core.foldseek_hit h
    """),
    "foldseek_query": Projection("query_id", "SELECT * FROM $core.foldseek_query"),
    "func_class_definition": Projection("func_class", """
        SELECT f.*, n.n_records, n.n_records_incl_engineered
        FROM $core.func_class_definition f JOIN $core.v_func_class_counts n USING (func_class)
    """),
    "function_evidence": Projection("source_acc", """
        WITH legacy AS MATERIALIZED (SELECT * FROM $core.v_master)
        SELECT m.source_acc, f.exp_class, f.e2_ref, f.e2_identity, f.clade_function, f.override_rule,
               f.call_conflict_exact, m.func_class, m.evidence_level, m.function_basis AS basis,
               m.helixC_motif, m.motif_class, nullif(m.clade_id, '') AS clade_id, m.call_conflict, m.call_conflict_detail,
               m.is_engineered, m.wild_type_acc, m.func_class_v14
        FROM legacy m JOIN $core.function_call f USING (mrdb_acc)
    """, "exp_class e2_ref e2_identity clade_function override_rule call_conflict_exact clade_id"),
    "genome_occurrence": Projection("genome_collection protein_id", """
        SELECT o.*, CASE o.is_partial WHEN 0 THEN '00' END AS partial, g.gtdb_taxonomy, g.genome_type,
               g.checkm2_completeness, g.checkm2_contamination, g.is_high_quality
        FROM $core.occurrence o JOIN $core.genome g USING (genome_collection, genome_accession)
    """),
    "gtdb_taxonomy": Projection("source_acc", """
        SELECT s.source_acc, s.organism, s.taxid AS organism_id, t.tax_domain, g.*,
               g.agreement AS gtdb_agreement, g.n_genomes AS gtdb_n_genomes, g.match_level AS gtdb_match_level
        FROM $core.source_entry s JOIN $core.taxon t USING (taxid) JOIN $core.taxon_gtdb g USING (taxid)
    """),
    "membership": Projection("source_acc", """
        WITH legacy AS MATERIALIZED (SELECT * FROM $core.v_master)
        SELECT m.*, v.source_acc, v.membership_status AS old_status, v.boundary_subtype AS old_boundary,
               v.membership_score AS old_score, v.retinal_site_residue AS old_retinal_site
        FROM legacy v JOIN $core.membership m USING (mrdb_acc)
    """, "status_reason architecture_class arch_route covers_TM7 nearest_fulllength_homolog homolog_identity provisional_inference"),
    "mrdb_accession": Projection("mrdb_acc", """
        SELECT r.*, count(*) AS n_source_records FROM $core.record r JOIN $core.source_entry USING (mrdb_acc)
        GROUP BY r.mrdb_acc
    """),
    "novel_family_candidate": Projection("family source_db query_accession identifier", """
        SELECT *, has_retinal_k AS has_retinalK FROM $core.watchlist_candidate
    """),
    "novel_family_flag": Projection("source_acc", """
        SELECT s.source_acc, f.* FROM $core.source_entry s JOIN $core.novel_family_flag f USING (mrdb_acc)
    """, "novel_family_hit family_evalue family_bits pf01036_bits"),
    "pdb_structure": Projection("pdb_id", "SELECT *, CAST(year AS TEXT) AS old_year FROM $core.pdb_structure"),
    "placement": Projection("tree_id source_acc model_tag", f"""
        WITH master AS MATERIALIZED (
            SELECT source_acc, clade_lwr, placement_call, tentative_clade_id FROM $core.v_master
        ), cld4 AS MATERIALIZED (
            SELECT source_acc, mr_cld4_clade_id, mr_cld4_subclade_id, mr_cld4_clade_lwr, mr_cld4_call
            FROM $core.v_record_clade_mr_cld4 WHERE mr_cld4_call <> 'reference_tip'
        ), entries AS (
            SELECT s.source_acc, a.*, v.clade_lwr AS cld3_lwr, v.placement_call AS cld3_call,
                   v.tentative_clade_id, w.mr_cld4_clade_id, w.mr_cld4_subclade_id, w.mr_cld4_clade_lwr, w.mr_cld4_call,
                   {V170_CURRENT} AS current_model, a.tree_id = 'MR_RT_004' AND w.source_acc IS NOT NULL AS cld4_model
            FROM $core.source_entry s JOIN $core.clade_assignment a USING (mrdb_acc)
            LEFT JOIN master v ON v.source_acc = s.source_acc AND {V170_CURRENT}
            LEFT JOIN cld4 w ON w.source_acc = s.source_acc AND a.tree_id = 'MR_RT_004' AND a.model = 'Q_pfam_F_R9'
            WHERE a.best_edge IS NOT NULL AND a.{V170_TREES}
        )
        SELECT tree_id, source_acc, model AS model_tag, best_edge, best_lwr, best_pendant,
               CASE WHEN cld4_model THEN mr_cld4_clade_id
                    ELSE coalesce(tentative_clade_id, placement_clade_id, placement_clade_label) END AS clade_id,
               CASE WHEN current_model THEN cld3_lwr
                    WHEN cld4_model THEN mr_cld4_clade_lwr ELSE clade_lwr END AS clade_lwr,
               CASE WHEN cld4_model THEN mr_cld4_subclade_id ELSE placement_subclade_id END AS subclade_id,
               subclade_lwr, n_credible95, lwr_weighted_pendant, clade_call, subclade_call, placement_qc,
               CASE WHEN current_model THEN cld3_call
                    WHEN cld4_model THEN mr_cld4_call ELSE clade_call_qc END AS clade_call_qc,
               current_model AS is_current, CASE tree_id WHEN 'MR_RT_004' THEN 'supplementary_MR_RT_004' END AS track
        FROM entries
    """, "best_edge best_lwr best_pendant clade_id clade_lwr subclade_id subclade_lwr n_credible95 lwr_weighted_pendant "
         "clade_call subclade_call placement_qc clade_call_qc", LEGACY_TREES),
    "predicted_structure": Projection("source_acc", """
        SELECT r.representative_source_acc AS source_acc, p.* FROM $core.record r JOIN $core.predicted_structure p USING (mrdb_acc)
    """),
    "protein": Projection("source_acc", """
        SELECT s.*, r.sequence, r.length, s.taxid AS organism_id, t.tax_domain,
               coalesce(s.lineage_override, t.lineage) AS lineage, s.pdb_crossrefs AS pdb,
               r.sequence_sha256, c.exact_duplicate_of
        FROM $core.source_entry s JOIN $core.record r USING (mrdb_acc) JOIN $core.taxon t USING (taxid)
        LEFT JOIN $core.compat_entry_v1 c USING (source_acc)
    """, "sequence length sequence_sha256"),
    "protein_architecture_flag": Projection("source_acc flag", """
        SELECT s.source_acc, f.flag FROM $core.source_entry s JOIN $core.record_architecture_flag f USING (mrdb_acc)
    """),
    "protein_pdb": Projection("source_acc pdb_id", "SELECT * FROM $core.source_entry_pdb"),
    "publication": Projection("publication_id", """
        SELECT p.doi, p.pmid, p.title, p.journal, p.year, c.*
        FROM $core.publication p JOIN $audit.publication_check c USING (publication_id)
    """),
    "qc_feature": Projection("source_acc", """
        SELECT s.source_acc, q.* FROM $core.source_entry s JOIN $core.record_qc q USING (mrdb_acc)
    """, "hmm_cov has_retinal_lysine complete_core arch_primary"),
    "record_clade": Projection("source_acc", f"""
        WITH legacy AS MATERIALIZED (SELECT * FROM $core.v_master WHERE clade_source IS NOT NULL)
        SELECT v.source_acc, v.clade_id, v.subclade_id, v.clade_source AS source, v.clade_lwr,
               a.clade_call, f.clade_function, coalesce(nullif(v.subclade_id,''), nullif(v.clade_id,'')) AS clade_function_source,
               v.placement_qc_flag
        FROM legacy v
        LEFT JOIN $core.clade_assignment a ON a.mrdb_acc = v.mrdb_acc AND {V170_CURRENT}
        JOIN $core.function_call f ON f.mrdb_acc = v.mrdb_acc
    """, "clade_call clade_function"),
    "redundancy": Projection("source_acc", """
        SELECT s.source_acc, x.exact_nr_cluster, x.exact_nr_is_rep, c.e1_representative,
               std.cluster_id AS std_90_cluster, std.is_representative AS std_90_is_rep,
               i.cluster_id AS intermediate_cluster, i.is_representative AS intermediate_is_rep,
               b.cluster_id AS backbone_cluster, b.is_representative AS backbone_is_rep,
               old.module
        FROM $core.source_entry s JOIN $audit.exact_nr_cluster x USING (source_acc)
        LEFT JOIN $core.compat_entry_v1 c USING (source_acc)
        LEFT JOIN $core.cluster_membership std ON std.mrdb_acc = s.mrdb_acc AND std.level = 'std_90'
        LEFT JOIN $core.cluster_membership i ON i.mrdb_acc = s.mrdb_acc AND i.level = 'intermediate'
        LEFT JOIN $core.cluster_membership b ON b.mrdb_acc = s.mrdb_acc AND b.level = 'backbone'
        LEFT JOIN $audit.legacy_membership_v14 old USING (source_acc)
    """, "std_90_cluster std_90_is_rep intermediate_cluster intermediate_is_rep backbone_cluster backbone_is_rep"),
    "reference_tree": Projection("tree_id", """
        SELECT t.*, t.checksum AS treefile_md5, t.role AS status,
               (SELECT count(*) FROM $core.tree_node n WHERE n.tree_id = t.tree_id AND n.kind = 'tip') AS n_tips
        FROM $core.tree t WHERE t.""" + V170_TREES, legacy_filter=LEGACY_TREES),
    "retinal_pocket": Projection("source_acc br_position", """
        SELECT s.source_acc, r.ref_position AS br_position, r.pf01036_match_state, r.residue, r.seq_position,
               a.plddt AS afdb_plddt
        FROM $core.source_entry s JOIN $core.residue_feature r USING (mrdb_acc)
        LEFT JOIN $core.afdb_residue_plddt a ON a.source_acc = s.source_acc AND a.ref_position = r.ref_position
    """, "residue seq_position pf01036_match_state"),
    "retinal_pocket_summary": Projection("source_acc", "SELECT * FROM $core.retinal_pocket_summary"),
    "seed": Projection("acc", "SELECT source_acc AS acc, subfamily, func_class FROM $core.seed"),
    "sequence_source": Projection("source_acc", """
        SELECT s.*, s.source_acc AS source_accession, r.sequence_sha256, r.length,
               CASE WHEN s.source_release = 'UniProtKB_2026_02' THEN coalesce(s.lineage_override, t.lineage) END AS taxonomy
        FROM $core.source_entry s JOIN $core.record r USING (mrdb_acc) JOIN $core.taxon t USING (taxid)
    """, "sequence_sha256 length"),
    "species_rhodopsin_profile": Projection("genome_collection genome_accession", "SELECT * FROM $core.genome"),
    "status_definition": Projection("status", "SELECT * FROM $core.status_definition"),
    "structure": Projection("source_acc", "SELECT * FROM $core.structure"),
    "tier_a_assertion": Projection("assertion_id", """
        SELECT m.measurement_id AS assertion_id, m.source_acc, m.value_text AS assertion, m.assay_type
        FROM $core.measurement m
        WHERE EXISTS (SELECT 1 FROM $audit.tier_a_context c WHERE c.assertion_id = m.measurement_id)
    """),
    "tier_a_evidence": Projection("assertion_id", """
        SELECT c.*, m.source_acc, m.value_text AS supported_assertion, m.assay_type
        FROM $audit.tier_a_context c JOIN $core.measurement m ON c.assertion_id = m.measurement_id
    """),
    "tree_edge": Projection("tree_id edge_id", "SELECT * FROM $core.tree_edge WHERE " + V170_TREES, legacy_filter=LEGACY_TREES),
    "tree_node": Projection("tree_id node_id", """
        SELECT tree_id, node_id, kind, label, tip_accession AS source_acc, sh_alrt, ufboot, branch_length
        FROM $core.tree_node WHERE """ + V170_TREES, legacy_filter=LEGACY_TREES),
}


# Expressions retained under distinct names in the projections to avoid collisions
# with same-named columns on the current tables.
COLUMN_ALIASES = {
    "clade": {"parent_clade_id": "old_parent"},
    "foldseek_hit": {"nearest_corpus_acc": "old_nearest", "scorer_typeI_detected_070": "old_detected"},
    "membership": {"membership_status": "old_status", "boundary_subtype": "old_boundary",
                   "membership_score": "old_score", "retinal_site_residue": "old_retinal_site"},
    "pdb_structure": {"year": "old_year"},
}


def baseline(con, table, columns, core, audit):
    """Project the published columns, with NULL for an unavailable field."""
    raw = PROJECTIONS[table].sql(core, audit)
    available = {field[0].lower(): field[0] for field in con.execute(f"SELECT * FROM ({raw}) LIMIT 0").description}
    aliases = COLUMN_ALIASES.get(table, {})
    values = []
    for field in columns:
        origin = available.get(aliases.get(field, field).lower())
        values.append(f"{ident(origin) if origin else 'NULL'} AS {ident(field)}")
    return f"SELECT {', '.join(values)} FROM ({raw})"
