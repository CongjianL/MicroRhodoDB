# Gene-model checks for v2.1.0 (2026-12-19)

The curation review asked whether three deposited gene models are believable. Each was read on its genomic DNA (NCBI)
and against close relatives. All three retinal lysines are genuine sequence and all three models are wrong. The signed
statuses describe the deposited sequences (ADR 0005) and hold.

| Record | Deposited model | Finding | Corrected gene, v2.1 rules | Signed score |
|---|---|---|---|---|
| MRDB001935 | KZS92397.1, KV419410.1:173843-176651 | two adjacent genes joined | 271 aa (R229, 0.6206) and 275 aa (K230, 0.8700) | 0.8701 |
| MRDB003109 | KAF4626768.1, complement of JAAMPI010001087.1:16025-16951 | TM6 called an intron | 291 aa, 0.8794, if one indel is corrected | 0.7953 |
| MRDB005189 | XP_005823133.1, complement of NW_005434560.1:120277-132128 | separate gene inside a longer model | 359-409 aa, about 0.655 | 0.6394 |

**MRDB001935.** The first six exons have the lengths of KZT41311.1 (MRDB001964) and the last six those of KZT41312.1
(MRDB001965), adjacent genes on *S. suecicum* KV428023.1. In *S. niveocremeum* the first gene keeps its 51-nt intron
and stop codon (TAG at 174968) and the second its start codon (ATG at 175503). The join runs through introns of 19, 23
and 40 nt; the other introns of these genes are 47-60 nt. Split there, the proteins match MRDB001964 at 267/271 and
MRDB001965 at 270/275 residues. MRDB001935 is therefore not a natural tandem protein.

**MRDB003109.** The predicted 67-nt intron 2 encodes `GVWTIFLWFLYPIAWG`, helix 6 of its relatives
(`CGIWTIFLWFLYPIAWG` in MRDB001068). Reading through it needs an indel near a T-run (`GCCATTTTAC`) before K180. The
assembly is 12x Ion Torrent, which miscounts such runs, but a real frameshift cannot be excluded without reads or
transcripts. The record stays a candidate.

**MRDB005189.** Its heliorhodopsin lies in exon 6 alone (residues 1172-1500). Reading past the exon's edges gives
`ITVPQ` and `VFSV`-stop, the first and last residues of the single-exon paralog MRDB005188.

**Transcripts.** None are deposited for *Sistotremastrum* or *Cudoniella acicularis*. In *Guillardia theta*, MRDB005188
and MRDB005189 match none of 23,390 ESTs and 52,725 assembled transcripts (the other 47 records of the species all
have matches) and none of 8 million RNA-seq reads (4 million each from SRR747855 and SRR6475614, where three control
transcripts were detected). Expression under other conditions is not excluded.

**MRDB003333** was cited as a precedent for MRDB001935's route. Its two domains are 98.7% identical over 155 residues,
a recent duplication or an assembly error; it should not serve as a precedent. MRDB001935's route2 assignment rests on
the curator's decision V210-D3.

The flags proposed from this are in `curation_v210_gene_models_unsigned.tsv`; `build_v210.py` does not read that file.
`tree_exclusions_v210.tsv` lists the deposited sequences to leave out of the next reference trees.
