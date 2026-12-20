/**
 * Dataset release the website is built from. Must equal data/current.json `dataset_release` and the `const` in
 * web/src/data/schemas/web-data.schema.json (checked by tests/unit/release.test.ts). Change all three together
 * when the website moves to a new dataset release.
 */
// The release of the identification bundle, which the server's health and every verdict file must name.
export const IDENTIFY_RELEASE = "2.1.0";
export const IDENTIFY_LABEL = `v${IDENTIFY_RELEASE}`;
export const IDENTIFY_DATABASE = {
  dataset_release: IDENTIFY_RELEASE,
  sha256: "f915f77ecd4da074f9fa584d5eb6803e489fb4f093346051584b36bd4ccf1d46",
} as const;

export const DATASET_RELEASE = "2.1.0";
export const RELEASE_LABEL = `v${DATASET_RELEASE}`;

/** The canonical reference tree of this release (docs/adr/0007); data/<release>/clades.json names the same one. */
export const TREE_ID = "MR_RT_005";
export const CLADE_SCHEME = "MR_CLD5";
/** The tree a release places queries and records on: branch numbers mean nothing on another tree. */
export function treeOfRelease(release: string): string {
  const [major, minor] = release.split(".").map(Number);
  return major > 2 || (major === 2 && minor >= 1) ? "MR_RT_005" : "MR_RT_003";
}
