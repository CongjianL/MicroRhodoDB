# pipeline/v220: corrected function calls for v2.2.0 (in preparation)

Builds from the published v2.1.0 files. Trees, clades, membership and schema stay as they are.

| Step | Script | Input |
|---|---|---|
| Build | `build_v220.py` (`snakemake -c 4 all_v220 --config v220_release_date=YYYY-MM-DD`) | the v2.1.0 core and audit files, `curation/v220/` |
| Calls that follow | `function_calls_v220.py` (run by the build) | the v2.1.0 rules, run again with the new E1 records |

`curation/v220/`:

- `curation_v220_signed.tsv`: one signed row per changed cell. V220-C1 is the 17-record decision sheet of 2026-12-21.
  MRDB003515 was reviewed and keeps its call, so it has no row. V220-C2 is the 61-record sheet of the same day (E4 calls of
  other clades).
- `evidence/` also holds one negative result: CfRhPDE2 (MRDB000549) was tested three times without activity. Its entry has no
  `exp_class` and is not E1-eligible.
- `evidence/`: the papers and measurements behind the new E1 records, one file per table. Quotes are verbatim.
- `definitions_v220.tsv`: new vocabulary.
- `e2_hits_v220.tsv`: MMseqs2 hits against the E1 records. After a decision that adds or withdraws an E1 record, run
  `function_calls_v220.py hits` again; `test_e2_hits_are_those_of_the_release` fails until then.

To add a signed set, append its rows (V220-C3, ...) and, for new E1 records, their evidence.

A call set by a signed decision is not recomputed. The curated rules `MR_CLD5_B01_TSD_TSA_anion_pump` and
`DTG_DTS_proton_pump_branch` take their class from the clade or branch, so agreement with the clade is no second line of
evidence, and their calls stay at E4. The second rule stops at the smallest branch of MR_CLD5_010.01 that holds the tested
pumps SpaR, PspR and PvR, and at the tested motifs. Its calls carry `call_conflict = 1`, because the motif table reads DTG and
DTS as sensory-like. A release built on v2.2.0 must
keep this exemption (`function_calls_v220.signed_records`).
