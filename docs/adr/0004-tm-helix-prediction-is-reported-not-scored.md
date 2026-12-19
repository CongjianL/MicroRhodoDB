---
status: accepted
---

# TM helices are predicted with TMbed online, may use TMHMM locally, and never change a verdict

The identification report shows how many transmembrane α-helices a query has, because that is a standard step in
identifying a rhodopsin. TMHMM 2.0 is the usual predictor, but its DTU academic licence allows only personal and
internal research use at one site and forbids passing the program to third parties, so it cannot run on the public
server or ship in the package, the Docker image or Bioconda. The server therefore uses TMbed (Apache-2.0, with the
ProtT5 encoder under the Academic Free License 3.0), whose model weights are downloaded once onto the VPS and mounted
read-only rather than built into the public image. Locally, `mrdb-identify` uses TMbed when it is installed and
otherwise a TMHMM 2.0 the user has installed under their own licence; it never installs or bundles TMHMM.

## Consequences

- Online and local TM-helix counts can differ when a local run uses TMHMM, so every result names its predictor and
  version; the identification itself stays identical online and locally (ADR 0002).
- The count is reported, not scored: it never changes detection, classification, the clade or the function hint, and
  the frozen scorer (ADR 0001) is untouched. Seven helices is "consistent with a rhodopsin"; other counts are warnings.
- TMbed runs only on queries with a rhodopsin domain, and the identification container needs about 6 GB of memory
  while the model is loaded.
- The predictor reads the rhodopsin domain with 15 residues each side, not the whole protein (2026-12-19, ADR 0006),
  so a fusion partner's helices do not count and a long fusion protein is not skipped for its length.

Decided 2026-12-10, after a review of the website's identification results.
