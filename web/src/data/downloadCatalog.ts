import { IDENTIFY_LABEL, RELEASE_LABEL } from "./release";

const REPO = "https://github.com/CongjianL/MicroRhodoDB";
export const rawFile = (path: string) => `${REPO}/raw/${RELEASE_LABEL}/${path}`;
export const releaseAsset = (name: string, tag = IDENTIFY_LABEL) => `${REPO}/releases/download/${tag}/${name}`;
export const mirrorAsset = (name: string, tag = IDENTIFY_LABEL) => `https://microrhododb.org/downloads/${tag}/${name}`;
/** The structure files and detection profiles are those of v1.7.0: v2 releases use them unchanged. */
const DISCOVERY_TAG = "v1.7.0";
/** The reference package of MR_RT_005 is published with v2.1.0, the release that introduced the tree. */
const TREE_TAG = "v2.1.0";
export const releasesPage = `${REPO}/releases`;
export const databaseCommand = { label: "Python API", command: `pip install microrhododb==${RELEASE_LABEL.slice(1)}` };
export const TREE_DIR = "refpkg/MR_RT_005";

interface CatalogFile {
  path: string;
  label: string;
  description: string;
}
export const databaseFiles: CatalogFile[] = [
  { path: "microrhododb_v2.2.0_sequences.fasta", label: "All sequences (FASTA)", description: "Protein sequence of every record, with its UniProtKB source entries." },
  { path: "db/microrhododb_v2.2.0.sqlite", label: "Core database (SQLite)", description: "Current records, source entries, measurements and publications." },
  { path: "db/microrhododb_v2.2.0_audit.sqlite", label: "Audit database (SQLite)", description: "Curation history, validation results and superseded values." },
  { path: "microrhododb_v2.2.0_parquet.tar.gz", label: "Core tables (Parquet)", description: "All 46 tables and their checksums in one archive." },
  { path: "data_dictionary_v220.tsv", label: "Core data dictionary", description: "Definitions of the core tables and columns." },
  { path: "data_dictionary_audit_v220.tsv", label: "Audit data dictionary", description: "Definitions of the audit tables and columns." },
  { path: "db/microrhododb_env_v0.3.0.sqlite", label: "Environmental database (MicroRhodoDB-Env v0.3.0)",
    description: "23,834 rhodopsin-family sequences from GTDB R232 and ten MGnify genome catalogues. A separate database, not counted in MicroRhodoDB." },
];
export const structureAssets: ReleaseAsset[] = [
  { name: `mrdb-structure-index_${DISCOVERY_TAG}.tsv`, label: "Structure index (v1.7.0 snapshot)",
    description: "Links and quality metrics for experimental and predicted structures by record, as of v1.7.0. The current PDB links are in the core database.",
    bytes: 627488, sha256: "de07c8d7032fe5838bf3a17b91e0f7e6193fa73f3f217c365b3447c9fc9c2fee", tag: DISCOVERY_TAG },
  { name: `mrdb-experimental-structures_${DISCOVERY_TAG}.tar.gz`, label: "Experimental structures archive (v1.7.0 snapshot)",
    description: "438 compressed mmCIF files from the Protein Data Bank, with the structure index, as of v1.7.0. The v2.2.0 links cover 439 PDB entries (3A7K and 8GI8 added, 7DOH removed); the core database lists them.",
    bytes: 58180508, sha256: "e25c69c67405d334e576532386f4c1e1c1247cb89769b8d8e5722a04f442ad10", tag: DISCOVERY_TAG },
  { name: `mrdb-fetch-alphafold_${DISCOVERY_TAG}.sh`, label: "AlphaFold fetch script",
    description: "Download models listed in the structure index with sh and curl.",
    bytes: 1568, sha256: "154246fd61c6565a774c515a83fd5179fe181dbc62874c1a793a415ea7d3eb61", tag: DISCOVERY_TAG },
];
export const treeFiles: CatalogFile[] = [
  { path: "tree/MR_RT_005.rooted.treefile", label: "Reference tree (Newick)", description: "Rooted MR_RT_005 tree with the support of each branch." },
  { path: "clades/MR_CLD5_clades.tsv", label: "Clade table", description: "MR_CLD5 clades with their support in each tree search." },
  { path: "clades/MR_CLD5_tips.tsv", label: "Tip-to-clade table", description: "MR_CLD5 clade assignments of the reference tips." },
];

export interface ReleaseAsset {
  name: string;
  label: string;
  description: string;
  bytes: number;
  sha256: string;
  /** The GitHub Release and mirror folder of the file, when it is not that of identification. */
  tag?: string;
}
export const bundle: ReleaseAsset = {
  name: "mrdb-identify-bundle_v2.2.0.tar.gz", label: "Identification bundle",
  description: "Release data, detection profiles and reference files required by mrdb-identify.",
  bytes: 1421415, sha256: "e8e25727bbd66608a05a0a5152cc056be87ae112761978db994672d51ad2dc37",
};
export const detection: ReleaseAsset = {
  name: "mrdb-detection-hmms_v1.7.0.tar.gz", label: "Detection HMMs and seeds",
  description: "Pfam domain and family profiles, seed sequences and metadata for detection.",
  bytes: 194864, sha256: "5aef464ad0cd9478de9f3bc26fea803b1d70ba662d1e069b59050e2906e5f445", tag: DISCOVERY_TAG,
};
export const reference: ReleaseAsset = {
  name: "mrdb-refpkg-MR_RT_005_v2.1.0.tar.gz", label: "Full reference package",
  description: "MR_RT_005 tree, alignments, placements, placement models and clade tables.",
  bytes: 2444860, sha256: "a93480492fda78f64937354951c015c236757cd510a21940c564894cad41d8ad", tag: TREE_TAG,
};

export const referenceSets = [
  { level: "E1", records: 117, bytes: 42701, sha256: "1004251316c36fe738d0b1d937dfc760a8510f0e1050bc77aecbb852aa541aad" },
  { level: "E2", records: 256, bytes: 83113, sha256: "93bd4d1c12deb20d3f6ae764af3ae52fb729d84bcc5ede7d8820ac7056ecd185" },
  { level: "E3", records: 1574, bytes: 464255, sha256: "376a7422ecad8a7748ed440e4cfe92bdaf933c7fe9527f199504267dd4e3ccd0" },
  { level: "E4", records: 2285, bytes: 689610, sha256: "4455f54481bf15be35b99133d45a7d90fe08a0d7aaa611da8e9b2e2475f0cab0" },
  { level: "E5", records: 5172, bytes: 1741482, sha256: "9e72ebac6a8bfd47dd1fb2e0eb4c6cb8d841c9f59077e4cbc1c1a503a86b17d0" },
] as const;
export const referenceSetAsset = (level: string) => `mrdb-reference-set_${IDENTIFY_LABEL}_${level}.faa`;
export const referenceSetLabel = (level: string) => level === "E1" ? level : `E1–${level}`;

export const IDENTIFY_VERSION = "2.2.0";
export const installCommands = [
  { label: "Conda (includes the tools; Bioconda may still offer 2.1.0, which cannot fetch the v2.2.0 bundle: check mrdb-identify --version, or use one of the other installations)", command: "conda install -c conda-forge -c bioconda mrdb-identify" },
  { label: "Linux environment and Python package", command: `curl -fsSLO https://raw.githubusercontent.com/CongjianL/MicroRhodoDB/main/workflow/envs/identify.yml
conda env create -f identify.yml
conda activate mrdb-identify
pip install mrdb-identify==${IDENTIFY_VERSION}` },
  { label: "Fetch the identification bundle after a Conda or PyPI installation", command: `mrdb-identify fetch ${IDENTIFY_LABEL}` },
  { label: "Docker (includes the tools and bundle)", command: `docker run --rm --platform linux/amd64 -v "$PWD:/work" -w /work --user "$(id -u):$(id -g)" \\
  ghcr.io/congjianl/mrdb-identify:${IDENTIFY_VERSION} my_proteins.faa -o verdicts.tsv --json verdicts.json` },
];
