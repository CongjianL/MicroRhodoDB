---
status: accepted
---

# Identification reads a frozen release and never writes to it

MicroRhodoDB identifies user protein sequences (queries): it detects their family, places them in an MR_CLD3 clade on
MR_RT_003, and gives a function hint. It does this against one immutable release and never writes queries, scores or
verdicts into a release database. A verdict is reproducible from the release version and the tool version. Releases
stay curated and immutable, which was the reason the project previously said it was "not a prediction service". The
alternative, storing identified sequences as new rows, was rejected: adding sequences to the database stays a curated
release step.

Since 2026-12-20 the tree is that of the release: MR_RT_003 and MR_CLD3 up to v2.0.1, MR_RT_005 and MR_CLD5 from v2.1.0
(ADR 0007). The rules below are the same on both.

## Consequences

- A function hint is a hypothesis and never carries an E1-E5 evidence level. Evidence levels belong to records only.
- A query uses the same rules as records: the gated 0.70 detection threshold for the headline verdict, the record clade
  rule on MR_RT_003 (primary model, LWR >= 0.9, pendant QC ok), and the E2-style motif rule for the function hint (same
  clade, helix-C motif equal to the nearest E1 record's).
- A query's identification does not depend on what it is submitted with. Profile-HMM searches use a fixed search
  space (Z = 5466, the v1.7.0 corpus size), as the family flag already did, so a protein gets the same verdict alone,
  in a batch, or inside a proteome (decided 2026-12-09; the records whose detection would change are reviewed first).
- ~~The website stays server-free (`MAINTENANCE.md`).~~ Superseded by ADR 0002: online identification runs on a
  server. Whatever runs in the browser must give the same verdict as the command line, or say clearly what it leaves
  out.
