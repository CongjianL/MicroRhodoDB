---
status: accepted
---

# A rhodopsin domain is its merged hits; identification follows the domain rules of its release

Up to v2.0.1 every domain-based step takes a protein's single best-scoring PF01036 or PF18761 hit. Two reviews of the
over-long proteins in v2.0.1 (2026-12-18) showed what that misses: HMMER reports 52 domains in pieces, so the v1.5
trim cut them short, five MR_RT_003/MR_RT_004 tips among them (18-40% of the domain lost); the second domain of
tandem proteins is ignored, so MRDB001935, whose only retinal lysine is in its second domain, is a boundary-family
record; no release stores domain coordinates; identification searched nearest records and predicted TM helices on
whole proteins, fusion partners included; and 38 heliorhodopsins have no retinal lysine, among them MRDB005189, which
v1.4 had rejected.

From v2.1.0 a protein's rhodopsin domains are its PF01036/PF18761 hits with the pieces of each domain merged
(`tools/rhodopsin_domains.py`): collinear hits of one model within 150 residues are one domain, hits that cover the
model again are another, and of two models covering the same residues the better one is kept, all at the fixed
search space of ADR 0001. A release stores them in `record_domain` with each domain's residue at the retinal site
(`pipeline/v210/record_domain.py`); trees are trimmed to the merged domain (`pipeline/v210/domain_trim_v210.py`);
and a heliorhodopsin needs a lysine at the retinal site of some domain, as a Type-I member does
(`pipeline/v210/heliorhodopsin_rule.py`, applied only as signed curation decisions).

Identification reports the merged domain and reads it for nearest records and TM helices against every release,
because neither changes a verdict (ADR 0003, ADR 0004). What does change a verdict — the trim before placement,
the helix-C motif and E1 neighbours read from the domain, and the heliorhodopsin lysine — follows the release
identified against (`run.domain_rules`: v2.1.0 and later), so a query keeps meeting the rules its release's records
were built with (ADR 0001) and verdicts against v1.7.0 do not change.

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
- Five tips change when the next reference tree is built; that tree and its bundle switch identification to the v2.1
  trim together.
- `record_domain` lists HMMER's evidence as is: five proteins under 450 aa show a partial second domain that
  overlaps the first, which curation should read as possible internal repeats rather than as tandem proteins.
