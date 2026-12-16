"""Independent v2 queries for website reconciliation. Never import the exporter here."""

# Check individual source fields against their normalized tables. The v1.4
# classification remains a source-level historical annotation in the audit file.
SOURCE_FIELDS = """
WITH assayed AS (
  SELECT DISTINCT source_acc FROM measurement
), first_assay AS (
  SELECT mrdb_acc, MIN(source_acc) AS first_source
  FROM assayed JOIN source_entry USING (source_acc) GROUP BY mrdb_acc
), prior AS MATERIALIZED (
  SELECT json_extract(key, '$[0]') AS source_acc, value
  FROM audit.value_history WHERE table_name='function_evidence' AND field='func_class_v14'
)
SELECT mrdb_acc, source_acc, protein_name, organism, taxid AS organism_id, tax_domain, length,
       membership_status, boundary_subtype, membership_score, retinal_site_residue,
       func_class, evidence_level, f.basis AS function_basis, prior.value AS func_class_v14,
       helixc_motif AS helixC_motif, motif_class, call_conflict, call_conflict_detail,
       is_engineered, wild_type_acc, 1-is_engineered AS counts_eligible,
       iif(source_acc = representative_source_acc, NULL, representative_source_acc) AS exact_duplicate_of,
       CASE WHEN evidence_level='E1' THEN
         iif(representative_source_acc IN assayed, representative_source_acc, first_source) END AS e1_representative,
       a.clade_id, a.subclade_id, nullif(a.basis,'outgroup_tip') AS clade_source, a.clade_lwr,
       a.clade_call_qc AS placement_call, (SELECT name FROM clade WHERE clade_id=a.clade_id) AS clade_name,
       iif(clade_call_qc='distant_assigned', placement_clade_id, NULL) AS tentative_clade_id,
       (SELECT name FROM clade WHERE clade_id=a.placement_clade_id AND a.clade_call_qc='distant_assigned') AS tentative_clade_name,
       gtdb_taxonomy, model_id AS afdb_model_id, global_plddt AS afdb_global_plddt, placement_qc_flag
FROM record JOIN source_entry USING (mrdb_acc) JOIN membership USING (mrdb_acc)
JOIN function_call f USING (mrdb_acc) JOIN clade_assignment a USING (mrdb_acc)
LEFT JOIN taxon USING (taxid) LEFT JOIN taxon_gtdb USING (taxid)
LEFT JOIN afdb_model USING (source_acc) LEFT JOIN prior USING (source_acc)
LEFT JOIN first_assay USING (mrdb_acc)
WHERE a.is_current=1
"""

PLACEMENTS = """
SELECT representative_source_acc AS source_acc, tree_id, model AS model_tag, best_edge, best_lwr, best_pendant,
       ifnull(placement_clade_id, placement_clade_label) AS clade_id, clade_lwr,
       placement_subclade_id AS subclade_id, subclade_lwr, n_credible95, lwr_weighted_pendant,
       clade_call, subclade_call, placement_qc, clade_call_qc, NULL AS track
FROM record JOIN clade_assignment USING (mrdb_acc)
WHERE basis='placement' AND is_current AND tree_id='MR_RT_003'
"""
