---
status: accepted
---

# Identification ships as its own package; the reference set never changes a verdict

Identification is a standalone tool, `mrdb-identify`, distributed separately from the `microrhododb` query API, on
PyPI and on Bioconda, so that one `conda install` also brings HMMER, DIAMOND, MAFFT and EPA-ng, which pip cannot
install. It stays in this repository and keeps the dataset's major.minor version with its own patch number, because
an identification is only defined against a frozen release (ADR 0001) and the online-equals-local guarantee (ADR 0002)
is easiest to keep when the tool, its bundles and the server image are built and tested together. A separate
repository and web front end for the tool was rejected for that reason: it would release on its own schedule while
its verdicts are still tied to the database's.

Users choose a reference set (E1, E1-E2, ... E1-E5) to see the records nearest to each query. The reference set only
selects which nearest records are listed; detection, classification and the function hint stay as ADR 0001 defines
them. Letting the chosen level feed the function hint was rejected: a hint borrowed from an E3-E5 record would rest on
a function that is itself inferred, and the same query against the same release would get different verdicts
depending on a setting.

## Consequences

- The `mrdb-identify` command moves to the `mrdb-identify` package, which does not depend on `microrhododb`.
  `microrhododb[identify]` stays as an alias that installs `mrdb-identify`, so existing install instructions work.
- A reference set is derived from the identification bundle's own database (one entry per MRDB accession) and its
  DIAMOND database is built on first use and cached, so published bundles do not change and online and local
  identifications search the same sequences. The server builds them into its image; the Downloads page offers each
  reference set as FASTA.
- Per-reference-set profile-HMM libraries (`hmmscan` against HMMs built from each reference set) were deferred: they
  would be a second classification that can disagree with tree placement and would need their own validation first.
