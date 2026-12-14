import { isIdentifyJobId } from "./identifyConfig";
import type { FastaLimits } from "./identifyFasta";

declare const __IDENTIFY_API_ORIGIN__: string | null;

const READ_TIMEOUT_MS = 8_000;
const PROTEOME_VERDICTS_TIMEOUT_MS = 120_000;
const SUBMIT_TIMEOUT_MS = 120_000;
const PROTEOME_RESPONSE_TIMEOUT_MS = 180_000;

export interface SearchParameters {
  reference_set: string;
  max_nearest: number;
  evalue: number;
  min_identity: number | null;
}

export interface JobOptions {
  tm: boolean;
  nearest: boolean;
}

export interface ProteomeLimits {
  accepting_jobs: boolean;
  max_proteins: number;
  max_bytes: number;
  max_upload_bytes: number;
  min_length: number;
  max_length: number;
  rate_limit: number;
  max_domain?: number;
}

export interface ProteomeSummary {
  total_proteins: number;
  with_domain: number;
  without_domain: number;
  too_short: number;
  too_long: number;
  nucleotide_like?: number;
  novel_family_hits: { query: string; novel_family_hit: string }[];
}

export interface IdentifyHealth {
  reference_sets?: Record<string, number>;
  accepting_jobs: boolean;
  dataset_release: string;
  release_tag: string;
  fasta_limits: FastaLimits | null;
  proteome_limits?: ProteomeLimits;
  tools?: Partial<Record<"hmmer" | "mafft" | "epa_ng" | "diamond" | "tm_predictor", string>>;
  thresholds?: { detection: number; member: number };
  models?: string[];
  tm_max_queries?: number;
  tm_max_length?: number;
}

export interface JobStage {
  stage: string;
  label: string;
  step: number;
  of: number;
  proteinsScanned?: number;
  proteinsTotal?: number;
}

export interface JobStatus {
  status: "queued" | "running" | "done" | "failed";
  submitted: string;
  expires: string;
  position: number | null;
  error: string | null;
  stage?: JobStage;
  options?: JobOptions;
  queries?: number;
  release?: string;
  hasNearestTsv?: boolean;
  hasAlignmentFaa?: boolean;
  kind?: "proteome";
  fileOnly?: boolean;
  waitingForProteome?: boolean;
}

interface SubmittedJob {
  id: string;
  submitted?: string;
  expires?: string;
  queries?: number;
}

export class IdentifyApiError extends Error {
  constructor(message: string, readonly status: number | null = null, readonly retryAfter: number | null = null) {
    super(message);
  }
}

function object(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function date(value: unknown): value is string {
  return typeof value === "string" && Number.isFinite(Date.parse(value));
}

function positiveInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
}

function count(value: unknown): value is number {
  return value === 0 || positiveInteger(value);
}

function submittedJob({ id, submitted, expires, queries }: Record<string, unknown>): SubmittedJob {
  if (typeof id !== "string" || !isIdentifyJobId(id)) throw invalidIdentifyResponse();
  return {
    id, ...(date(submitted) ? { submitted } : {}), ...(date(expires) ? { expires } : {}),
    ...(positiveInteger(queries) ? { queries } : {}),
  };
}

function score(value: unknown): value is number {
  return typeof value === "number" && value >= 0 && value <= 1;
}

function retryAfterSeconds(header: string | null): number | null {
  if (!header) return null;
  const seconds = /^\d+$/.test(header) ? Number(header) : Math.max(0, Math.ceil((Date.parse(header) - Date.now()) / 1000));
  return Number.isFinite(seconds) ? seconds : null;
}

async function responseError(response: Response): Promise<IdentifyApiError> {
  const { status } = response;
  let error: Record<string, unknown>;
  try {
    error = object(await response.json());
  } catch {
    error = {};
  }
  const detail = typeof error.detail === "string" ? error.detail : undefined;
  const retryAfter = retryAfterSeconds(response.headers.get("Retry-After"));
  const retry = retryAfter === null ? " Try again later." : retryAfter === 0 ? " You can try again now."
    : ` Try again in ${retryAfter.toLocaleString("en-US")} ${retryAfter === 1 ? "second" : "seconds"}.`;
  let message: string;
  switch (status) {
    case 400: message = detail ?? "The server could not accept this submission."; break;
    case 408: message = detail ?? "The proteome upload took too long."; break;
    case 404: message = "This identification job has expired or its link is unknown."; break;
    case 405: message = "The identification server does not support this request."; break;
    case 409: message = "Verdicts are available after the job finishes successfully."; break;
    case 413: message = detail ?? "The FASTA is too large. Use the local option for larger batches."; break;
    case 415: message = detail ?? "The identification server could not read the submission format."; break;
    case 429: message = "The submission rate limit was reached." + retry; break;
    case 500: message = detail ?? "The identification server encountered an error. Try again later."; break;
    case 503:
      message = (error.error === "busy" ? "The identification server is busy." : "The identification server is unavailable.") + retry;
      break;
    default: message = "The identification server returned an unexpected response. Try again later.";
  }
  return new IdentifyApiError(message, status, retryAfter);
}

export function invalidIdentifyResponse(): IdentifyApiError {
  return new IdentifyApiError("The identification server returned an unexpected response. Try again later.");
}

function uploadProteome(url: string, file: File, signal?: AbortSignal, onProgress?: (bytes: number) => void) {
  return new Promise<Response>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const abort = () => xhr.abort();
    const aborted = () => reject(new IdentifyApiError("The upload was cancelled."));
    const networkError = () => reject(new IdentifyApiError("Could not reach the identification server. Check your connection and try again."));
    if (signal?.aborted) {
      aborted();
      return;
    }
    xhr.open("POST", url);
    xhr.timeout = PROTEOME_RESPONSE_TIMEOUT_MS;
    xhr.setRequestHeader("Content-Type", /\.gz$/i.test(file.name) ? "application/gzip" : "application/octet-stream");
    xhr.upload.addEventListener("progress", (event) => onProgress?.(event.loaded));
    xhr.onload = () => {
      if (!xhr.status) {
        networkError();
        return;
      }
      const headers = new Headers();
      const retryAfter = xhr.getResponseHeader("Retry-After");
      if (retryAfter !== null) headers.set("Retry-After", retryAfter);
      resolve(new Response(xhr.responseText || null, { status: xhr.status, headers }));
    };
    xhr.onerror = networkError;
    xhr.ontimeout = () => reject(new IdentifyApiError(
      "The submission timed out. The server may have queued your job. The result link is unknown."));
    xhr.onabort = aborted;
    xhr.onloadend = () => signal?.removeEventListener("abort", abort);
    signal?.addEventListener("abort", abort, { once: true });
    xhr.send(file);
  });
}

export function createIdentifyApi(origin: string, fetcher: typeof fetch = fetch) {
  async function request<T>(path: string, read: (response: Response) => Promise<T>, init?: RequestInit, timeoutMs?: number): Promise<T> {
    // A submission can upload a 1 MB FASTA over a slow connection.
    const submitting = init?.method === "POST";
    const controller = new AbortController();
    const abort = () => controller.abort();
    if (init?.signal?.aborted) abort();
    init?.signal?.addEventListener("abort", abort, { once: true });
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      abort();
    }, timeoutMs ?? (submitting ? SUBMIT_TIMEOUT_MS : READ_TIMEOUT_MS));

    try {
      const response = await fetcher(`${origin}/api${path}`, {
        ...init, signal: controller.signal, cache: "no-store", credentials: "omit", redirect: "error", referrerPolicy: "no-referrer",
      });
      if (!response.ok) throw await responseError(response);
      return await read(response);
    } catch (error) {
      if (timedOut) {
        throw new IdentifyApiError(submitting
          ? "The submission timed out. The server may have queued your job. The result link is unknown."
          : "The identification server took too long to respond. Try again later.");
      }
      if (error instanceof IdentifyApiError) throw error;
      throw new IdentifyApiError("Could not reach the identification server. Check your connection and try again.");
    } finally {
      clearTimeout(timer);
      init?.signal?.removeEventListener("abort", abort);
    }
  }

  async function readJson(response: Response): Promise<Record<string, unknown>> {
    try {
      return object(await response.json());
    } catch {
      throw invalidIdentifyResponse();
    }
  }

  function jobPath(id: string): string {
    if (!isIdentifyJobId(id)) throw new IdentifyApiError("The identification job link is invalid.");
    return `/jobs/${id}`;
  }

  const verdictsPath = (id: string, format: "json" | "tsv") => `${jobPath(id)}/verdicts.${format}`;
  return {
    async health(signal?: AbortSignal): Promise<IdentifyHealth> {
      const { accepting_jobs, dataset_release, release_tag, fasta_limits, proteome_limits, reference_sets, tools,
        thresholds, models, tm_max_queries, tm_max_length } = await request("/health", readJson, { signal });
      if (typeof accepting_jobs !== "boolean"
        || typeof dataset_release !== "string" || !dataset_release.trim()
        || typeof release_tag !== "string" || !release_tag.trim()) throw invalidIdentifyResponse();
      const { max_bytes, max_sequences, min_length, max_length } = object(fasta_limits);
      const limits = typeof max_bytes === "number" && Number.isSafeInteger(max_bytes)
        && typeof max_sequences === "number" && Number.isSafeInteger(max_sequences)
        && typeof min_length === "number" && Number.isSafeInteger(min_length)
        && typeof max_length === "number" && Number.isSafeInteger(max_length)
        ? { max_bytes, max_sequences, min_length, max_length } : null;
      const sets = Object.entries(object(reference_sets)).filter(
        (entry): entry is [string, number] => /^E[1-5]$/.test(entry[0]) && Number.isSafeInteger(entry[1]) && Number(entry[1]) >= 0,
      );
      const versions = Object.entries(object(tools)).filter((entry): entry is [string, string] => typeof entry[1] === "string");
      const { detection, member } = object(thresholds);
      const { accepting_jobs: scanReady, max_proteins, max_bytes: scanBytes, max_upload_bytes, min_length: scanMin,
        max_length: scanMax, rate_limit, max_domain } = object(proteome_limits);
      const scan = typeof scanReady === "boolean" && positiveInteger(max_proteins) && positiveInteger(scanBytes)
        && positiveInteger(max_upload_bytes) && positiveInteger(scanMin) && positiveInteger(scanMax) && count(rate_limit)
        ? { accepting_jobs: scanReady, max_proteins, max_bytes: scanBytes, max_upload_bytes,
          min_length: scanMin, max_length: scanMax, rate_limit,
          ...(positiveInteger(max_domain) ? { max_domain } : {}) } : undefined;
      return {
        accepting_jobs, dataset_release, release_tag, fasta_limits: limits,
        ...(sets.length ? { reference_sets: Object.fromEntries(sets) } : {}),
        ...(versions.length ? { tools: Object.fromEntries(versions) } : {}),
        ...(score(detection) && score(member) ? { thresholds: { detection, member } } : {}),
        ...(Array.isArray(models) ? { models: models.filter((model): model is string => typeof model === "string") } : {}),
        ...(positiveInteger(tm_max_queries) ? { tm_max_queries } : {}),
        ...(positiveInteger(tm_max_length) ? { tm_max_length } : {}),
        ...(scan ? { proteome_limits: scan } : {}),
      };
    },
    async submit(fasta: string, signal?: AbortSignal, settings?: Partial<SearchParameters> & Partial<JobOptions>): Promise<SubmittedJob> {
      return submittedJob(await request("/jobs", readJson, {
        method: "POST", signal, headers: { "Content-Type": settings ? "application/json" : "text/plain" },
        body: settings ? JSON.stringify({ fasta, ...settings }) : fasta,
      }));
    },
    async submitProteome(file: File, fileOnly: boolean, signal?: AbortSignal,
      onProgress?: (bytes: number) => void): Promise<SubmittedJob> {
      const url = `${origin}/api/proteome-jobs${fileOnly ? "?file_only=true" : ""}`;
      const response = await uploadProteome(url, file, signal, onProgress);
      if (!response.ok) throw await responseError(response);
      return submittedJob(await readJson(response));
    },
    async status(id: string, signal?: AbortSignal): Promise<JobStatus> {
      const { status, submitted, expires, position, error, stage, options, queries, release, urls, kind,
        file_only, waiting_for_proteome } = await request(jobPath(id), readJson, { signal });
      if ((status !== "queued" && status !== "running" && status !== "done" && status !== "failed")
        || !date(submitted) || !date(expires)) throw invalidIdentifyResponse();
      const { step, of, stage: key, label, proteins_scanned, proteins_total } = object(stage);
      const { tm, nearest } = object(options);
      return {
        status, submitted, expires, position: positiveInteger(position) ? position : null,
        error: typeof error === "string" ? error : null,
        ...(status === "running" && positiveInteger(step) && positiveInteger(of) && step <= of
          && typeof key === "string" && typeof label === "string" ? { stage: { step, of, stage: key, label,
            ...(count(proteins_scanned) && positiveInteger(proteins_total) && proteins_scanned <= proteins_total
              ? { proteinsScanned: proteins_scanned, proteinsTotal: proteins_total } : {}),
          } } : {}),
        ...(kind === "proteome" ? { kind, fileOnly: file_only === true } : {}),
        ...(status === "queued" && waiting_for_proteome === true ? { waitingForProteome: true } : {}),
        ...(typeof tm === "boolean" && typeof nearest === "boolean" ? { options: { tm, nearest } } : {}),
        ...(positiveInteger(queries) ? { queries } : {}),
        ...(typeof release === "string" && release ? { release } : {}),
        ...(urls && typeof urls === "object" ? {
          hasNearestTsv: object(urls).nearest_tsv === `/api${jobPath(id)}/nearest.tsv`,
          hasAlignmentFaa: object(urls).alignment_faa === `/api${jobPath(id)}/alignment.faa`,
        } : {}),
      };
    },
    statusUrl(id: string): string { return `${origin}/api${jobPath(id)}`; },
    queriesUrl(id: string): string { return `${origin}/api${jobPath(id)}/queries.faa`; },
    queries(id: string, signal?: AbortSignal): Promise<string> {
      return request(`${jobPath(id)}/queries.faa`, (response) => response.text(), { signal });
    },
    delete(id: string, signal?: AbortSignal): Promise<void> {
      return request(jobPath(id), async () => {}, { method: "DELETE", signal });
    },
    nearestUrl(id: string): string { return `${origin}/api${jobPath(id)}/nearest.tsv`; },
    alignmentUrl(id: string): string { return `${origin}/api${jobPath(id)}/alignment.faa`; },
    summaryUrl(id: string): string { return `${origin}/api${jobPath(id)}/summary.json`; },
    async proteomeSummary(id: string, signal?: AbortSignal): Promise<ProteomeSummary> {
      const { total_proteins, with_domain, without_domain, too_short, too_long, nucleotide_like, novel_family_hits } =
        await request(`${jobPath(id)}/summary.json`, readJson, { signal });
      if (!positiveInteger(total_proteins) || !count(with_domain) || !count(without_domain) || !count(too_short)
        || !count(too_long) || total_proteins !== with_domain + without_domain + too_short + too_long
        || (nucleotide_like !== undefined && (!count(nucleotide_like) || nucleotide_like > total_proteins))
        || !Array.isArray(novel_family_hits)) throw invalidIdentifyResponse();
      const hits = novel_family_hits.map((value: unknown) => {
        const { query, novel_family_hit } = object(value);
        if (typeof query !== "string" || typeof novel_family_hit !== "string") throw invalidIdentifyResponse();
        return { query, novel_family_hit };
      });
      return { total_proteins, with_domain, without_domain, too_short, too_long,
        ...(nucleotide_like === undefined ? {} : { nucleotide_like }), novel_family_hits: hits };
    },
    alignment(id: string, signal?: AbortSignal): Promise<string> {
      return request(`${jobPath(id)}/alignment.faa`, (response) => response.text(), { signal });
    },
    verdictsUrl(id: string, format: "json" | "tsv"): string {
      return `${origin}/api${verdictsPath(id, format)}`;
    },
    verdicts(id: string, signal?: AbortSignal, proteome = false): Promise<string> {
      // Preserve the original verdict JSON for validation and download.
      return request(verdictsPath(id, "json"), async (response) => {
        if (!/^application\/json(?:\s*;|$)/i.test(response.headers.get("Content-Type") ?? "")) throw invalidIdentifyResponse();
        return response.text();
      }, { signal }, proteome ? PROTEOME_VERDICTS_TIMEOUT_MS : READ_TIMEOUT_MS);
    },
  };
}

export const identifyApi = __IDENTIFY_API_ORIGIN__ === null ? null : createIdentifyApi(__IDENTIFY_API_ORIGIN__);
