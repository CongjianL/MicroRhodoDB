# MicroRhodoDB

A versioned, evidence-aware knowledgebase of Type-I microbial rhodopsins, and the identification of new protein
sequences against a frozen release of it.

## Release content

**Record**:
A UniProtKB protein curated into a release, with an MRDB accession, a membership status and a function-evidence level.
_Avoid_: entry, hit (for release content)

**Evidence level**:
E1-E5, the strength of evidence behind a record's function call. Only records have evidence levels.
_Avoid_: confidence, accuracy tier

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

**Identification bundle**:
The versioned set of files from one release that identification needs, the same for online and local
identification.
_Avoid_: refpkg (the reference tree package is only one part of it), data pack

**Identification job**:
One online submission of queries, identified together against the release the website serves. Its queries and
verdicts expire after a fixed time; it is never part of a release.
_Avoid_: task, run, request, search (the website's similarity search is a different thing)

**Verdict file**:
The identifications of a set of queries against one named release and identification bundle, as an identification job
or a local identification writes them. The website opens it.
_Avoid_: results file, output, report

**Function hint**:
A likely molecular function proposed for a query. It is a hypothesis, never an evidence level.
_Avoid_: function call, function transfer, predicted function
