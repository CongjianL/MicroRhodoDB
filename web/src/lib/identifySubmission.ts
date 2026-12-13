import type { JobOptions, SearchParameters } from "./identifyServer";

export const DEFAULT_JOB_OPTIONS: JobOptions = { tm: true, nearest: true };
export const DEFAULT_IDENTIFY_SEARCH: SearchParameters = {
  reference_set: "E5", max_nearest: 10, evalue: 1e-5, min_identity: null,
};

export interface SearchFields {
  level: string;
  maximum: string;
  evalue: string;
  identity: string;
}

export function searchFields(search = DEFAULT_IDENTIFY_SEARCH): SearchFields {
  return {
    level: search.reference_set,
    maximum: String(search.max_nearest),
    evalue: search.evalue < 0.001 ? search.evalue.toExponential() : String(search.evalue),
    identity: search.min_identity === null ? "" : String(search.min_identity),
  };
}

export function submissionSettings(options: JobOptions, fields: SearchFields): JobOptions & SearchParameters {
  const maximum = Number(fields.maximum);
  const evalue = Number(fields.evalue);
  const identity = fields.identity === "" ? null : Number(fields.identity);
  // Disabled fields can contain unfinished edits. Send valid settings so the server can validate either mode.
  return {
    ...options,
    reference_set: fields.level,
    max_nearest: Number.isInteger(maximum) && maximum >= 1 && maximum <= 50 ? maximum : DEFAULT_IDENTIFY_SEARCH.max_nearest,
    evalue: evalue > 0 && evalue <= 10 ? evalue : DEFAULT_IDENTIFY_SEARCH.evalue,
    min_identity: identity !== null && identity >= 0 && identity <= 100 ? identity : null,
  };
}
