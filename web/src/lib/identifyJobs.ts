import { isIdentifyJobId } from "./identifyConfig";
import type { Detection, Verdict } from "../data/identifyTypes";
import type { JobOptions, JobStatus, SearchParameters } from "./identifyServer";
import { DEFAULT_JOB_OPTIONS } from "./identifySubmission";

export const IDENTIFY_JOBS_KEY = "mrdb.identify.jobs.v1";
export const DAY_MS = 86_400_000;
export const JOB_HISTORY_MS = 30 * DAY_MS;
const JOB_LIMIT = 100;

export const DETECTIONS = ["type_I_rhodopsin", "heliorhodopsin", "rhodopsin_like_not_type_I", "not_a_rhodopsin"] as const;
export type JobSummary = Record<Detection, number>;

export function summarizeVerdicts(verdicts: readonly Verdict[]): JobSummary {
  const counts: JobSummary = { type_I_rhodopsin: 0, heliorhodopsin: 0, rhodopsin_like_not_type_I: 0, not_a_rhodopsin: 0 };
  for (const { detection } of verdicts) counts[detection]++;
  return counts;
}

export interface IdentifyJob {
  id: string;
  name: string;
  created: string;
  expires: string;
  queries: number | null;
  options: JobOptions;
  search: SearchParameters | null;
  status: JobStatus["status"] | "expired";
  error?: string;
  summary?: JobSummary;
  nameFromLink?: true;
  kind?: "proteome";
  fileOnly?: boolean;
}

export function defaultJobName(firstId: string, queries: number): string {
  return queries > 1 ? `${firstId} +${queries - 1} more` : firstId;
}

export function isExpired(job: IdentifyJob, now = Date.now()): boolean {
  return job.status === "expired" || Date.parse(job.expires) <= now;
}

function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function date(value: unknown): value is string {
  return typeof value === "string" && Number.isFinite(Date.parse(value));
}

function inRange(value: unknown, min: number, max: number): value is number {
  return typeof value === "number" && value >= min && value <= max;
}

function readSearch(value: unknown): SearchParameters | null {
  const { reference_set, max_nearest, evalue, min_identity } = record(value);
  if (typeof reference_set !== "string" || !/^E[1-5]$/.test(reference_set)
    || !inRange(max_nearest, 1, 50) || !Number.isInteger(max_nearest)
    || !inRange(evalue, 0, 10) || evalue === 0
    || (min_identity !== null && !inRange(min_identity, 0, 100))) return null;
  return { reference_set, max_nearest, evalue, min_identity };
}

function readJob(value: unknown): IdentifyJob | null {
  const { id, name, created, expires, queries, options, search, status, error, summary, nameFromLink,
    kind, fileOnly } = record(value);
  const { tm, nearest } = record(options);
  const settings = readSearch(search);
  if (typeof id !== "string" || !isIdentifyJobId(id) || typeof name !== "string" || !name.trim()
    || !date(created) || !date(expires) || Date.parse(expires) < Date.parse(created)
    || (queries !== null && (typeof queries !== "number" || !Number.isSafeInteger(queries) || queries < 1))
    || typeof tm !== "boolean" || typeof nearest !== "boolean" || (search !== null && !settings)
    || (status !== "queued" && status !== "running" && status !== "done" && status !== "failed" && status !== "expired")
    || (error !== undefined && typeof error !== "string")) return null;
  const counts = record(summary);
  if (summary !== undefined && !DETECTIONS.every((key) => inRange(counts[key], 0, Number.MAX_SAFE_INTEGER) && Number.isInteger(counts[key]))) {
    return null;
  }
  return {
    id, name, created, expires, queries, options: { tm, nearest }, search: settings, status,
    ...(error === undefined ? {} : { error }),
    ...(nameFromLink === true ? { nameFromLink } : {}),
    ...(kind === "proteome" ? { kind, fileOnly: fileOnly === true } : {}),
    ...(summary === undefined ? {} : { summary: Object.fromEntries(DETECTIONS.map((key) => [key, counts[key]])) as JobSummary }),
  };
}

function recentJobs(jobs: IdentifyJob[], now = Date.now()): IdentifyJob[] {
  const seen = new Set<string>();
  return jobs.sort((a, b) => Date.parse(b.created) - Date.parse(a.created)).filter((job) => {
    if (Date.parse(job.expires) + JOB_HISTORY_MS <= now || seen.has(job.id)) return false;
    seen.add(job.id);
    return true;
  }).slice(0, JOB_LIMIT);
}

function parseJobs(raw: string | null): IdentifyJob[] {
  try {
    const data: unknown = JSON.parse(raw ?? "[]");
    return Array.isArray(data) ? recentJobs(data.map(readJob).filter((job) => job !== null)) : [];
  } catch {
    return [];
  }
}

type Snapshot = { jobs: IdentifyJob[]; storageAvailable: boolean };
type JobStorage = Pick<Storage, "getItem" | "setItem">;

/** Keep a page-session copy if the browser blocks reads or writes. */
export function createIdentifyJobs(getStorage: () => JobStorage) {
  let snapshot: Snapshot | undefined;
  let raw: string | null = null;
  const listeners = new Set<() => void>();

  function read(): Snapshot {
    if (snapshot?.storageAvailable === false) return snapshot;
    try {
      const current = getStorage().getItem(IDENTIFY_JOBS_KEY);
      if (snapshot && current === raw) return snapshot;
      raw = current;
      return { jobs: parseJobs(current), storageAvailable: true };
    } catch {
      return { jobs: snapshot?.jobs ?? [], storageAvailable: false };
    }
  }

  function publish(next: Snapshot) {
    if (next === snapshot) return;
    snapshot = next;
    listeners.forEach((listener) => listener());
  }

  function mutate(update: (jobs: IdentifyJob[]) => IdentifyJob[]) {
    // Pull in writes from other tabs before updating this one.
    const current = read();
    const jobs = recentJobs(update(current.jobs).slice());
    let storageAvailable = current.storageAvailable;
    if (storageAvailable) {
      try {
        const next = JSON.stringify(jobs);
        if (next !== raw) getStorage().setItem(IDENTIFY_JOBS_KEY, next);
        raw = next;
      } catch {
        storageAvailable = false;
      }
    }
    publish({ jobs, storageAvailable });
  }

  return {
    getSnapshot: () => snapshot ??= read(),
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    refresh: () => publish(read()),
    prune: () => mutate((jobs) => jobs),
    add(job: IdentifyJob) {
      mutate((jobs) => jobs.some(({ id }) => id === job.id) ? jobs : [job, ...jobs]);
    },
    update(id: string, change: (job: IdentifyJob) => IdentifyJob) {
      mutate((jobs) => jobs.map((job) => job.id === id ? change(job) : job));
    },
    remove(id: string) {
      mutate((jobs) => jobs.filter((job) => job.id !== id));
    },
  };
}

export const identifyJobs = createIdentifyJobs(() => window.localStorage);

export function expireIdentifyJob(id: string) {
  identifyJobs.update(id, (job) => ({
    ...job,
    status: "expired",
    expires: new Date(Math.max(Date.parse(job.created), Math.min(Date.now(), Date.parse(job.expires)))).toISOString(),
  }));
}

if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if (event.key === IDENTIFY_JOBS_KEY || event.key === null) identifyJobs.refresh();
  });
}

/** Imported jobs acquire a name when their verdict file becomes available. */
export function rememberIdentifyResult(id: string, job: JobStatus, details: {
  firstQueryId?: string; queries?: number; search?: SearchParameters; summary?: JobSummary;
  options?: Partial<JobOptions>;
} = {}): void {
  if (!isIdentifyJobId(id)) return;
  const queries = details.queries || job.queries;
  identifyJobs.add({
    id,
    name: job.kind === "proteome" ? "Proteome scan" : "Identification job", nameFromLink: true,
    created: job.submitted, expires: job.expires, queries: queries ?? null,
    options: job.options ?? DEFAULT_JOB_OPTIONS, search: null, status: job.status,
    ...(job.kind ? { kind: job.kind, fileOnly: job.fileOnly } : {}),
  });
  identifyJobs.update(id, (saved) => ({
    ...saved,
    name: saved.nameFromLink && details.firstQueryId && !job.kind ? defaultJobName(details.firstQueryId, queries ?? 1) : saved.name,
    nameFromLink: saved.nameFromLink && !details.firstQueryId && !job.kind ? true : undefined,
    created: job.submitted, expires: job.expires, queries: queries ?? saved.queries,
    status: job.status, error: job.error ?? undefined, options: job.options ?? { ...saved.options, ...details.options },
    search: details.search ?? saved.search, summary: details.summary ?? saved.summary,
    ...(job.kind ? { kind: job.kind, fileOnly: job.fileOnly } : {}),
  }));
}
