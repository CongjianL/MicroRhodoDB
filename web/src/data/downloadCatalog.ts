import { RELEASE_LABEL } from "./release";

const REPO = "https://github.com/CongjianL/MicroRhodoDB";
export const rawFile = (path: string) => `${REPO}/raw/${RELEASE_LABEL}/${path}`;
export const releaseAsset = (name: string) => `${REPO}/releases/download/${RELEASE_LABEL}/${name}`;
export const mirrorAsset = (name: string) => `https://microrhododb.org/downloads/${RELEASE_LABEL}/${name}`;
export const releasesPage = `${REPO}/releases`;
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
const recordMetadata: ReleaseAsset = {
  name: `mrdb-record-metadata_${RELEASE_LABEL}.tsv`, label: "Record metadata",
  description: "Taxonomy, function, clade and structure annotations for each release record.",
  bytes: 3074545, sha256: "1f8ac427d8bce9224a6f52ca64121d3b5a161d4eff9736cda8cedbfab85073df",
};
export const databaseFiles: (CatalogFile | ReleaseAsset)[] = [
  { path: "tables/sequences_v170.fasta", label: "All sequences (FASTA)", description: "Protein sequences for all release records." },
  recordMetadata,
  { path: "tables/function_evidence_v170.tsv", label: "Function evidence", description: "Evidence supporting each record’s function call." },
  { path: "tables/publication_links_v170.tsv", label: "Publication links", description: "Links between publications and protein records." },
  { path: "tables/data_dictionary_v170.tsv", label: "Data dictionary", description: "Definitions of release tables and columns." },
];
export const structureAssets: ReleaseAsset[] = [
  { name: `mrdb-structure-index_${RELEASE_LABEL}.tsv`, label: "Structure index",
    description: "Links and quality metrics for experimental and predicted structures by record.",
    bytes: 627488, sha256: "de07c8d7032fe5838bf3a17b91e0f7e6193fa73f3f217c365b3447c9fc9c2fee" },
  { name: `mrdb-experimental-structures_${RELEASE_LABEL}.tar.gz`, label: "Experimental structures archive",
    description: "438 compressed mmCIF files from the Protein Data Bank, with the structure index.",
    bytes: 58180508, sha256: "e25c69c67405d334e576532386f4c1e1c1247cb89769b8d8e5722a04f442ad10" },
  { name: `mrdb-fetch-alphafold_${RELEASE_LABEL}.sh`, label: "AlphaFold fetch script",
    description: "Download models listed in the structure index with sh and curl.",
    bytes: 1568, sha256: "154246fd61c6565a774c515a83fd5179fe181dbc62874c1a793a415ea7d3eb61" },
];
export const treeFiles: CatalogFile[] = [
  { path: "tree/MR_RT_003.rooted.treefile", label: "Reference tree (Newick)", description: "Rooted MR_RT_003 tree used for identification." },
  { path: "clades/MR_CLD3_clades.tsv", label: "Clade table", description: "MR_CLD3 clade definitions for the reference tree." },
  { path: "clades/MR_CLD3_tips.tsv", label: "Tip-to-clade table", description: "MR_CLD3 clade assignments for reference tips." },
];

export interface ReleaseAsset {
  name: string;
  label: string;
  description: string;
  bytes: number;
  sha256: string;
}
export const bundle: ReleaseAsset = {
  name: "mrdb-identify-bundle_v1.7.0.tar.gz", label: "Identification bundle",
  description: "Release data, detection profiles and reference files required by mrdb-identify.",
  bytes: 1423786, sha256: "aa9af91330a66424a31b0eb373e230c469ba2488116c73d3c88096ac40a5a2a5",
};
export const detection: ReleaseAsset = {
  name: "mrdb-detection-hmms_v1.7.0.tar.gz", label: "Detection HMMs and seeds",
  description: "Pfam domain and family profiles, seed sequences and metadata for detection.",
  bytes: 194864, sha256: "5aef464ad0cd9478de9f3bc26fea803b1d70ba662d1e069b59050e2906e5f445",
};
export const reference: ReleaseAsset = {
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
  { label: "Conda (after the Bioconda release)", command: "conda install -c conda-forge -c bioconda mrdb-identify" },
  { label: "Linux environment and Python package", command: `curl -fsSLO https://raw.githubusercontent.com/CongjianL/MicroRhodoDB/main/workflow/envs/identify.yml
conda env create -f identify.yml
conda activate mrdb-identify
pip install mrdb-identify==${IDENTIFY_VERSION}` },
  { label: "Fetch the identification bundle after a Conda or PyPI installation", command: `mrdb-identify fetch ${RELEASE_LABEL}` },
  { label: "Docker (includes the tools and bundle)", command: `docker run --rm --platform linux/amd64 -v "$PWD:/work" -w /work --user "$(id -u):$(id -g)" \\
  ghcr.io/congjianl/mrdb-identify:${IDENTIFY_VERSION} my_proteins.faa -o verdicts.tsv --json verdicts.json` },
];
