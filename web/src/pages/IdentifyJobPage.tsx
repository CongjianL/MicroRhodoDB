import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { fmtInt } from "../lib/format";
import { href, routeTitle, type IdentifyJobRoute } from "../app/routes";
import { Breadcrumbs, Callout, PageTitle } from "../components/common";
import { IdentifyJobStatus, JOB_STATUS_LABELS } from "../components/IdentifyJobStatus";
import { useIdentifyJobs } from "../components/IdentifyLayout";
import { LocalIdentification } from "../components/LocalIdentification";
import { ErrorState, LoadingSkeleton } from "../components/States";
import { Nearest } from "../components/identify/Nearest";
import { Overview } from "../components/identify/Overview";
import { Parameters } from "../components/identify/Parameters";
import { QueryDetail } from "../components/identify/QueryDetail";
import { createQueryAlignmentResource } from "../lib/queryAlignment";
import { BUTTON, CopyAction, UNAVAILABLE } from "../components/identify/ResultUi";
import type { VerdictFile } from "../data/identifyTypes";
import { loadManifest, useResource } from "../data/loaders";
import { saveText } from "../lib/exporters";
import { parseVerdictFile } from "../lib/identify";
import { defaultJobName, expireIdentifyJob, rememberIdentifyResult, summarizeVerdicts, type IdentifyJob } from "../lib/identifyJobs";
import { nearestWasSearched } from "../lib/identifyResults";
import { IdentifyApiError, identifyApi, invalidIdentifyResponse, type JobStatus } from "../lib/identifyServer";
import { useIdentifyResubmit } from "../lib/useIdentifyResubmit";
import { useJobStatus } from "../lib/useJobStatus";

const TIME = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });
type Api = NonNullable<typeof identifyApi>;

export default function IdentifyJobPage({ route }: { route: IdentifyJobRoute }) {
  return <div className="container-page space-y-4 pt-6">
    {identifyApi ? <Job api={identifyApi} route={route} /> : <>
      <PageTitle docTitle={routeTitle(route)}>Identification results</PageTitle>
      <p>Online identification is unavailable on this site. <LocalIdentification /></p>
    </>}
  </div>;
}

function Job({ api, route }: { api: Api; route: IdentifyJobRoute }) {
  const { id } = route;
  const { jobs } = useIdentifyJobs();
  const saved = jobs.find((job) => job.id === id);
  const [attempt, setAttempt] = useState(0);
  const { job, error } = useJobStatus(api, id, attempt);
  const completed = job?.status === "done";

  useEffect(() => {
    if (job && (job.status !== "done" || job.fileOnly)) rememberIdentifyResult(id, job);
    if (error?.status === 404) expireIdentifyJob(id);
  }, [id, job, error?.status]);

  if (completed && !job.fileOnly) return <CompletedJob api={api} route={route} job={job} saved={saved} />;
  if (completed && job.fileOnly) return <>
    <JobHeader api={api} route={route} job={job} saved={saved} nearestTsv={job.hasNearestTsv} />
    <ProteomeCounts api={api} id={id} />
  </>;

  return <>
    <JobHeader api={api} route={route} job={job} saved={saved} nearestTsv={job?.hasNearestTsv} />
    {error ? <div className="card space-y-2 p-4">
      <p role="alert">{error.message}{error.retrying ? " This page will check again automatically." : ""}</p>
      {error.canRetry ? <button type="button" className={BUTTON} onClick={() => setAttempt((n) => n + 1)}>Check status again</button> : null}
    </div> : null}
    {job ? <div className="card p-4 text-sm"><IdentifyJobStatus {...job} live /></div>
      : error ? null : <p role="status">Checking identification status…</p>}
  </>;
}

function CompletedJob({ api, route, job, saved }: { api: Api; route: IdentifyJobRoute; job: JobStatus; saved?: IdentifyJob }) {
  const { id } = route;
  const alignment = useMemo(() => createQueryAlignmentResource(() => api.alignment(id)), [api, id]);
  const manifest = useResource(loadManifest);
  const proteome = job.kind === "proteome";
  const response = useResource(() => api.verdicts(id, undefined, proteome), [api, id, proteome]);
  const release = manifest.state === "ready" ? manifest.data.dataset_release : undefined;
  const db = manifest.state === "ready" ? manifest.data.source_db.sha256 : undefined;
  const raw = response.state === "ready" ? response.data : undefined;
  const result = useMemo(() => raw !== undefined && release && db ? parseVerdictFile(raw, {
    dataset_release: release, sha256: db,
  }) : null, [raw, release, db]);
  const file = result?.ok ? result.file : undefined;
  const firstQuery = file?.verdicts[0]?.query;
  const searched = file && nearestWasSearched(file, job.options);
  const nearestTsv = job.hasNearestTsv ?? Boolean(file?.nearest_search);
  const views = useRef<HTMLDivElement>(null);
  const previousRoute = useRef(route);

  useLayoutEffect(() => {
    const content = views.current;
    if (!content) return;
    const previous = previousRoute.current;
    previousRoute.current = route;
    if (previous.tab !== route.tab || (previous.tab === "query" && route.tab === "query" && previous.index !== route.index)) {
      content.querySelector("nav")?.scrollIntoView();
      content.querySelector("h2")?.focus({ preventScroll: true });
    } else if ("params" in previous && "params" in route && tablePageChanged(previous.params, route.params)) {
      const table = content.querySelector<HTMLElement>('[role="region"]');
      table?.scrollIntoView();
      table?.focus({ preventScroll: true });
    }
  }, [route, file]);

  useEffect(() => {
    rememberIdentifyResult(id, job, file ? {
      firstQueryId: firstQuery, queries: job.kind ? job.queries : file.verdicts.length, search: file.nearest_search ?? undefined,
      summary: summarizeVerdicts(file.verdicts),
      options: {
        ...(searched === undefined ? {} : { nearest: searched }),
        ...(file.tm_prediction ? { tm: file.tm_prediction.mode !== "none" } : {}),
      },
    } : undefined);
  }, [id, job, file, firstQuery, searched]);
  const verdictExpired = response.state === "error" && response.error instanceof IdentifyApiError && response.error.status === 404;
  useEffect(() => { if (verdictExpired) expireIdentifyJob(id); }, [id, verdictExpired]);

  let view;
  if (response.state === "error") view = <ErrorState error={response.error} retry={verdictExpired ? undefined : response.retry} what="the verdict file" />;
  else if (manifest.state === "error") view = <ErrorState error={manifest.error} retry={manifest.retry} what="the release manifest" />;
  else if (!result) view = <LoadingSkeleton label="Loading verdicts" />;
  else if (!result.ok) view = result.kind === "not_json"
    ? <ErrorState error={invalidIdentifyResponse()} what="the verdict file" />
    : <Callout tone="warn" title="Cannot show the verdict file" testId="identify-refusal">{result.reason}</Callout>;
  else {
    const props = { file: result.file, id, searched };
    view = <div ref={views} className="space-y-4">
      <ResultTabs route={route} file={result.file} />
      {route.tab === "overview" ? <Overview {...props} params={route.params} /> : null}
      {route.tab === "query" ? <QueryDetail {...props} index={route.index} alignment={alignment} tmDisabled={job.options?.tm === false}
        hasAlignment={job.hasAlignmentFaa || Boolean(result.file.alignment_faa)} /> : null}
      {route.tab === "nearest" ? <Nearest {...props} params={route.params} /> : null}
      {route.tab === "parameters" ? <Parameters {...props} api={api} options={job.options}
        nearestTsv={nearestTsv} proteome={job.kind === "proteome"} /> : null}
    </div>;
  }

  return <>
    <JobHeader api={api} route={route} job={job} saved={saved} file={file} raw={raw} nearestTsv={nearestTsv} expired={verdictExpired} />
    {job.kind === "proteome" && !verdictExpired ? <ProteomeCounts api={api} id={id} /> : null}
    {view}
  </>;
}

function ProteomeCounts({ api, id }: { api: Api; id: string }) {
  const summary = useResource(() => api.proteomeSummary(id), [api, id]);
  if (summary.state === "error") return <ErrorState error={summary.error} retry={summary.retry} what="the proteome summary" />;
  if (summary.state !== "ready") return <LoadingSkeleton label="Loading proteome summary" />;
  const counts = [
    ["Total proteins", summary.data.total_proteins],
    ["With a rhodopsin domain", summary.data.with_domain],
    ["Without a rhodopsin domain", summary.data.without_domain],
    ["Too short", summary.data.too_short],
    ["Too long", summary.data.too_long],
    ...(summary.data.nucleotide_like === undefined ? [] : [["Nucleotide-like proteins", summary.data.nucleotide_like]] as const),
  ] as const;
  return <section className="card space-y-3 p-4" aria-labelledby="proteome-summary">
    <h2 className="text-lg" id="proteome-summary">Proteome summary</h2>
    <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3 lg:grid-cols-6">
      {counts.map(([label, value]) => <div key={label}>
        <dt>{label}</dt><dd className="text-lg font-semibold tabular-nums">{fmtInt(value)}</dd>
      </div>)}
    </dl>
    {summary.data.novel_family_hits.length > 0 ? <p className="text-sm">
      {fmtInt(summary.data.novel_family_hits.length)} novel family {summary.data.novel_family_hits.length === 1 ? "pointer" : "pointers"} in the summary JSON
    </p> : null}
  </section>;
}

function tablePageChanged(previous: URLSearchParams, current: URLSearchParams) {
  if (previous.get("page") === current.get("page")) return false;
  const filters = (params: URLSearchParams) => {
    const copy = new URLSearchParams(params);
    copy.delete("page");
    copy.sort();
    return copy.toString();
  };
  return filters(previous) === filters(current);
}

function JobHeader({ api, route, job, saved, file, raw, nearestTsv, expired }: {
  api: Api; route: IdentifyJobRoute; job: JobStatus | null; saved?: IdentifyJob; file?: VerdictFile;
  raw?: string; nearestTsv?: boolean; expired?: boolean;
}) {
  const { id } = route;
  const first = file?.verdicts[0]?.query;
  const proteome = (job?.kind ?? saved?.kind) === "proteome";
  const queries = (proteome ? job?.queries : file?.verdicts.length) ?? job?.queries ?? saved?.queries;
  const name = saved && !saved.nameFromLink ? saved.name : proteome ? "Proteome scan"
    : first ? defaultJobName(first, queries ?? 1) : saved?.name ?? "Identification results";
  const { resubmitting, resubmit } = useIdentifyResubmit();
  const [message, setMessage] = useState("");
  const status = expired ? "expired" : job?.status ?? saved?.status;
  const statusTone = status === "done" ? "border-teal/40 bg-teal-soft text-teal-strong"
    : status === "failed" ? "badge-rejected" : status === "running" ? "badge-info" : "badge-neutral";
  const submitted = job?.submitted ?? saved?.created;
  const expires = job?.expires ?? saved?.expires;
  const release = file ? `v${file.dataset_release}` : job?.release;
  const search = file?.nearest_search;
  const options = job?.options ?? saved?.options;
  const tm = file?.tm_prediction;
  const tmLabel = tm?.mode === "none" || options?.tm === false ? "TM prediction off"
    : tm?.predictor ?? file?.verdicts.find((v) => v.tm_predictor)?.tm_predictor
      ?? (file ? `TM prediction ${UNAVAILABLE.toLowerCase()}` : options?.tm ? "TM prediction on" : "TM prediction settings unavailable");
  const nearest = search ? `nearest records in ${search.reference_set} (${fmtInt(search.reference_set_size)} records)`
    : options?.nearest === false || file?.nearest_search === null ? "nearest records off"
      : saved?.search ? `nearest records in ${saved.search.reference_set}` : "nearest record settings unavailable";
  return <>
    <Breadcrumbs separator="›" items={[{ label: "Identify", href: href.section("identify") }, { label: "Your jobs", href: href.identifyJobs() }, { label: name }]} />
    <header className="card p-4 wrap-anywhere sm:p-5">
      <PageTitle className="mb-2" docTitle={routeTitle(route)}
        badge={status ? <span className={`badge ${statusTone}`}>{JOB_STATUS_LABELS[status]}</span> : null}>{name}</PageTitle>
      <div className="mb-4 space-y-1 text-sm text-ink-2">
        <p>{proteome ? "Proteome scan" : "Identify"}{queries != null ? ` · ${fmtInt(queries)} ${proteome
          ? queries === 1 ? "protein" : "proteins" : queries === 1 ? "sequence" : "sequences"}` : ""}
          {submitted ? <> · submitted <JobTime value={submitted} /></> : null}
          {expires ? <> · expires <JobTime value={expires} /></> : null}
          {" · job "}<code>{id}</code>
        </p>
        {job?.fileOnly ? <p>{release ? `MicroRhodoDB ${release} · ` : ""}File-only results</p> : job ?
          <p>{release ? `MicroRhodoDB ${release}` : `Release ${UNAVAILABLE.toLowerCase()}`}
            {" · "}{file ? `${file.tool.package ?? "mrdb-identify"} ${file.tool.package_version}` : `Package ${UNAVAILABLE.toLowerCase()}`}
            {" · "}{nearest}{" · "}{tmLabel}</p> : null}
      </div>
      {job || saved ? <div className="flex flex-wrap items-center gap-2">
        {job?.status === "done" && status === "done" ? <>
          <a className={BUTTON} href={api.verdictsUrl(id, "tsv")} referrerPolicy="no-referrer">Download TSV</a>
          <a className={BUTTON} href={api.verdictsUrl(id, "json")} referrerPolicy="no-referrer" onClick={(e) => {
            if (raw === undefined || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
            e.preventDefault();
            saveText(raw, "verdicts.json", "application/json");
          }}>Download JSON</a>
          {nearestTsv ? <a className={BUTTON} href={api.nearestUrl(id)} referrerPolicy="no-referrer">Nearest records TSV</a> : null}
          {proteome ? <a className={BUTTON} href={api.summaryUrl(id)} referrerPolicy="no-referrer">Download summary JSON</a> : null}
          {proteome && job.hasAlignmentFaa ? <a className={BUTTON} href={api.alignmentUrl(id)} referrerPolicy="no-referrer">Download alignment FASTA</a> : null}
        </> : null}
        {status !== "expired" ? <CopyAction label="Copy link" text={() => window.location.href} copied="Result link copied." fallbackLabel="Result link" /> : null}
        {saved && !proteome ? <button type="button" className={BUTTON} disabled={resubmitting}
          onClick={() => void resubmit(saved, setMessage)}>Resubmit</button> : null}
      </div> : null}
      <p aria-live="polite" className={message ? "mt-2 text-sm text-ink-2" : "sr-only"}>{message}</p>
    </header>
  </>;
}

function JobTime({ value }: { value: string }) {
  return <time dateTime={value}>{TIME.format(new Date(value))} UTC</time>;
}

function ResultTabs({ route, file }: { route: IdentifyJobRoute; file: VerdictFile }) {
  const { id, tab } = route;
  const count = file.verdicts.reduce((sum, query) => sum + (query.nearest_records?.length ?? 0), 0);
  const urls = {
    overview: href.identifyJob(id, tab === "overview" ? route.params : undefined),
    query: href.identifyQuery(id, tab === "query" ? route.index : 1),
    nearest: href.identifyNearest(id, tab === "nearest" ? route.params : undefined),
    parameters: href.identifyParameters(id),
  };
  const labels = { overview: "Overview", query: "Query detail", nearest: `Nearest records (${fmtInt(count)})`, parameters: "Parameters" };
  return <nav aria-label="Result views" className="flex flex-wrap gap-x-2 border-b border-line">
    {(Object.keys(urls) as (keyof typeof urls)[]).map((key) => <a key={key} href={urls[key]}
      aria-current={tab === key ? "page" : undefined}
      className="border-b-3 border-transparent px-2 py-2.5 text-sm font-medium text-ink-2 no-underline aria-[current=page]:border-accent aria-[current=page]:text-ink sm:px-4">{labels[key]}</a>)}
  </nav>;
}
