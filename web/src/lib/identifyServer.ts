import { isIdentifyJobId } from "./identifyConfig";
import type { FastaLimits } from "./identifyFasta";

declare const __IDENTIFY_API_ORIGIN__: string | null;

const READ_TIMEOUT_MS = 8_000;
const SUBMIT_TIMEOUT_MS = 120_000;

export interface SearchParameters {
  reference_set: string;
  max_nearest: number;
  evalue: number;
  min_identity: number | null;
}

interface IdentifyHealth {
  reference_sets?: Record<string, number>;
  accepting_jobs: boolean;
  dataset_release: string;
  release_tag: string;
  fasta_limits: FastaLimits | null;
}

export interface JobStatus {
  status: "queued" | "running" | "done" | "failed";
  submitted: string;
  expires: string;
  position: number | null;
  error: string | null;
}

export class IdentifyApiError extends Error {
  constructor(message: string, readonly status: number | null = null, readonly retryAfter: number | null = null) {
    super(message);
  }
}

function object(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value) ? value as Record<string, unknown> : {};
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

export function createIdentifyApi(origin: string, fetcher: typeof fetch = fetch) {
  async function request<T>(path: string, read: (response: Response) => Promise<T>, init?: RequestInit): Promise<T> {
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
    }, submitting ? SUBMIT_TIMEOUT_MS : READ_TIMEOUT_MS);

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
      const { accepting_jobs, dataset_release, release_tag, fasta_limits, reference_sets } = await request("/health", readJson, { signal });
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
      return { ...(sets.length === 5 ? { reference_sets: Object.fromEntries(sets) } : {}), accepting_jobs, dataset_release, release_tag, fasta_limits: limits };
    },
    async submit(fasta: string, signal?: AbortSignal, search?: SearchParameters): Promise<{ id: string }> {
      const { id } = await request("/jobs", readJson, {
        method: "POST", signal, headers: { "Content-Type": search ? "application/json" : "text/plain" },
        body: search ? JSON.stringify({ fasta, ...search }) : fasta,
      });
      if (typeof id !== "string" || !isIdentifyJobId(id)) throw invalidIdentifyResponse();
      return { id };
    },
    async status(id: string, signal?: AbortSignal): Promise<JobStatus> {
      const { status, submitted, expires, position, error } = await request(jobPath(id), readJson, { signal });
      if ((status !== "queued" && status !== "running" && status !== "done" && status !== "failed")
        || typeof submitted !== "string" || !Number.isFinite(Date.parse(submitted))
        || typeof expires !== "string" || !Number.isFinite(Date.parse(expires))) throw invalidIdentifyResponse();
      return { status, submitted, expires, position: typeof position === "number" ? position : null,
        error: typeof error === "string" ? error : null };
    },
    nearestUrl(id: string): string { return `${origin}/api${jobPath(id)}/nearest.tsv`; },
    verdictsUrl(id: string, format: "json" | "tsv"): string {
      return `${origin}/api${verdictsPath(id, format)}`;
    },
    verdicts(id: string, signal?: AbortSignal): Promise<string> {
      // Preserve the original verdict JSON for validation and download.
      return request(verdictsPath(id, "json"), async (response) => {
        if (!/^application\/json(?:\s*;|$)/i.test(response.headers.get("Content-Type") ?? "")) throw invalidIdentifyResponse();
        return response.text();
      }, { signal });
    },
  };
}

export const identifyApi = __IDENTIFY_API_ORIGIN__ === null ? null : createIdentifyApi(__IDENTIFY_API_ORIGIN__);
