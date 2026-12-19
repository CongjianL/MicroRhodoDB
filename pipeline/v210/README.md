# pipeline/v210 — rhodopsin domains for v2.1.0

Steps for the next release that changes science (docs/adr/0006). None is applied to a published release.

| Step | Script | Writes |
|---|---|---|
| Domains of every record | `record_domain.py` | `record_domain` in the build copy of the next release, after its version is set; refuses a database unless every version it names is after 2.0.1 |
| Review against a release | `record_domain.py --report DIR` | `record_domain.tsv` with `record_domain.manifest.json`, `multi_domain.tsv`, `merged_domain.tsv` (read-only) |
| Heliorhodopsin lysine rule | `heliorhodopsin_rule.py` | unsigned curation decisions (`curation_v201_signed.tsv` format); reads the lysine from `record_domain` only, and only from a `record_domain.tsv` its manifest shows is complete for the release (release, record and domain counts, SHA-256) |
| Trim for the next tree | `domain_trim_v210.py` | trimmed FASTA and coordinates; `--all-domains` gives tandem domains their own tips |

The domain logic is `tools/rhodopsin_domains.py`; identification runs a frozen copy of it. Data dictionary entries
for `record_domain` are in `curation/v210/`.

Review against v2.0.1 (HMMER 3.4, the `mrdb` environment):

```sh
python pipeline/v210/record_domain.py --db microrhododb_v2.0.1.sqlite --hmm-dir refpkg/MR_RT_003/hmm --report out/
python pipeline/v210/heliorhodopsin_rule.py --db microrhododb_v2.0.1.sqlite \
    --record-domain out/record_domain.tsv --out out/proposed_heliorhodopsin.tsv
```

On v2.0.1 (2026-12-19) this gives 5,306 domains for 5,299 records:

- 52 records whose domain HMMER reports in pieces, so the v1.5 trim cut it short. Five are tree tips:
  MRDB001738, MRDB001873, MRDB002740 and the outgroup tips MRDB004909 and MRDB005063.
- 7 records with two domains. MRDB001935 and MRDB003333 are tandem proteins with two complete domains;
  MRDB001935's only retinal lysine is in its second domain (K603; R229 in the first). MRDB001872, MRDB002741,
  MRDB005067, MRDB005070 and MRDB005071 (313-436 aa) have a partial second domain over the same part of the model,
  possibly an internal repeat. In the last three the lysine is only in that second domain.
- 35 heliorhodopsins without a retinal lysine in any domain, proposed as `decoy_or_rejected`. That is the 38
  without one in `record_qc`, less MRDB005067, MRDB005070 and MRDB005071. MRDB005035 is an MR_RT_003 tip.
