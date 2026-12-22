# MicroRhodoDB

A versioned, evidence-aware knowledgebase of Type-I microbial rhodopsins, and the identification of new protein
sequences against a frozen release of it.

## Release content

**Record**:
One unique protein sequence curated into a release, with its MRDB accession, membership status and function-evidence
level. Before v2.0.0 a record was one UniProtKB protein, so identical sequences were separate records.
_Avoid_: entry, hit, sequence (for release content)

**Source entry**:
One UniProtKB protein whose sequence is a record's sequence. A record has one or more source entries; organism,
cross-references and structure links belong to the source entry.
_Avoid_: record (for a UniProtKB protein), member, duplicate

**Counted record**:
A record that enters the release's statistics: every record except engineered constructs.
_Avoid_: active record, eligible record

**Evidence level**:
E1-E5, the strength of evidence behind a record's function call. Only records have evidence levels.
_Avoid_: confidence, accuracy tier

**Measurement**:
One experimentally determined property of one source entry (a function class, transported ion, direction, λmax or
photocycle), with its conditions and publications. Measurements are what E1 calls rest on.
_Avoid_: trait, annotation, assertion

**Occurrence**:
One gene in one sequenced genome that encodes a record's or an environmental record's sequence.
_Avoid_: locus, hit, genome match

**Environmental record**:
A rhodopsin-family sequence in MicroRhodoDB-Env, with an MRDBE accession and a score from the frozen scorer. It has
no membership status or evidence level and is never counted as a record.
_Avoid_: record (unqualified), candidate

**Audit file**:
The part of a release that keeps superseded values, legacy tables, curation decisions and validation results beside
the current facts.
_Avoid_: archive, history database, legacy file

## Identification

**Query**:
A protein sequence supplied by a user for identification. A query is never a record and is never added to a release
by identification.
_Avoid_: input record, user record

**Identification**:
The verdict for one query against one frozen release, made of its detection, classification and function hint.
_Avoid_: prediction, annotation (for queries)

**Detection**:
The part of identification that decides which family a query belongs to: Type-I rhodopsin, heliorhodopsin,
rhodopsin-like (not Type-I), or not a rhodopsin.
_Avoid_: membership (reserved for records)

**Rhodopsin domain**:
The part of a protein that matches the PF01036 (Type-I) or PF18761 (heliorhodopsin) model. HMMER may report one
domain as several hits when a long loop interrupts it; those pieces are one domain. A protein with the model matched
again, over the same part of the model, has two domains (a tandem protein). Each domain has its own residue at the
retinal Schiff-base site (`record_domain`, from v2.1.0).
_Avoid_: hit, envelope (one hit's boundaries), core (the domain's 7-TM part)

**Detection outcome**:
One of four: **Type-I rhodopsin**, **heliorhodopsin**, **rhodopsin-like, not Type-I** (a rhodopsin domain, but not
detected as Type-I), or **not a rhodopsin** (no rhodopsin domain).
_Avoid_: candidate, boundary family, member (curated record statuses with their own rules)

**Classification**:
The part of identification that places a query in a reference clade. Only queries detected as Type-I rhodopsins are
classified; a classified query is either in a clade or **unassigned**.
_Avoid_: subfamily assignment

**Identical record**:
A release record whose sequence equals the query's. It is shown beside the identification and never replaces it.
_Avoid_: match, twin

**Reference set**:
The release records at or above one chosen evidence level (E1, E1-E2, ... E1-E5) that a query's nearest records are
searched in. Decoys and engineered constructs are never in a reference set. Choosing a different reference set never
changes an identification.
_Avoid_: tier, E-level database, search database

**Nearest record**:
A record of the chosen reference set that is among the most similar to a query, shown with its evidence level beside
the identification. Records sharing one MRDB accession count as one nearest record. Like an identical record, it
never replaces or changes the identification.
_Avoid_: hit, match, neighbour (for what users see)

**Query alignment**:
A protein alignment of a query's rhodopsin domain with bacteriorhodopsin (for PF01036) and its top nearest records.

**Identification bundle**:
The versioned set of files from one release that identification needs, the same for online and local
identification.
_Avoid_: refpkg (the reference tree package is only one part of it), data pack

**Identification job**:
One online submission of queries, identified together against the release the website serves. Its queries and
verdicts expire after a fixed time; it is never part of a release.
_Avoid_: task, run, request, search (the website's similarity search is a different thing)

**Proteome scan**:
The identification of every protein in one organism's proteome, reporting the proteins that have a rhodopsin domain
and counting the rest, including proteins too short or too long to identify. Each protein gets the same
identification it would get on its own.
_Avoid_: candidate search (candidate is a curated record status), genome mining

**Verdict file**:
The identifications of a set of queries against one named release and identification bundle, as an identification job
or a local identification writes them.
_Avoid_: results file, output, report

**Function hint**:
A likely molecular function proposed for a query: the function of the nearest E1 record in its clade when the helix-C motifs are equal, given only to a Type-I member (a query identical to a member record, or one that meets the member criteria). It is a hypothesis, never an evidence level.
_Avoid_: function call, function transfer, predicted function

**Identification report**:
The steps behind one identification, shown with it: rhodopsin domain, TM helices, retinal Schiff-base lysine, key motif, clade, function hint and nearest records. The report explains an identification; only detection, classification and the function hint make it.
_Avoid_: pipeline output, annotation

**TM-helix count**:
The number of transmembrane α-helices a predictor finds in a query's rhodopsin domain, and which predictor found them. Seven is what a rhodopsin is expected to have; any other count is a warning, never a different identification. Helices of a fusion partner are not counted.
_Avoid_: topology (unless the predicted orientation is meant), TM check
