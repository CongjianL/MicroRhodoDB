# mrdb-identify

Identify protein sequences against a frozen MicroRhodoDB release. Install the
pinned HMMER, DIAMOND, MAFFT and EPA-ng environment first.

```sh
curl -fsSLO https://raw.githubusercontent.com/CongjianL/MicroRhodoDB/main/workflow/envs/identify.yml
conda env create -f identify.yml
conda activate mrdb-identify
pip install mrdb-identify==1.7.3
mrdb-identify fetch v1.7.0
mrdb-identify queries.faa -o verdicts.tsv --json verdicts.json
```

Each query receives a detection, classification and function hint. The separate
nearest-record table ranks release accessions in the selected reference set.
Use `--reference-set E3` to search E1 through E3, or
`mrdb-identify reference-sets --help` to list and export the sets.
