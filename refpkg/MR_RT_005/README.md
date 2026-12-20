# MR_RT_005 reference package (canonical tree from MicroRhodoDB v2.1.0)

The MR_RT_003 tips without MRDB005035 (a heliorhodopsin without the retinal lysine), rebuilt with the v2.1 domain trim.
Clades on this tree use the scheme **MR_CLD5**. It replaces MR_RT_003 as the canonical tree; MR_RT_003 stays in the
database for the v1.7.0 compatibility views.

## Composition (471 tips)

| tip_role | n |
|---|---|
| cl0.6_representative | 394 |
| anchor_characterized | 57 |
| outgroup_heliorhodopsin | 14 |
| seed | 4 |
| boundary_schizorhodopsin (QBQ84355, QBQ84358; no records of the database) | 2 |

`tips.tsv`, `tips_annot.tsv`: role and annotation of every tip. Three records have two tips each (identical sequences:
MRDB000238, MRDB001659, MRDB003166); both tips are in the same clade.

## Build

1. **Alignment** (`alignment/`): whole rhodopsin domains (`tips.dom.faa`, `pipeline/v210/domain_trim_v210.py`; five tips
   gain the rest of a domain that HMMER reports in pieces), MAFFT L-INS-i, ClipKIT `kpic-smart-gap` (460 of 922 columns).
2. **Tree** (`tree/`): IQ-TREE 2.3.6, ModelFinder (BIC) **Q.pfam+F+I+R8**, UFBoot2 1000 + SH-aLRT 1000, three independent
   searches (`pipeline/v210/build_tree_v210.sh`).

   | run | seed | log-likelihood |
   |---|---|---|
   | run1 (release tree) | 1501 | -188410.41 |
   | run2 | 1502 | -188436.40 |
   | run3 | 1503 | -188441.47 |

   RF distances (`ml3.rfdist`, of 936 possible): 102, 150 and 116. The outgroup is monophyletic in all three.
3. **Clades** (`clades/`, `pipeline/v210/define_clades_v210.py`): a branch counts if it has UFBoot >= 95 and SH-aLRT >= 80
   together in at least two of the three searches. 18 level-1 clades (5-100 tips, 418 of 457 ingroup tips), two backbone
   groups of 4 tips and 28 subclades. Every table gives the support in each search (`ufboot_searches`,
   `sh_alrt_searches`). MR_CLD5_005, 012, 014, 017, 018 and B02 pass in two searches only. The rule was chosen on
   2026-12-20 after its results and those of the alternatives were seen (`clade_robustness_grid.tsv`).
   `clade_stability_primary.tsv` compares the clades with those each search gives alone; a low value for run1 (011-014,
   018) means that run1 alone joins the clade with its neighbours. Approved names: `curation/v210/clade_names_v210.tsv`.
4. **Placement** (`placement/`, `pipeline/v210/place_records_v210.sh`): the 4,833 records of v2.0.1 that are not tips,
   EPA-ng 0.3.8 under the tree's own model and, as sensitivity runs, LG+G4 and LG+R4. `model/*.epa.txt` are the model
   strings and `model/*.check.txt` the likelihood checks: EPA-ng must give IQ-TREE's likelihood with them. A record has a
   clade if its weight in the clade is >= 0.90 and its weighted pendant length <= 1.0: 3,592 placed records and 422 tips.
   None gets another clade under an LG model.
5. **Tree tables** (`tree_tables/`): nodes and edges for the database; `edge_id` = jplace edge number, the same in all
   three runs.

`tree/MR_RT_005.rooted.treefile` is rooted on the outgroup and carries each branch's own run1 support. In the rooted
files of MR_RT_003 and MR_RT_004 some supports stand one branch off (`curation/v210/corrections_to_published_clades.md`).

## Integrity

`shasum -a 256 -c SHA256SUMS` from this directory. The package is assembled by `pipeline/v210/make_refpkg_v210.py`. Run
logs are left out because they name the local machine.
