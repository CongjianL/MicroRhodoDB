# pipeline/v220: corrected function calls for v2.2.0

Builds from the published v2.1.0 files. Trees, clades, membership and schema stay as they are.

| Step | Script | Input |
|---|---|---|
| Build | `build_v220.py` (Snakemake target `all_v220`, see below) | the v2.1.0 core and audit files, `curation/v220/` |
| Calls that follow | `function_calls_v220.py` (run by the build) | the v2.1.0 rules, run again with the new E1 records |

From the repository root, with the published v2.1.0 and v1.7.0 files (`BINARIES.md`) in `MRDB_DB210`, `MRDB_AUDIT210` and
`MRDB_DB170`:

```bash
snakemake -s workflow/Snakefile --cores 4 all_v220 --config \
  v210_core="$MRDB_DB210" v210_audit="$MRDB_AUDIT210" v170_db="$MRDB_DB170" v220_release_date=YYYY-MM-DD
```

All three paths are needed: without them the workflow rebuilds v2.1.0 and the releases before it, which needs their own inputs.

`curation/v220/`:

- `curation_v220_signed.tsv`: one signed row per changed cell. V220-C1 is the 17-record decision sheet of 2026-12-21.
  MRDB003515 was reviewed and keeps its call, so it has no row. V220-C2 is the 61-record sheet of the same day (other
  clades: 58 records at E4 and 3 at E5). V220-C3 is the function-review sheet of 2026-12-22 (116 approved rows, 10 on
  hold): it sets the call of 55 records (44 new E1, among them TcaR, MRDB001825, which V220-C1 had set to E4 by the
  group rule) and adds two gene-model flags. V220-C4 (2026-12-22) keeps MRDB001089 at its v2.1.0 call: the rules would give it
  E2 from CarO, but its helix-C motif differs, so it gets the signed ruling `e2_motif_mismatch_v162` of v1.6.2. A later
  decision may change a cell again, starting from the value an earlier one set.
- `evidence_edits_v220_signed.tsv` (V220-C3-E...): signed edits of existing evidence rows, applied after the new evidence,
  each only if the row holds the old value. `row_key` names the row (`measurement_id=12;publication_id=15`); `(row)`
  removes a row or adds a row of a key-only table (a PDB link). An empty cell is NULL, the token `''` an empty string.
  The edits correct measurements, move them to the entry of the tested protein, mark citations that test nothing as
  context (`counts_as_support` 0), and move PDB links with their entry's representative structure. A v1.7.0 row they
  remove is kept in `audit.v170_row_change` and `audit.value_history`, so v1.7.0 is still reconstructed exactly.
- `evidence/` also holds one negative result: CfRhPDE2 (MRDB000549) was tested three times without activity. Its entry has no
  `exp_class` and is not E1-eligible, and its three links do not count as support.
- `evidence/`: the papers and measurements behind the new E1 records, negative results and new wavelengths, one file per
  table, and two new PDB entries (`pdb_structure.tsv`). Quotes are verbatim.
- `definitions_v220.tsv`: new vocabulary.
- `e2_hits_v220.tsv`: MMseqs2 hits against the E1 records. After a decision that adds or withdraws an E1 record, run
  `function_calls_v220.py hits` again; `test_e2_hits_are_those_of_the_release` fails until then.

To add a signed set, append its rows (V220-C3, ...) and, for new E1 records, their evidence.

V220-C3 adds the experimental class `ion_channel` (a light-gated channel whose ion the paper could not resolve), which
calls `light_gated_channel`; `function_calls_v220.py` adds it to the class table of the v1.6.0 library at import.

Its new E1 records change E2 transfers and clade consensus elsewhere: the build's follow-up sets 1,568 cells (194 E4 calls of
MR_CLD5_009 become E3; SlGHR ends the consensus of MR_CLD5_010.01). Most are on records that no decision names; 56 are
updates of the clade function (group consensus) of the 131 records with signed calls, whose calls do not change. The test
`test_unsigned_calls_are_those_of_the_rules` checks every such call against the rules.

A call set by a signed decision, or given a signed ruling (`override_rule` such as `e2_motif_mismatch_v162`), is not
recomputed. The curated rules `MR_CLD5_B01_TSD_TSA_anion_pump` and
`DTG_DTS_proton_pump_branch` take their class from the clade or branch, so agreement with the clade is no second line of
evidence, and their calls stay at E4. The second rule stops at the smallest branch of MR_CLD5_010.01 that holds the tested
pumps SpaR, PspR and PvR, and at the tested motifs. That branch has SH-aLRT 62.8, 96.2 and 95.2 and UFBoot 100, 99 and 100 in
the three searches; the values in the decision file are those of the wider branch around it. Its calls carry
`call_conflict = 1`, because the motif table reads DTG and DTS as sensory-like. The three fungal enzyme rhodopsins at E3 (MRDB000151,
MRDB000544, MRDB001525) are signed calls: an intact cyclase domain and the consensus of MR_CLD5_004.02. The motif table has
no class for ETL, so the rules alone would not give E3.

A release built on v2.2.0 must keep this exemption (`function_calls_v220.signed_records`): its script lists these records as
known exceptions, as `V210_SIGNED_RECORDS` does here for v2.1.0. Without them the rules stop with "the rules do not give the
published calls".

The build also stops if the E1 records that can transfer to a signed call change: a new one, one of another class, or one
that is gone. A signed E2 call that the rules confirm passes, and so does a signed E2 call that every such E1 record agrees
with (V220-C3 signs two E2 calls the ladder cannot give, for records outside the core membership). A motif-mismatch ruling
(`override_rule` `e2_motif_mismatch_v162` on an unresolved E5 call) passes while the only E1 record that can transfer to it
is the one its basis names (`e2_motif_mismatch:<source_acc>:<motif>vs<motif>`), with the class it had when the ruling was
signed. A second E1 record, the loss of the named one or a change of its class stops the build: the ruling then needs a
new signed decision.

Signed experimental calls may stand on records that are not Type-I members (12 counted non-members are E1 or E2 in v2.2.0);
the rules give E2-E4 only to members.
