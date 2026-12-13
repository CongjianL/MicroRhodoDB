import { useEffect, useRef, useState } from "react";
import { pushHash } from "../app/navigation";
import { href } from "../app/routes";
import { IdentifyLayout, IDENTIFY_JOBS_TITLE, useIdentifyJobs } from "../components/IdentifyLayout";
import { loadManifest } from "../data/loaders";
import { copyText } from "../features/entry/ui";
import { parseVerdictFile } from "../lib/identify";
import { storeIdentifyDraft } from "../lib/identifyDraft";
import {
  DETECTIONS, identifyJobs, isExpired, JOB_HISTORY_MS, summarizeVerdicts, type IdentifyJob, type JobSummary,
} from "../lib/identifyJobs";
import { IdentifyApiError, identifyApi } from "../lib/identifyServer";
import { useJobStatus } from "../lib/useJobStatus";

const JOB_COLUMNS = "grid min-w-0 gap-x-4 gap-y-3 min-[760px]:grid-cols-[minmax(3.6rem,0.7fr)_minmax(0,1.4fr)_minmax(5.5rem,0.9fr)_minmax(0,2.2fr)_minmax(8.5rem,1.75fr)]";
const SECONDARY = "btn btn-secondary btn-sm";
const TIME = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
const NEW_JOB = href.section("identify");
const detectionLabel: Record<keyof JobSummary, [string, string]> = {
  type_I_rhodopsin: ["Type-I rhodopsin", "Type-I rhodopsins"],
  heliorhodopsin: ["heliorhodopsin", "heliorhodopsins"],
  rhodopsin_like_not_type_I: ["rhodopsin-like, not Type-I", "rhodopsin-like, not Type-I"],
  not_a_rhodopsin: ["not a rhodopsin", "not a rhodopsin"],
};

function pending(job: IdentifyJob) {
  return job.status === "queued" || job.status === "running";
}

function resultUrl(id: string) {
  return new URL(href.identifyJob(id), window.location.href).href;
}

function dateLabel(value: string) {
  return new Date(value).toISOString().slice(0, 10);
}

function expireJob(id: string) {
  identifyJobs.update(id, (job) => ({
    ...job,
    status: "expired",
    expires: new Date(Math.max(Date.parse(job.created), Math.min(Date.now(), Date.parse(job.expires)))).toISOString(),
  }));
}

export default function IdentifyJobsPage() {
  const { jobs, storageAvailable } = useIdentifyJobs();
  const [, setClock] = useState(0);
  const [finished, setFinished] = useState<IdentifyJob[]>([]);
  const [unseen, setUnseen] = useState(0);
  const [permission, setPermission] = useState(() => typeof Notification === "function" ? Notification.permission : "denied");
  const previous = useRef(jobs);

  useEffect(() => {
    const now = Date.now();
    const next = Math.min(...jobs.flatMap(({ expires }) => {
      const end = Date.parse(expires);
      return [end, end + JOB_HISTORY_MS].filter((time) => time > now);
    }));
    if (!Number.isFinite(next)) return;
    const timer = setTimeout(() => {
      setClock((value) => value + 1);
      identifyJobs.prune();
    }, Math.min(next - now, 2_147_483_647));
    return () => clearTimeout(timer);
  }, [jobs]);

  useEffect(() => {
    const unfinished = new Set(previous.current.filter(pending).map(({ id }) => id));
    previous.current = jobs;
    const completed = jobs.filter((job) => job.status === "done" && unfinished.has(job.id) && !isExpired(job));
    if (!completed.length) return;
    setFinished((messages) => [...completed, ...messages]);
    if (document.hidden || !document.hasFocus()) setUnseen((count) => count + completed.length);
    for (const job of completed) {
      if (permission !== "granted") break;
      try {
        const notification = new Notification(`${job.name} has finished`, { body: "View results", tag: job.id });
        notification.onclick = () => {
          window.focus();
          pushHash(href.identifyJob(job.id));
          notification.close();
        };
      } catch {
        // Some mobile browsers expose Notification but only support delivery through a service worker.
      }
    }
  }, [jobs, permission]);

  useEffect(() => {
    const onFocus = () => {
      setUnseen(0);
      if (typeof Notification === "function") setPermission(Notification.permission);
    };
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, []);

  useEffect(() => {
    if (!unseen) return;
    const title = `(${unseen}) ${IDENTIFY_JOBS_TITLE}`;
    document.title = title;
    return () => {
      if (document.title === title) document.title = IDENTIFY_JOBS_TITLE;
    };
  }, [unseen]);

  async function requestNotifications() {
    try {
      setPermission(await Notification.requestPermission());
    } catch {
      setPermission("denied");
    }
  }

  const finishedIds = new Set(jobs.filter((job) => job.status === "done" && !isExpired(job)).map(({ id }) => id));
  const messages = finished.filter(({ id }) => finishedIds.has(id));
  return (
    <IdentifyLayout active="jobs">
      <div role="status" aria-live="polite" aria-relevant="additions text">
        {messages.map(({ id, name }) => (
          <p key={id} className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-teal bg-teal-soft px-4 py-3 text-sm">
            <span className="wrap-anywhere"><strong>{name}</strong> has finished.</span>
            <a href={href.identifyJob(id)} className="font-semibold">View results</a>
          </p>
        ))}
      </div>
      {jobs.length ? <>
        <div className="mb-4 flex flex-wrap items-center gap-3 text-sm text-ink-2">
          <p className="mr-auto">
            {storageAvailable ? "Jobs saved in this browser. " : ""}
            The server deletes queries and verdicts 7 days after submission.
          </p>
          {permission === "default" && typeof Notification.requestPermission === "function" ?
            <button type="button" className={SECONDARY} onClick={() => void requestNotifications()}>Notify me when jobs finish</button> : null}
          {permission === "granted" ? <span>Browser notifications on</span> : null}
          <a className="btn btn-primary btn-sm" href={NEW_JOB}>New job</a>
        </div>
        <div className="space-y-3">
          <div className={`card ${JOB_COLUMNS} hidden px-4 py-3 text-xs font-semibold tracking-wide text-ink-2 uppercase min-[760px]:grid`} aria-hidden="true">
            <span>Job type</span><span>Name</span><span>Created</span><span>Status</span><span>Actions</span>
          </div>
          {jobs.map((job) => <JobCard key={job.id} job={job} highlighted={messages.some(({ id }) => id === job.id)} />)}
        </div>
      </> : <div className="card space-y-3 p-5">
        <h2 className="text-lg">No jobs from this browser yet</h2>
        <a className="btn btn-primary btn-sm" href={NEW_JOB}>New job</a>
      </div>}
    </IdentifyLayout>
  );
}

function JobCard({ job, highlighted }: { job: IdentifyJob; highlighted: boolean }) {
  const expired = isExpired(job);
  const canPoll = !expired && pending(job);
  const [attempt, setAttempt] = useState(0);
  const [summaryAttempt, setSummaryAttempt] = useState(0);
  const [summaryError, setSummaryError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [copyLink, setCopyLink] = useState("");
  const resubmission = useRef<AbortController | null>(null);
  const { job: current, error: pollError } = useJobStatus(canPoll ? identifyApi : null, job.id, attempt, job.expires);
  const needsSummary = !expired && job.status === "done" && !job.summary;

  useEffect(() => () => resubmission.current?.abort(), []);

  useEffect(() => {
    if (pollError?.status === 404) expireJob(job.id);
  }, [job.id, pollError]);

  useEffect(() => {
    if (!current) return;
    identifyJobs.update(job.id, (saved) => {
      if (!pending(saved) || isExpired(saved)) return saved;
      return {
        ...saved,
        created: current.submitted, expires: current.expires,
        queries: current.queries ?? saved.queries, options: current.options ?? saved.options,
        status: current.status, error: current.error ?? undefined,
      };
    });
  }, [job.id, current]);

  useEffect(() => {
    if (!identifyApi || !needsSummary) return;
    const api = identifyApi;
    const controller = new AbortController();
    // Defer the request so a mount immediately torn down by StrictMode does not fetch it twice.
    const timer = setTimeout(async () => {
      if (Date.parse(job.expires) <= Date.now()) return;
      try {
        const [text, manifest] = await Promise.all([api.verdicts(job.id, controller.signal), loadManifest()]);
        if (controller.signal.aborted) return;
        const result = parseVerdictFile(text, { dataset_release: manifest.dataset_release, sha256: manifest.source_db.sha256 });
        if (result.ok) {
          const summary = summarizeVerdicts(result.file.verdicts);
          identifyJobs.update(job.id, (saved) => ({ ...saved, summary }));
        } else setSummaryError(true);
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof IdentifyApiError && error.status === 404) expireJob(job.id);
        else setSummaryError(true);
      }
    }, 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [job.id, job.expires, needsSummary, summaryAttempt]);

  async function copyResultLink() {
    const link = resultUrl(job.id);
    if (await copyText(link)) {
      setCopyLink("");
      setMessage("Result link copied.");
    } else {
      setCopyLink(link);
      setMessage("Select and copy the result link.");
    }
  }

  async function resubmit() {
    if (busy || resubmission.current) return;
    const controller = new AbortController();
    resubmission.current = controller;
    setBusy(true);
    setMessage("");
    let sequencesGone = isExpired(job);
    try {
      let fasta = "";
      if (!sequencesGone) {
        if (!identifyApi) throw new IdentifyApiError("Online identification is unavailable on this site.");
        try {
          fasta = await identifyApi.queries(job.id, controller.signal);
        } catch (error) {
          if (controller.signal.aborted) return;
          if (!(error instanceof IdentifyApiError) || error.status !== 404) throw error;
          expireJob(job.id);
          sequencesGone = true;
        }
      }
      if (controller.signal.aborted) return;
      storeIdentifyDraft({ fasta, name: job.name, options: job.options, search: job.search, sequencesGone });
      pushHash(NEW_JOB);
    } catch (error) {
      if (!controller.signal.aborted) setMessage(error instanceof Error ? error.message : "Could not retrieve the sequences.");
    } finally {
      resubmission.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  async function deleteJob() {
    if (busy) return;
    if (isExpired(job)) {
      identifyJobs.remove(job.id);
      return;
    }
    if (!identifyApi || !window.confirm(`Delete “${job.name}” and its sequences and verdicts from the server?`)) return;
    setBusy(true);
    setMessage("");
    try {
      await identifyApi.delete(job.id);
      identifyJobs.remove(job.id);
    } catch (error) {
      if (error instanceof IdentifyApiError && error.status === 404) identifyJobs.remove(job.id);
      else setMessage(error instanceof Error ? error.message : "Could not delete this job.");
    } finally {
      setBusy(false);
    }
  }

  const finished = !expired && job.status === "done";
  const stage = current?.status === "running" ? current.stage : undefined;
  const status = expired ? "Expired" : job.status === "queued" ? "Queued" : job.status === "running" ? "Running" : finished ? "Finished" : "Failed";
  const position = job.status === "queued" && current?.status === "queued" ? current.position : null;
  const summary = job.summary;
  const summaries = summary ? DETECTIONS.filter((key) => summary[key] > 0)
    .map((key) => `${summary[key].toLocaleString("en-US")} ${detectionLabel[key][summary[key] === 1 ? 0 : 1]}`) : [];
  const settings = [
    job.options.nearest ? (job.search ? `Reference set ${job.search.reference_set}` : null) : "Nearest records off",
    `TMbed ${job.options.tm ? "on" : "off"}`,
    job.queries === null ? null : `${job.queries.toLocaleString("en-US")} ${job.queries === 1 ? "sequence" : "sequences"}`,
    finished ? `expires ${dateLabel(job.expires)}` : null,
  ].filter(Boolean).join(" · ");

  return (
    <article aria-label={`Job ${job.name}`} className={`card ${JOB_COLUMNS} px-4 py-4 text-sm ${expired
      ? "bg-subtle text-ink-2" : highlighted ? "border-teal ring-1 ring-teal" : ""}`}>
      <strong>Identify</strong>
      <div className="min-w-0 space-y-1 wrap-anywhere">
        <p className="text-base font-medium">{finished ? <a href={href.identifyJob(job.id)} className="underline">{job.name}</a> : job.name}</p>
        <code className="block text-xs text-ink-2">{job.id}</code>
      </div>
      <time dateTime={job.created} className="block text-sm">
        {dateLabel(job.created)} <span className="block text-xs text-ink-2">{TIME.format(new Date(job.created))} UTC</span>
      </time>
      <div className="min-w-0 space-y-1 wrap-anywhere">
        <p className={`flex items-center gap-2 text-base font-semibold ${finished ? "text-teal" : status === "Running"
          ? "text-accent" : status === "Failed" ? "text-danger" : "text-ink-2"}`}>
          {status === "Running" ? <span aria-hidden="true" className="size-4 shrink-0 animate-spin rounded-full border-2 border-current border-r-transparent" /> : null}
          {status}{!expired && position !== null ? ` · position ${position}` : ""}
        </p>
        {status === "Running" ? <>
          {stage ? <>
            <p>Step {stage.step} of {stage.of} · {stage.label}</p>
            <progress max={stage.of} value={stage.step} aria-label="Identification progress" className="identify-progress block h-1.5 w-full" />
          </> : null}
          <p className="text-xs text-ink-2">We will notify you here when your results are ready.</p>
        </> : null}
        {status === "Failed" ? <p>{job.error ?? "The server could not complete identification."}</p> : null}
        {finished && summaries.length ? <p>{summaries.join(" · ")}</p> : null}
        {expired ? <p>Queries and verdicts are gone. Resubmit to run the identification again.</p> : <p className="text-xs text-ink-2">{settings}</p>}
        {finished && summaryError && !summary ? <div className="text-xs text-ink-2">
          <p>Could not load verdict counts.</p>
          <button type="button" className={SECONDARY} onClick={() => {
            setSummaryError(false);
            setSummaryAttempt((value) => value + 1);
          }}>Retry verdict counts</button>
        </div> : null}
        {canPoll && pollError ? <div className="text-xs text-ink-2">
          <p>{pollError.message}{pollError.retrying ? " This page will check again automatically." : ""}</p>
          {pollError.canRetry ? <button type="button" className={SECONDARY} onClick={() => setAttempt((value) => value + 1)}>Check status again</button> : null}
        </div> : null}
      </div>
      <div className="min-w-0 space-y-2">
        <div className="flex flex-wrap gap-1.5">
          {finished ? <a className="btn btn-primary btn-sm" href={href.identifyJob(job.id)}>View results</a> : null}
          {expired ? null : <button type="button" className={SECONDARY} onClick={() => void copyResultLink()}>Copy link</button>}
          <button type="button" className={SECONDARY} disabled={busy} onClick={() => void resubmit()}>Resubmit</button>
          <button type="button" className={SECONDARY} disabled={busy} onClick={() => void deleteJob()}
            aria-label={`${expired ? "Remove" : "Delete"} job ${job.name}`}>{expired ? "Remove" : "Delete"}</button>
        </div>
        {copyLink && !expired ? <input aria-label="Result link" className="field" readOnly value={copyLink} onFocus={(event) => event.currentTarget.select()} /> : null}
        {message ? <p aria-live="polite" className="wrap-anywhere text-xs text-ink-2">{message}</p> : null}
      </div>
    </article>
  );
}
