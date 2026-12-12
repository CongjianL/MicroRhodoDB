"""Build the deprecated v1.7.0 views from core facts and sparse entry overrides."""

import json

from v200_lib import ident

MASTER = """
    SELECT s.mrdb_acc, s.source_acc, s.protein_name, s.organism, s.taxid AS organism_id, t.tax_domain, r.length,
           m.membership_status, m.boundary_subtype, m.membership_score, m.retinal_site_residue,
           f.func_class, f.evidence_level, f.basis AS function_basis, NULL AS func_class_v14,
           f.helixc_motif AS helixC_motif, f.motif_class, f.call_conflict, f.call_conflict_detail,
           r.is_engineered, r.wild_type_acc, (r.is_engineered = 0) AS counts_eligible,
           NULL AS exact_duplicate_of, NULL AS e1_representative,
           CASE WHEN a.basis <> 'outgroup_tip' THEN coalesce(a.clade_id, a.clade_label) END AS clade_id,
           CASE WHEN a.basis <> 'outgroup_tip' THEN coalesce(a.subclade_id, a.subclade_label) END AS subclade_id,
           CASE WHEN a.basis <> 'outgroup_tip' THEN a.basis END AS clade_source,
           CASE WHEN a.best_edge IS NOT NULL THEN a.clade_lwr END AS clade_lwr,
           a.clade_call_qc AS placement_call, c.name AS clade_name,
           CASE WHEN coalesce(a.clade_id, a.clade_label, '') = '' AND a.clade_call = 'assigned'
                     AND a.clade_call_qc = 'distant_assigned' THEN a.placement_clade_id END AS tentative_clade_id,
           CASE WHEN coalesce(a.clade_id, a.clade_label, '') = '' AND a.clade_call = 'assigned'
                     AND a.clade_call_qc = 'distant_assigned' THEN pc.name END AS tentative_clade_name,
           g.gtdb_taxonomy, model.model_id AS afdb_model_id, model.global_plddt AS afdb_global_plddt,
           a.placement_qc_flag
    FROM source_entry s JOIN record r USING (mrdb_acc) JOIN taxon t USING (taxid)
    JOIN membership m USING (mrdb_acc) LEFT JOIN function_call f USING (mrdb_acc)
    LEFT JOIN clade_assignment a ON a.mrdb_acc = s.mrdb_acc AND a.tree_id = 'MR_RT_003' AND a.is_current = 1
    LEFT JOIN clade c ON c.clade_id = a.clade_id
    LEFT JOIN clade pc ON pc.clade_id = a.placement_clade_id
    LEFT JOIN taxon_gtdb g USING (taxid)
    LEFT JOIN afdb_model model ON model.source_acc = s.source_acc AND model.status = 'ok'
"""
CLD4 = """
    SELECT s.source_acc, s.mrdb_acc,
           coalesce(t.clade_id, t.clade_label, p.placement_clade_id, p.placement_clade_label) AS mr_cld4_clade_id,
           coalesce(t.subclade_id, p.placement_subclade_id) AS mr_cld4_subclade_id,
           CASE WHEN t.source_acc IS NOT NULL THEN 'reference_tip'
                WHEN p.best_edge IS NOT NULL THEN p.clade_call_qc
                WHEN n.source_acc IS NOT NULL THEN 'outgroup_tip' END AS mr_cld4_call,
           CASE WHEN p.best_edge IS NOT NULL THEN p.clade_lwr END AS mr_cld4_clade_lwr,
           CASE WHEN a.basis <> 'outgroup_tip' THEN coalesce(a.clade_id, a.clade_label) END AS mr_cld3_clade_id
    FROM source_entry s
    LEFT JOIN clade_tip t ON t.source_acc = s.source_acc AND t.tree_id = 'MR_RT_004'
    LEFT JOIN tree_node n ON n.tip_accession = s.source_acc AND n.tree_id = 'MR_RT_004'
    LEFT JOIN clade_assignment p ON p.mrdb_acc = s.mrdb_acc AND p.tree_id = 'MR_RT_004' AND p.model = 'Q_pfam_F_R9'
    LEFT JOIN clade_assignment a ON a.mrdb_acc = s.mrdb_acc AND a.tree_id = 'MR_RT_003' AND a.is_current = 1
"""
FILTERS = {
    "v_counted": "counts_eligible = 1",
    "v_typeI_member": "membership_status LIKE 'typeI_member%'",
    "v_typeI_candidate": "membership_status LIKE 'typeI_candidate%'",
    "v_boundary_family": "membership_status = 'boundary_family'",
    "v_heliorhodopsin": "membership_status = 'heliorhodopsin'",
    "v_engineered": "is_engineered = 1",
    "v_call_conflict": "call_conflict = 1",
}
VIEWS = ("v_master", *FILTERS, "v_record_clade_mr_cld4")
LEGACY_FIELDS = ("func_class_v14", "e1_representative", "exact_duplicate_of")


def compatibility_definitions(con):
    tables = {("compat_entry_v1",): {
        "group": "deprecated",
        "description": "Deprecated v1.7.0 legacy fields and source-entry exceptions for the compatibility views.",
    }}
    columns = {
        ("compat_entry_v1", "source_acc"): {"definition": "Accession of the source entry.", "units_or_values": ""},
        ("compat_entry_v1", "overrides"): {
            "definition": "Differences from the core projection keyed by compatibility view and column.",
            "units_or_values": "JSON object. A present null overrides the core value with SQL NULL.",
        },
    }
    for view in VIEWS:
        for column, description, definition, units in con.execute("""
            SELECT column_name, object_description, definition, units_or_values
            FROM base.data_dictionary WHERE object_name = ?
        """, (view,)):
            tables[(view,)] = {"group": "deprecated", "description": f"Deprecated v1.7.0 compatibility view. {description}"}
            columns[(view, column)] = {"definition": definition, "units_or_values": units}
    for field in LEGACY_FIELDS:
        columns[("compat_entry_v1", field)] = columns[("v_master", field)]
    return tables, columns


def add_compatibility(b):
    con = b.con
    b.create("compat_entry_v1", """
        source_acc TEXT PRIMARY KEY REFERENCES source_entry,
        func_class_v14 TEXT, e1_representative TEXT REFERENCES source_entry,
        exact_duplicate_of TEXT REFERENCES source_entry,
        overrides TEXT NOT NULL CHECK (json_valid(overrides) AND json_type(overrides) = 'object')
    """, "v1.7.0 compatibility views, core tables", "Store only legacy fields and per-entry view differences")

    legacy, overrides = {}, {}
    projections = {"v_master": MASTER, "v_record_clade_mr_cld4": CLD4}
    for view, sql in projections.items():
        candidate = con.execute(f"SELECT * FROM ({sql}) ORDER BY source_acc")
        published = con.execute(f"SELECT * FROM base.{view} ORDER BY source_acc")
        names = [column[0] for column in published.description]
        if names != [column[0] for column in candidate.description]:
            raise ValueError(f"Compatibility projection has the wrong columns for {view}")
        key = names.index("source_acc")
        for original, current in zip(published, candidate, strict=True):
            if original[key] != current[key]:
                raise ValueError(f"Compatibility projection changed the source accessions for {view}")
            accession = original[key]
            differences = {}
            for column, old, new in zip(names, original, current, strict=True):
                if column in LEGACY_FIELDS:
                    if old is not None:
                        legacy.setdefault(accession, {})[column] = old
                elif old != new:
                    differences[column] = old
            if differences:
                overrides.setdefault(accession, {})[view] = differences

        columns = []
        for column in names:
            path = f"$.{view}.{column}"
            if column in LEGACY_FIELDS:
                value = f"c.{ident(column)}"
            else:
                value = (f"CASE WHEN json_type(c.overrides, '{path}') IS NOT NULL "
                         f"THEN json_extract(c.overrides, '{path}') ELSE v.{ident(column)} END")
            columns.append(f"{value} AS {ident(column)}")
        con.execute(f"""CREATE VIEW {ident(view)} AS
            SELECT {', '.join(columns)} FROM ({sql}) v LEFT JOIN compat_entry_v1 c USING (source_acc)""")

    con.executemany("INSERT INTO compat_entry_v1 VALUES (?, ?, ?, ?, ?)", [
        (acc, *(legacy.get(acc, {}).get(field) for field in LEGACY_FIELDS),
         json.dumps(overrides.get(acc, {}), ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        for acc in sorted(legacy.keys() | overrides.keys())
    ])
    for view, condition in FILTERS.items():
        con.execute(f"CREATE VIEW {ident(view)} AS SELECT * FROM v_master WHERE {condition}")
    b.log(f"Compatibility views: {len(VIEWS)} views, {len(overrides):,} entries with view overrides")
