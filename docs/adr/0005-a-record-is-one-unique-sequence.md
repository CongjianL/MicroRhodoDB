---
status: accepted
---

# A record is one unique sequence; v2 splits each release into a core file and an audit file

Up to v1.7.0 every table is keyed on the UniProtKB accession, so the 5,466 rows describe 5,299 distinct sequences and
identical sequences can carry different calls (v1.6.1 had to force them to agree). Most tables were written as data
frames: 53 of 90 tables have no primary key, foreign keys are declared almost only on legacy tables, 37 columns carry a
release suffix (`func_class_v14`, `basis_v150`, `v162_change`) and 17 `legacy_*` tables plus every benchmark and
validation table sit beside the tables users query. The result reads as a set of analysis outputs, not a curated
knowledgebase.

From v2.0.0 a **record** is one unique sequence with its MRDB accession, and every call (membership, function and
evidence level, clade, residues, redundancy) is made once per record. Each UniProtKB protein becomes a **source entry**
of a record and keeps what is genuinely per protein: organism, cross-references, PDB and AlphaFold DB links, and the
tree tips. Each release ships as two SQLite files: a core file holding only current facts, with declared primary and
foreign keys and `STRICT` tables, and an audit file holding superseded values, legacy tables, curation decisions and
validation results. v2.0.0 is built from v1.7.0 by a deterministic transform and changes no science: every v1.7.0
table can be rebuilt from the two files, and compatibility views reproduce `v_master` and its family row for row.

## Considered options

- **A PostgreSQL + HPC rebuild with sequence and locus accessions** (proposed by an outside review). Rejected for this
  step: a release is an immutable, checksummed download, which SQLite serves better; the public VPS memory is already
  used by identification; renaming the published `MRDB` accessions would break citations; and widening the sources
  (TrEMBL, MGnify, EukProt, IMG/VR) is a scope decision of its own. PostgreSQL becomes relevant only with a write
  workload such as community submissions.
- **Keep UniProtKB-keyed tables and only add keys and clean columns.** Rejected: the duplicated calls are the defect,
  and keys on the wrong entity would preserve it.
- **One file with `audit_` prefixed tables.** Rejected: users would still meet the history first; a separate file with
  the same keys can be `ATTACH`ed when needed.
- **Merge MicroRhodoDB-Env into the core as further records.** Deferred: it changes what the database counts. Env
  adopts the same layout (records, occurrences, genomes) so a later merge is a join, not a redesign.

## Consequences

- Headline counts are records: 5,299 in v1.7.0 terms, 5,293 counted (the 6 engineered constructs are 6 distinct
  sequences). Source-entry counts (5,466 / 5,460) stay available beside them.
- In 9 records one source entry was assayed (E1) and an identical one was E2 by transfer. The record is E1; which
  entry was assayed stays a fact of its measurement. This is the only change of a call, and it is invisible in the
  per-entry compatibility views.
- Where v1.7.0 gave identical sequences different values, the record takes the value of its representative source
  entry (the evidence level excepted, above). The differing per-entry values are kept, so nothing is lost.
- The identification bundle stays the v1.7.0 bundle, because no call changes; it is rebuilt with the next release that
  changes science.
- The compatibility views are deprecated from v2.0.0 and may be dropped in a later major release.
