/**
 * Plain-language summaries of the frozen policies, kept apart from the quoted policy text. The quoted text is read
 * from the v1.6.0 release metadata (audit.legacy_release_metadata) by the exporter; it is historical and may name v1
 * tables (for example function_evidence).
 */
export const POLICY_SOURCE =
  "Historical policy text from the v1.6.0 release metadata (audit.legacy_release_metadata); table names refer to the v1 schema.";

export const POLICY_SUMMARY = {
  conflict: "A call conflicts when the helix-C motif implies a different class. E1, E2 and curated-rule calls keep their class and are flagged; other conflicting E3 and E4 calls become E5 (unassigned).",
  engineered: "Engineered constructs are excluded from counts, coverage, E2 transfer references and benchmarks.",
  watchlist: "The Foldseek web-server hit lists were capped at 1,000 hits per query and database, and most queries reached the cap.",
} as const;
