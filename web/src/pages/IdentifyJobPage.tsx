import { useEffect, useState } from "react";
import { href } from "../app/routes";
import { Callout, PageTitle } from "../components/common";
import { IdentifyVerdicts } from "../components/IdentifyVerdicts";
import { ErrorState, LoadingSkeleton } from "../components/States";
import { loadManifest, useResource } from "../data/loaders";
import { saveText } from "../lib/exporters";
import { parseVerdictFile } from "../lib/identify";
import { isIdentifyJobId } from "../lib/identifyConfig";
import { recallIdentifyJob, rememberIdentifyJob } from "../lib/identifyHandoff";
import { IdentifyApiError, identifyApi, invalidIdentifyResponse, type JobStatus } from "../lib/identifyServer";

const TITLE = "Identification results";
const POLL_START_MS = 2000;
const POLL_MAX_MS = 10_000;
const MAX_POLL_FAILURES = 4;
const MAX_TIMER_MS = 2_147_483_647;
const DATE_FORMAT = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });
type Api = NonNullable<typeof identifyApi>;

export default function IdentifyJobPage() {
  const [id, setId] = useState(recallIdentifyJob);
  const [input, setInput] = useState("");
  const [invalid, setInvalid] = useState(false);
  return (
    <div className="container-page pt-6">
      <PageTitle docTitle={`${TITLE} - MicroRhodoDB`}>{TITLE}</PageTitle>
      {identifyApi ? (
        <>
          {id && isIdentifyJobId(id) ? <Job key={id} api={identifyApi} id={id} /> : null}
          <form className="mt-6 max-w-lg space-y-2" autoComplete="off" onSubmit={(event) => {
            event.preventDefault();
            const value = input.trim();
            if (!isIdentifyJobId(value)) { setInvalid(true); return; }
            rememberIdentifyJob(value);
            setId(value);
            setInput("");
          }}>
            <label htmlFor="identify-job-id" className="block font-medium">Identification job ID</label>
            <input id="identify-job-id" className="field w-full font-mono" type="text" value={input}
              autoComplete="off" autoCapitalize="off" spellCheck={false} aria-invalid={invalid}
              aria-describedby="identify-job-id-error" onChange={(event) => { setInput(event.target.value); setInvalid(false); }} />
            <p id="identify-job-id-error" aria-live="polite" className="text-sm">{invalid ? "Enter a valid 32-character job ID." : null}</p>
            <button className="btn btn-primary" type="submit">Open job</button>
          </form>
        </>
      ) : (
        <p>Online identification is unavailable on this site. You can <a href={href.section("identify", "tab=local")}>open a local verdict file</a>.</p>
      )}
    </div>
  );
}

function useJobStatus(api: Api, id: string, attempt: number) {
  const [job, setJob] = useState<JobStatus | null>(null);
  const [error, setError] = useState<{ message: string; retrying: boolean; canRetry: boolean } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let inFlight = false;
    let finished = false;
    let failures = 0;
    let delay = POLL_START_MS;
    let nextPoll = Date.now();

    function schedule() {
      clearTimeout(timer);
      if (finished || inFlight || document.hidden || controller.signal.aborted) return;
      timer = setTimeout(poll, Math.max(0, nextPoll - Date.now()));
    }

    async function poll() {
      if (document.hidden) return;
      inFlight = true;
      let wait = delay;
      try {
        const current = await api.status(id, controller.signal);
        if (controller.signal.aborted) return;
        failures = 0;
        setError(null);
        setJob(current);
        finished = current.status === "done" || current.status === "failed";
      } catch (cause) {
        if (controller.signal.aborted) return;
        const failure = cause instanceof IdentifyApiError ? cause : invalidIdentifyResponse();
        const permanent = failure.status !== null && failure.status < 500 && failure.status !== 429;
        wait = Math.max(wait, (failure.retryAfter ?? 0) * 1000);
        finished = permanent || ++failures >= MAX_POLL_FAILURES || wait > MAX_TIMER_MS;
        if (permanent) setJob(null);
        setError({ message: failure.message, retrying: !finished, canRetry: finished && !permanent });
      } finally {
        inFlight = false;
        nextPoll = Date.now() + wait;
        delay = Math.min(delay + POLL_START_MS, POLL_MAX_MS);
        schedule();
      }
    }

    // Wait for each response before scheduling the next poll, including any server retry delay.
    document.addEventListener("visibilitychange", schedule);
    schedule();
    return () => {
      controller.abort();
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", schedule);
    };
  }, [api, id, attempt]);
  return { job, error };
}

function Job({ api, id }: { api: Api; id: string }) {
  const [attempt, setAttempt] = useState(0);
  const { job, error } = useJobStatus(api, id, attempt);
  return (
    <>
      <p className="mb-4 text-sm">Save this job ID to reopen the verdicts. Anyone with the ID can use it until the job expires. <code className="select-all break-all">{id}</code></p>
      {error ? (
        <div className="mb-4">
          <p role="alert">{error.message}{error.retrying ? " This page will check again automatically." : ""}</p>
          {error.canRetry ? <button type="button" className="btn btn-secondary mt-2" onClick={() => setAttempt((n) => n + 1)}>Check status again</button> : null}
        </div>
      ) : null}
      {job ? (
        <>
          <p role="status" className="mb-3 font-medium">
            {job.status === "queued" ? `Queued${job.position === null ? "" : ` · Position ${job.position}`}`
              : job.status === "running" ? "Running"
              : job.status === "failed" ? "Identification failed" : "Identification complete"}
          </p>
          {job.status === "failed" ? <p role="alert" className="mb-3">{job.error ?? "The server could not complete identification."}</p> : null}
          <dl className="mb-3 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
            <dt>Submitted</dt><dd><JobTime value={job.submitted} /></dd>
            <dt>Expires</dt><dd><JobTime value={job.expires} /></dd>
          </dl>
          {job.status === "done" ? <JobVerdictFile api={api} id={id} /> : null}
        </>
      ) : error ? null : <p role="status">Checking identification status…</p>}
    </>
  );
}

function JobTime({ value }: { value: string }) {
  return <time dateTime={value}>{DATE_FORMAT.format(new Date(value))} UTC</time>;
}

function JobVerdictFile({ api, id }: { api: Api; id: string }) {
  const manifest = useResource(loadManifest);
  const response = useResource(() => api.verdicts(id), [api, id]);
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState("");
  async function downloadTsv() {
    setDownloading(true);
    setDownloadError("");
    try {
      saveText(await api.verdicts(id, "tsv"), "verdicts.tsv", "text/tab-separated-values");
    } catch (cause) {
      setDownloadError(cause instanceof IdentifyApiError ? cause.message : invalidIdentifyResponse().message);
    } finally {
      setDownloading(false);
    }
  }
  if (response.state === "error") {
    return <ErrorState error={response.error} retry={response.error instanceof IdentifyApiError && response.error.status === 404 ? undefined : response.retry} what="the verdict file" />;
  }
  if (manifest.state === "error") return <ErrorState error={manifest.error} retry={manifest.retry} what="the release manifest" />;
  if (response.state === "loading" || manifest.state === "loading") return <LoadingSkeleton label="Loading verdicts" />;
  const result = parseVerdictFile(response.data, {
    dataset_release: manifest.data.dataset_release, sha256: manifest.data.source_db.sha256,
  });
  if (!result.ok && result.kind === "not_json") return <ErrorState error={invalidIdentifyResponse()} what="the verdict file" />;

  return (
    <>
      <div className="mb-4 flex flex-wrap gap-2">
        <button type="button" className="btn btn-secondary" onClick={() => saveText(response.data, "verdicts.json", "application/json")}>
          Download verdicts.json
        </button>
        <button type="button" className="btn btn-secondary" disabled={downloading} onClick={() => void downloadTsv()}>
          {downloading ? "Downloading verdicts.tsv…" : "Download verdicts.tsv"}
        </button>
      </div>
      {downloadError ? <p role="alert" className="mb-4">{downloadError}</p> : null}
      {result.ok ? <IdentifyVerdicts file={result.file} />
        : <Callout tone="warn" title="Cannot show the verdict file" testId="identify-refusal">{result.reason}</Callout>}
    </>
  );
}
