#!/usr/bin/env python3
"""Flat-file exports of MicroRhodoDB v1.7.0.

Files:
- the v1.6.x table set: tools/export_tables_v160.py run on the v1.7.0 database, with the suffix _v170 (records,
  function evidence and the other core tables are unchanged from v1.6.2);
- the objects new in v1.7.0:
  curation_v170_decisions_v170.tsv       curation_v170_decision (DOC1, CLD4N; signed)
  genome_occurrence_v170.tsv             GTDB R232 proteins identical to release records
  species_rhodopsin_profile_v170.tsv.gz  one row per GTDB R232 species representative
  prevalence_phylum_v170.tsv             v_prevalence_phylum
  record_clade_mr_cld4_v170.tsv          v_record_clade_mr_cld4 (MR_CLD4 clade beside the canonical MR_CLD3 clade)
  mr_cld4_clades_v170.tsv                clade rows of scheme MR_CLD4
  env_scan_parameter_v170.tsv            how the GTDB R232 scan was run

Usage: python pipeline/v170/export_v170.py <v1.7.0 db> <out dir>
"""
import os
import shutil
import sqlite3
import sys
import tempfile

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import export_tables_v160  # noqa: E402

NEW = {
    "curation_v170_decisions_v170.tsv": "SELECT * FROM curation_v170_decision ORDER BY decision_id",
    "genome_occurrence_v170.tsv": "SELECT * FROM genome_occurrence ORDER BY 1, 2",
    "species_rhodopsin_profile_v170.tsv.gz": "SELECT * FROM species_rhodopsin_profile ORDER BY 1",
    "prevalence_phylum_v170.tsv": "SELECT * FROM v_prevalence_phylum ORDER BY 1, 2",
    "record_clade_mr_cld4_v170.tsv": "SELECT * FROM v_record_clade_mr_cld4 ORDER BY 1",
    "mr_cld4_clades_v170.tsv": "SELECT * FROM clade WHERE scheme = 'MR_CLD4' ORDER BY clade_id",
    "env_scan_parameter_v170.tsv": "SELECT * FROM env_scan_parameter ORDER BY 1",
}


def main(db, out):
    os.makedirs(out, exist_ok=True)
    with tempfile.TemporaryDirectory() as wd:
        export_tables_v160.main(db, wd)
        for f in sorted(os.listdir(wd)):
            shutil.copyfile(os.path.join(wd, f), os.path.join(out, f.replace("_v160", "_v170")))
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    for name, sql in NEW.items():
        pd.read_sql(sql, con).to_csv(os.path.join(out, name), sep="\t", index=False,
                                     compression={"method": "gzip", "mtime": 0} if name.endswith(".gz") else None)
    con.close()
    print(f"{len(os.listdir(out))} files -> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
