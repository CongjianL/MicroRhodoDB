/**
 * Dataset release the website is built from. Must equal data/current.json `dataset_release` and the `const` in
 * web/src/data/schemas/web-data.schema.json (checked by tests/unit/release.test.ts). Change all three together
 * when the website moves to a new dataset release.
 */
// Identification stays on its own frozen bundle, including verdict and server validation.
export const IDENTIFY_RELEASE = "1.7.0";
export const IDENTIFY_LABEL = `v${IDENTIFY_RELEASE}`;
export const IDENTIFY_DATABASE = {
  dataset_release: IDENTIFY_RELEASE,
  sha256: "06d2bd8b50bb86c3b7652f20fd514e37cf4ab0afe445f6c378aa12ebfacd0974",
} as const;

export const DATASET_RELEASE = "2.0.1";
export const RELEASE_LABEL = `v${DATASET_RELEASE}`;
