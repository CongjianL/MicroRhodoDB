---
status: accepted
---

# A rhodopsin domain is its merged hits; identification follows the domain rules of its release

Up to v2.0.1 every domain-based step takes a protein's single best-scoring PF01036 or PF18761 hit. Two reviews of the
over-long proteins in v2.0.1 (2026-12-18) showed what that misses: HMMER reports 52 domains in pieces, so the v1.5
trim cut them short, five MR_RT_003/MR_RT_004 tips among them (18-40% of the domain lost); the second domain of
two-domain proteins is ignored, so MRDB001935, whose only retinal lysine is in its second domain, is a boundary-family
record; no release stores domain coordinates; identification searched nearest records and predicted TM helices on
whole proteins, fusion partners included; and 38 heliorhodopsins have no retinal lysine, which no rule required. The
reviews of this decision (2026-12-19) added that a single hmmalign path cannot bridge the loop that splits a domain
either: the release's lysine calls miss the lysine of 20 records whose site lies in a later piece or a second domain
(MRDB005189 among them, K1488), including 9 of those 38 heliorhodopsins.

From v2.1.0 a protein's rhodopsin domains are its PF01036/PF18761 hits with the pieces of each domain merged
(`tools/rhodopsin_domains.py`): collinear hits of one model with at most 150 residues between them are one domain,
hits that cover the model again are another, and of two models covering the same residues the one with the better
single hit is kept, all at the fixed search space of ADR 0001 and at the precision domtblout prints. A protein's
primary domain is the best domain of the model with the best single hit, the model the frozen scorer detects with,
so the domain a tree, a motif or a report reads is always of the family the call is about. A release stores the
domains in `record_domain` with each domain's residue at the retinal site (`pipeline/v210/record_domain.py`); trees
are trimmed to the primary domain (`pipeline/v210/domain_trim_v210.py`); and a heliorhodopsin needs a lysine at the
retinal site of some domain, as a Type-I member does (`pipeline/v210/heliorhodopsin_rule.py`, applied only as signed
curation decisions).

Identification selects one domain per query and every step that reads a domain reads it: the report (bounds,
score, coverage, retinal site), the query alignment, nearest records and TM helices against every release, because
none of these changes a verdict (ADR 0003, ADR 0004). Before v2.1 the selected domain is the one holding the frozen
best hit, merged with its own pieces, so the report describes the domain the verdict was made from. What does change
a verdict follows the release identified against (`run.domain_rules`: v2.1.0 and later, read from either layout of
`release_metadata`; a database whose release cannot be read is refused): the selected domain becomes the primary
domain as above, placement trims to it, the helix-C motif and E1 neighbours read it, and a heliorhodopsin needs a
lysine at the retinal site of one of its domains (a query without a domain has none), which the report then shows.
A query thus keeps meeting the rules its release's records were built with (ADR 0001), and verdicts against v1.7.0
do not change.

hmmalign aligns one domain per sequence, and the residues around a domain can change its path: cutting a protein to
its domain moves match states in 205 of 4,810 PF01036 proteins of v1.7.0. The steps built on hmmalign (the query
alignment, and from v2.1 the helix-C motif) therefore read the whole protein, as the records and nearest records are
read, and read the selected domain only when the protein has another domain of the same model, which hmmalign could
align instead (a tandem protein). A nearest record identical to such a query is then aligned from the same segment,
so a query and its identical record always share one row.

## Considered options

- **Fix the v1.5 trim in place.** Rejected: MR_RT_003 and MR_RT_004 were built with it, and identification against
  them must trim queries the way their tips were trimmed. `pipeline/v150/domain_trim.py` stays the record of that.
- **Switch identification to the new rules at once.** Rejected: queries against v1.7.0 would get calls its records
  do not have (MRDB005035 as a query would stop being a heliorhodopsin while its record stays one).
- **Add the domains to the verdict file.** Deferred: the website refuses unknown schema versions, so a new field
  means releasing the server and the site together; the release database carries the domains first.
- **Re-score membership on the domain** (seed coverage and hydropathy over the domain, not the whole protein).
  Deferred to a scorer revision: it moves scores across the 0.86 member threshold (MRDB002680, MRDB002836,
  MRDB002958) and needs its own validation.

## Consequences

- A tandem protein can be reviewed domain by domain; whether a record's call should come from its best intact domain
  (MRDB001935) is decided by curation for v2.1.0, not by this rule.
- Two domains in a deposited sequence are not proof of a natural tandem. The gene-model checks of 2026-12-19
  (`curation/v210/gene_model_checks_v210.md`) found that MRDB001935 joins two adjacent genes. The call still describes
  the deposited sequence (ADR 0005); a gene-model flag says that the model is wrong.
- Five tips change when the next reference tree is built; that tree and its bundle switch identification to the v2.1
  trim together.
- `record_domain` lists HMMER's evidence as is: five proteins under 450 aa show a partial second domain that
  overlaps the first by more than 20 model states. MRDB005067, MRDB005070 and MRDB005071 are paralogs of
  heliorhodopsins whose pieces do merge (MRDB005064, MRDB005066, MRDB005068, MRDB005073), so curation should read
  them as one domain whose pieces HMMER let overlap, not as tandem proteins.
- A domain's retinal site is read from the piece that covers it, with 15 residues each side. The 20 records whose
  release calls miss a lysine this way are listed for curation (`lysine_missed.tsv`); their calls change only by
  signed decision.
- The curation review of the dry run (2026-12-19; `curation/v210/`) added three rules. A PF18761 piece that reaches
  the retinal site may share up to 64 model states with a piece that ends before it, within 380 residues. A record's
  call is made from its call domain, the best domain of the primary model with a retinal lysine (MRDB001935: domain
  2). A signed decision may set a retinal site the alignment cannot place (MRDB005113: K329), recorded as curated.
  From v2.1, identification reads a query's lysine the same way, from the domains of its primary model, curated sites
  of an identical record included, and rescores it with the frozen weights, so a query scores as its corrected record
  does.
