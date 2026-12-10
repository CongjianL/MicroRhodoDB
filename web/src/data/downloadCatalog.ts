import { RELEASE_LABEL } from "./release";

const REPO = "https://github.com/CongjianL/MicroRhodoDB";
export const rawFile = (path: string) => `${REPO}/raw/${RELEASE_LABEL}/${path}`;
export const releaseAsset = (name: string) => `${REPO}/releases/download/${RELEASE_LABEL}/${name}`;
export const mirrorAsset = (name: string) => `https://microrhododb.org/downloads/${RELEASE_LABEL}/${name}`;
export const RELEASE_DIR = `releases/${RELEASE_LABEL}`;
export const TREE_DIR = "refpkg/MR_RT_003";

interface CatalogFile {
  path: string;
  label: string;
  description: string;
}
export const sqlite = {
  path: "db/microrhododb_v1.7.0.sqlite",
  asset: "microrhododb_v1.7.0.sqlite",
  label: "Complete database (SQLite)",
  description: "All release tables and views in one queryable database.",
};
export const databaseFiles: CatalogFile[] = [
  { path: "tables/sequences_v170.fasta", label: "All sequences (FASTA)", description: "Protein sequences for all release records." },
  { path: "tables/records_v170.tsv", label: "Records", description: "Identifiers, membership status, function and evidence level for each record." },
  { path: "tables/function_evidence_v170.tsv", label: "Function evidence", description: "Evidence supporting each record’s function call." },
  { path: "tables/record_clade_mr_cld4_v170.tsv", label: "Record clade assignments", description: "Record placements in the MR_CLD4 clades." },
  { path: "tables/mr_cld4_clades_v170.tsv", label: "MR_CLD4 clades", description: "Clade names and definitions." },
  { path: "tables/clade_function_consensus_v170.tsv", label: "Clade function consensus", description: "Consensus function and supporting evidence by clade." },
  { path: "tables/func_class_definition_v170.tsv", label: "Function classes", description: "Definitions and record counts for each function class." },
  { path: "tables/publication_links_v170.tsv", label: "Publication links", description: "Links between publications and protein records." },
  { path: "tables/genome_occurrence_v170.tsv", label: "Genome occurrences", description: "Rhodopsin occurrences in the genome survey." },
  { path: "tables/prevalence_phylum_v170.tsv", label: "Prevalence by phylum", description: "Rhodopsin prevalence across surveyed phyla." },
  { path: "tables/species_rhodopsin_profile_v170.tsv.gz", label: "Species rhodopsin profiles (gzip)", description: "Species-level results from the genome survey." },
  { path: "tables/engineered_constructs_v170.tsv", label: "Engineered constructs", description: "Engineered proteins and their wild-type references." },
  { path: "tables/data_dictionary_v170.tsv", label: "Data dictionary", description: "Definitions of release tables and columns." },
];
export const treeFiles: CatalogFile[] = [
  { path: "tree/MR_RT_003.rooted.treefile", label: "Reference tree (Newick)", description: "Rooted MR_RT_003 tree used for identification." },
  { path: "clades/MR_CLD3_clades.tsv", label: "Clade table", description: "MR_CLD3 clade definitions for the reference tree." },
  { path: "clades/MR_CLD3_tips.tsv", label: "Tip-to-clade table", description: "MR_CLD3 clade assignments for reference tips." },
];

interface Archive {
  name: string;
  label: string;
  description: string;
  bytes: number;
  sha256: string;
}
export const bundle: Archive = {
  name: "mrdb-identify-bundle_v1.7.0.tar.gz", label: "Identification bundle",
  description: "Release data, detection profiles and reference files required by mrdb-identify.",
  bytes: 1423786, sha256: "aa9af91330a66424a31b0eb373e230c469ba2488116c73d3c88096ac40a5a2a5",
};
export const detection: Archive = {
  name: "mrdb-detection-hmms_v1.7.0.tar.gz", label: "Detection HMMs and seeds",
  description: "Pfam domain and family profiles, seed sequences and metadata for detection.",
  bytes: 194864, sha256: "5aef464ad0cd9478de9f3bc26fea803b1d70ba662d1e069b59050e2906e5f445",
};
export const reference: Archive = {
  name: "mrdb-refpkg-MR_RT_003_v1.7.0.tar.gz", label: "Full reference package",
  description: "MR_RT_003 tree, alignments, placement models and clade tables.",
  bytes: 584156, sha256: "6504e4d2a8dac2fa8fc0c362fca07a1d61d8ef3ced0b7083f792d3b3adb5cff8",
};

export const referenceSets = [
  { level: "E1", records: 76, bytes: 24444, sha256: "32529e4ac5b8b937877ed570919dc374b75c33df5b908c121a47fcfa0c798f07" },
  { level: "E2", records: 174, bytes: 51996, sha256: "5ddd7c76a44e4f08cca76b6ecdeca225939e8a456ec68daf25a19e9bdeaeed90" },
  { level: "E3", records: 1306, bytes: 373065, sha256: "b9f00afbddfd520e10868114aa41cade5384a8c4259830bd8190b48cb83b7c93" },
  { level: "E4", records: 2308, bytes: 694262, sha256: "72fa710bf9bd6eb3f6f9a9c0b39b4e4263336deb74f9f301f21230fd0b3c18d7" },
  { level: "E5", records: 5191, bytes: 1745761, sha256: "7cd1341944ad8c70951ca7142a1c177f39da1f0e304030f7e20d1c9952261cf8" },
] as const;
export const referenceSetAsset = (level: string) => `mrdb-reference-set_${RELEASE_LABEL}_${level}.faa`;
export const referenceSetLabel = (level: string) => level === "E1" ? level : `E1–${level}`;

export const IDENTIFY_VERSION = "1.7.3";
export const installCommands = [
  { label: "Linux environment and Python package", command: `curl -fsSLO https://raw.githubusercontent.com/CongjianL/MicroRhodoDB/main/workflow/envs/identify.yml
conda env create -f identify.yml
conda activate mrdb-identify
pip install mrdb-identify==${IDENTIFY_VERSION}` },
  { label: "Fetch the identification bundle for the Python installation", command: `mrdb-identify fetch ${RELEASE_LABEL}` },
  { label: "Docker (includes the tools and bundle)", command: `docker run --rm --platform linux/amd64 -v "$PWD:/work" -w /work --user "$(id -u):$(id -g)" \\
  ghcr.io/congjianl/mrdb-identify:${IDENTIFY_VERSION} my_proteins.faa -o verdicts.tsv --json verdicts.json` },
];
