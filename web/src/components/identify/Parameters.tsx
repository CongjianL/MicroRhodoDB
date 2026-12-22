import type { ReactNode } from "react";
import { fmtInt } from "../../lib/format";
import type { VerdictFile } from "../../data/identifyTypes";
import { referenceTip, reproductionCommand, stepStates } from "../../lib/identifyResults";
import type { createIdentifyApi, JobOptions } from "../../lib/identifyServer";
import { CopyAction, ScrollTable, UNAVAILABLE, nearestSettings } from "./ResultUi";

export function Parameters({ file, api, id, options, nearestTsv, searched, proteome }: {
  file: VerdictFile;
  api: ReturnType<typeof createIdentifyApi>;
  id: string;
  options?: JobOptions;
  nearestTsv: boolean;
  searched: boolean | undefined;
  proteome?: boolean;
}) {
  const { verdicts, tool, tools, tm_prediction: tm, nearest_search: search } = file;
  const release = `v${file.dataset_release}`;
  const toolName = (name: string, version?: string | null) => `${name} ${version ?? `(version ${UNAVAILABLE.toLowerCase()})`}`;
  const outOf = (count: number) => `${fmtInt(count)} of ${fmtInt(verdicts.length)} queries`;
  const reports = verdicts.map((v) => stepStates(v, searched));
  const lysineCount = reports.some((r) => r.lysine === "unavailable") ? UNAVAILABLE
    : outOf(reports.filter((r) => r.lysine === "passed" || r.lysine === "failed").length);
  const tmCount = options?.tm === false || tm?.mode === "none" ? outOf(0)
    : reports.some((r) => r.tm === "unavailable") ? UNAVAILABLE
      : outOf(reports.filter((r) => r.tm === "passed" || r.tm === "warning").length);
  const tmPredictor = tm?.predictor ?? verdicts.find((v) => v.tm_predictor)?.tm_predictor;
  const tmSettings = tm ? [
    `Mode ${tm.mode}`,
    tm.max_queries != null ? `first ${fmtInt(tm.max_queries)} eligible queries` : "no query limit",
    tm.max_length != null ? `domains of up to ${fmtInt(tm.max_length)} residues` : "no length limit",
  ].join(" · ") : options?.tm === false ? "Off" : UNAVAILABLE;
  const thresholds = [
    file.detection_threshold != null ? `detection ≥ ${file.detection_threshold.toFixed(2)}` : null,
    file.member_threshold != null ? `release-member level ≥ ${file.member_threshold.toFixed(2)}` : null,
  ].filter(Boolean);
  const command = reproductionCommand(file, options);
  const urls = [
    ["Job status", api.statusUrl(id)], proteome ? ["Summary JSON", api.summaryUrl(id)] : ["Query FASTA", api.queriesUrl(id)],
    ["Verdicts JSON", api.verdictsUrl(id, "json")], ["Verdicts TSV", api.verdictsUrl(id, "tsv")],
    ...(nearestTsv ? [["Nearest records TSV", api.nearestUrl(id)]] : []),
  ];

  return <div className="space-y-4">
    <section className="card space-y-3 p-4" aria-labelledby="results-provenance">
      <h2 id="results-provenance" tabIndex={-1} className="text-lg">Release and software</h2>
      <dl data-testid="identify-provenance" className="grid gap-x-4 gap-y-2 text-sm wrap-anywhere sm:grid-cols-[max-content_minmax(0,1fr)]">
        <Info label="Database release">MicroRhodoDB {release}</Info>
        <Info label="Database SHA-256"><code>{file.database_sha256}</code></Info>
        <Info label="Identification bundle">{file.bundle ? <>Format {file.bundle.format_version} · manifest SHA-256 <code>{file.bundle.manifest_sha256}</code></> : UNAVAILABLE}</Info>
        <Info label="Package">{tool.package ?? "mrdb-identify"} {tool.package_version}</Info>
        <Info label="Commit">{tool.git_commit ? <><code>{tool.git_commit}</code>{tool.git_dirty ? " · uncommitted changes" : ""}</> : UNAVAILABLE}</Info>
        <Info label="Verdict file">Schema {file.schema_version}</Info>
      </dl>
    </section>
    <section className="card space-y-3 p-4" aria-labelledby="job-analyses">
      <h2 id="job-analyses" className="text-lg">Analyses in this job</h2>
      <ScrollTable label="Analyses in this job">
        <thead><tr>{["Analysis", "Tool", "Settings", "Ran"].map((col) => <th scope="col" key={col}>{col}</th>)}</tr></thead>
        <tbody>
          <Analysis name="Rhodopsin domain and membership score" tool={`${toolName("HMMER", tools?.hmmer)} · hmmsearch`} ran={outOf(verdicts.length)}>
            PF01036, PF18761 and family HMMs{thresholds.length ? ` · ${thresholds.join(" · ")}` : ""}
          </Analysis>
          <Analysis name="Clade placement" tool={`${toolName("MAFFT", tools?.mafft)}, ${toolName("EPA-ng", tools?.epa_ng)}`}
            ran={outOf(verdicts.filter((v) => v.detection === "type_I_rhodopsin" && !v.identical_records.some((r) => r.is_reference_tip)).length)}>
            Reference tree of {release}{verdicts.some(referenceTip) ? " · identical reference-tree tips use their existing clade" : ""}
          </Analysis>
          <Analysis name="Retinal lysine and helix-C motif" tool="MicroRhodoDB rules" ran={lysineCount}>
            Bacteriorhodopsin positions 216 and 85/89/96{verdicts.some((v) => v.domain_model === "PF18761" && v.retinal_lysine != null)
              ? " · heliorhodopsin retinal site (PF18761 match state 230)" : ""}
          </Analysis>
          <Analysis name="Function hint" tool="MicroRhodoDB rules" ran={outOf(verdicts.filter((v) => Boolean(v.clade_id)).length)}>
            Nearest E1 record in the clade with a matching helix-C motif{file.schema_version === "1.3.0" ? ", for Type-I members" : ""}
          </Analysis>
          <Analysis name="TM helices" tool={tmPredictor ?? UNAVAILABLE} ran={tmCount}>{tmSettings}</Analysis>
          <Analysis name="Nearest records" tool={toolName("DIAMOND", search?.diamond_version ?? tools?.diamond)}
            ran={searched == null ? UNAVAILABLE : outOf(searched ? verdicts.length : 0)}>
            {search ? nearestSettings(search) : searched === false ? "Off" : UNAVAILABLE}
          </Analysis>
        </tbody>
      </ScrollTable>
    </section>
    {!proteome ? <section className="card space-y-3 p-4" aria-labelledby="reproduce-job">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="reproduce-job" className="text-lg">Run the same job locally</h2>
        {command ? <CopyAction label="Copy command" text={() => command} copied="Command copied." fallbackLabel="Command" /> : null}
      </div>
      {command ? <>
        <p className="text-sm text-ink-2">Install <code>mrdb-identify=={tool.package_version}</code> and <a href={api.queriesUrl(id)} referrerPolicy="no-referrer">save the original FASTA</a> as <code>queries.faa</code>.</p>
        <pre className="rounded bg-subtle p-3 text-sm whitespace-pre-wrap wrap-anywhere"><code>{command}</code></pre>
      </> : <p className="text-sm">Not available. The verdict file lacks the settings needed to reproduce this job.</p>}
    </section> : null}
    <section className="card space-y-3 p-4" aria-labelledby="job-api">
      <h2 id="job-api" className="text-lg">Programmatic access</h2>
      <dl className="grid gap-x-4 gap-y-2 text-sm wrap-anywhere sm:grid-cols-[max-content_minmax(0,1fr)]">
        {urls.map(([label, url]) => <Info key={label} label={label}><code>GET <a href={url} referrerPolicy="no-referrer">{url}</a></code></Info>)}
      </dl>
    </section>
  </div>;
}

function Info({ label, children }: { label: string; children: ReactNode }) {
  return <><dt className="font-medium text-ink-2">{label}</dt><dd className="min-w-0">{children}</dd></>;
}

function Analysis({ name, tool, ran, children }: { name: string; tool: string; ran: string; children: ReactNode }) {
  return <tr><th scope="row" className="min-w-40 align-top">{name}</th><td className="min-w-32">{tool}</td>
    <td className="min-w-48">{children}</td><td className="min-w-24">{ran}</td></tr>;
}
