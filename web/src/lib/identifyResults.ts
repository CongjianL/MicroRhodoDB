import type { Detection, Verdict, VerdictFile } from "../data/identifyTypes";
import { DETECTIONS } from "./identifyJobs";
import type { JobOptions } from "./identifyServer";
import { DEFAULT_IDENTIFY_SEARCH } from "./identifySubmission";

export const DETECTION_LABELS: Record<Detection, string> = {
  type_I_rhodopsin: "Type-I rhodopsin",
  heliorhodopsin: "Heliorhodopsin",
  rhodopsin_like_not_type_I: "Rhodopsin-like, not Type-I",
  not_a_rhodopsin: "Not a rhodopsin",
};

export const STEP_LABELS = {
  domain: "Rhodopsin domain",
  tm: "TM helices",
  lysine: "Retinal Schiff-base lysine",
  motif: "Helix-C motif 85/89/96",
  clade: "Clade",
  hint: "Function hint",
  nearest: "Nearest records",
};

export const STATE_LABELS = {
  passed: "Passed",
  warning: "Warning",
  failed: "Failed",
  not_applicable: "Not applicable",
  not_run: "Not run",
  unavailable: "Not available",
};

export type Step = keyof typeof STEP_LABELS;
export const IDENTIFICATION_STEPS = Object.keys(STEP_LABELS) as Step[];
export type StepState = keyof typeof STATE_LABELS;

export function defaultStep(states: Record<Step, StepState>, tmDisabled = false): Step {
  return IDENTIFICATION_STEPS.find((step) => states[step] !== "passed"
    && !(states[step] === "not_run" && (step === "nearest" || (step === "tm" && tmDisabled)))) ?? "clade";
}

export function referenceTip(v: Verdict) {
  return v.detection === "type_I_rhodopsin" && v.clade_lwr == null
    ? v.identical_records.find((record) => record.is_reference_tip)
    : undefined;
}

export function stepStates(v: Verdict, searched: boolean | undefined): Record<Step, StepState> {
  const negative = v.detection === "not_a_rhodopsin";
  const typeI = v.detection === "type_I_rhodopsin";
  // The helix-C motif is read on PF01036 only; the retinal lysine wherever the verdict file reports it (Type-I
  // queries, and from v2.1 heliorhodopsins, which then need it).
  const motifApplicable = !negative && v.detection !== "heliorhodopsin" && v.domain_model !== "PF18761";
  return {
    domain: v.domain_model === undefined ? "unavailable" : v.domain_model ? "passed" : "failed",
    tm: v.tm_status === "predicted"
      ? v.tm_helices == null ? "unavailable" : v.tm_helices === 7 ? "passed" : "warning"
      : v.tm_status ?? (negative ? "not_applicable" : "unavailable"),
    lysine: negative || v.retinal_lysine === null ? "not_applicable"
      : v.retinal_lysine === undefined ? (motifApplicable ? "unavailable" : "not_applicable")
      : v.retinal_lysine ? "passed" : "failed",
    motif: !motifApplicable ? "not_applicable" : v.helixC_motif && !v.helixC_motif.includes("-") ? "passed" : "warning",
    clade: !typeI || v.classification === "not_classified" ? "not_applicable"
      : v.classification !== "assigned" || v.placement_flag ? "warning" : "passed",
    hint: v.function_hint ? "passed" : v.clade_id ? "warning" : "not_applicable",
    nearest: negative ? "not_applicable" : searched === false || v.nearest_records === null ? "not_run"
      : v.nearest_records === undefined ? "unavailable" : v.nearest_records.length ? "passed" : "warning",
  };
}

/** Legacy files can have per-query nearest records even if search provenance is missing. */
export function nearestWasSearched(file: VerdictFile, options?: JobOptions): boolean | undefined {
  if (file.nearest_search || file.verdicts.some((v) => Array.isArray(v.nearest_records))) return true;
  if (file.nearest_search === null || options?.nearest === false || file.verdicts.some((v) => v.nearest_records === null)) return false;
  return undefined;
}

export function reproductionCommand(file: VerdictFile, options?: JobOptions): string | null {
  const tm = file.tm_prediction;
  const search = file.nearest_search;
  const searched = nearestWasSearched(file, options);
  const mode = tm?.mode ?? (options?.tm === false ? "none" : undefined);
  if (!mode || (searched !== false && !search)) return null;

  const args = ["mrdb-identify", "queries.faa", "--release", `v${file.dataset_release}`, "--tm", mode];
  if (tm?.max_queries != null) args.push("--tm-max", String(tm.max_queries));
  if (tm?.max_length != null) args.push("--tm-max-length", String(tm.max_length));
  if (!search) args.push("--no-nearest");
  else {
    const defaults = DEFAULT_IDENTIFY_SEARCH;
    if (search.reference_set !== defaults.reference_set) args.push("--reference-set", search.reference_set);
    if (search.max_nearest !== defaults.max_nearest) args.push("--max-nearest", String(search.max_nearest));
    if (search.evalue !== defaults.evalue) args.push("--evalue", String(search.evalue));
    if (search.min_identity !== null) args.push("--min-identity", String(search.min_identity));
  }
  return [...args, "-o", "verdicts.tsv", "--json", "verdicts.json"].join(" ");
}

export const PAGE_SIZE = 50;
export const SPECIAL_CLADES = ["unassigned", "not_classified"] as const;
export const SORT_COLUMNS = ["query", "length", "verdict", "score", "domain", "tm", "lysine", "motif", "clade", "hint", "nearest"] as const;
type Sort = typeof SORT_COLUMNS[number] | "input";
const HINTS = ["any", "with", "without"] as const;
const HIT_LIMITS = ["4", "1", "all"] as const;
const EVIDENCE = ["any", "E1", "E2", "E3", "E4", "E5"] as const;

function choice<T extends string>(value: string | null, choices: readonly T[], fallback: T): T {
  return choices.find((item) => item === value) ?? fallback;
}

function positiveIndex(value: string | null, fallback: number) {
  return value && /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value)) ? Number(value) : fallback;
}

export function readOverviewState(params: URLSearchParams, clades: readonly string[] = []) {
  return {
    detection: choice(params.get("verdict"), ["all", ...DETECTIONS], "all"),
    find: params.get("q") ?? "",
    clade: choice(params.get("clade"), [...clades, ...SPECIAL_CLADES], ""),
    hint: choice(params.get("hint"), HINTS, "any"),
    warnings: params.get("warnings") === "1",
    sort: choice(params.get("sort"), SORT_COLUMNS, "input" as Sort),
    direction: choice(params.get("dir"), ["asc", "desc"], "asc"),
    page: positiveIndex(params.get("page"), 1),
  };
}

export function readNearestState(params: URLSearchParams, queryCount = 0) {
  const identity = params.get("identity") ?? "";
  const query = positiveIndex(params.get("query"), 0);
  return {
    query: query <= queryCount ? query : 0,
    limit: choice(params.get("hits"), HIT_LIMITS, "4"),
    evidence: choice(params.get("evidence"), EVIDENCE, "any"),
    identity: /^-?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?$/i.test(identity) && Number(identity) >= 0 && Number(identity) <= 100 ? identity : "",
    page: positiveIndex(params.get("page"), 1),
  };
}

function saveState<T extends object>(state: T, defaults: T, keys: Record<keyof T, string>) {
  const params = new URLSearchParams();
  for (const key of Object.keys(keys) as (keyof T)[]) {
    if (state[key] !== defaults[key]) params.set(keys[key], state[key] === true ? "1" : String(state[key]));
  }
  return params;
}

export function overviewParams(state: ReturnType<typeof readOverviewState>) {
  return saveState(state, readOverviewState(new URLSearchParams()), {
    detection: "verdict", find: "q", clade: "clade", hint: "hint", warnings: "warnings", sort: "sort", direction: "dir", page: "page",
  });
}

export function nearestParams(state: ReturnType<typeof readNearestState>) {
  return saveState(state, readNearestState(new URLSearchParams()), {
    query: "query", limit: "hits", evidence: "evidence", identity: "identity", page: "page",
  });
}
