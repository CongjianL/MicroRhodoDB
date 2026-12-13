import type { JobOptions, SearchParameters } from "./identifyServer";

export interface IdentifyDraft {
  fasta: string;
  name: string;
  options: JobOptions;
  search: SearchParameters | null;
  sequencesGone: boolean;
}

let draft: IdentifyDraft | null = null;

export function storeIdentifyDraft(value: IdentifyDraft) {
  draft = value;
}

export function takeIdentifyDraft() {
  const value = draft;
  draft = null;
  return value;
}
