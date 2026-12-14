/** Provenance and per-query reports for a completed identification job. */
import { useState, type ReactNode } from "react";
import { referenceSetLabel } from "../data/downloadCatalog";
import { href } from "../app/routes";
import type { HintNote, NearestRecord, PlacementFlag, Verdict, VerdictFile } from "../data/identifyTypes";
import { Callout } from "./common";

const DETECTION: Record<Verdict["detection"], string> = {
  type_I_rhodopsin: "Type-I rhodopsin",
  heliorhodopsin: "Heliorhodopsin",
  rhodopsin_like_not_type_I: "Rhodopsin-like, not Type-I",
  not_a_rhodopsin: "Not a rhodopsin",
};
const PLACEMENT_FLAG: Record<Exclude<PlacementFlag, null>, string> = {
  heliorhodopsin_outgroup: "placed in the heliorhodopsin outgroup",
  long_pendant: "distant placement (pendant > 1.0)",
  not_placed: "could not be placed",
};
const HINT_NOTE: Record<Exclude<HintNote, null>, string> = {
  not_classified: "no hint: not classified",
  unassigned: "no hint: no clade",
  no_E1_in_clade: "no hint: no E1 record in the clade",
  motif_differs: "no hint: helix-C motif differs from the nearest E1 record",
};

export function IdentifyVerdicts({ file }: { file: VerdictFile }) {
  const t = file.tool;
  return (
    <>
      <dl className="mb-4 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm" data-testid="identify-provenance">
        <dt>Release</dt><dd>v{file.dataset_release} (database SHA-256 <code>{file.database_sha256.slice(0, 12)}…</code>)</dd>
        <dt>Made with</dt><dd>{t.package ?? "MicroRhodoDB package"} {t.package_version}{t.git_commit ? <> at commit <code>{t.git_commit.slice(0, 10)}</code>{t.git_dirty ? " (with uncommitted changes)" : ""}</> : ""}</dd>
        <dt>Queries</dt><dd>{file.verdicts.length}</dd>
      </dl>
      <div className="mb-4">
        <Callout tone="info" title="A function hint is a hypothesis" testId="identify-hint-caveat">
          The hint is the function of the nearest experimentally characterised (E1) record in the query's clade, given only when
          their helix-C motifs are equal. It is a hypothesis, not an evidence level: E1–E5 describe release records only.
          Detection uses the gated 0.70 score threshold; release membership needs 0.86. See <a href={href.section("help")}>Help</a>.
        </Callout>
      </div>
      {file.nearest_search ? <p className="mb-3 text-sm">
        Nearest records in {referenceSetLabel(file.nearest_search.reference_set)} ({file.nearest_search.reference_set_size.toLocaleString("en-US")} records),
        up to {file.nearest_search.max_nearest} per query at E-value ≤ {file.nearest_search.evalue}
        {file.nearest_search.min_identity !== null ? `, identity ≥ ${file.nearest_search.min_identity}%` : ", any identity"}.
        Nearest records never change the identification.
      </p> : null}
      <div className="space-y-4" data-testid="identify-table">
        {file.verdicts.map(v => <QueryReport key={v.query} v={v} searched={Boolean(file.nearest_search)} />)}
      </div>
    </>
  );
}

const STATE = {
  passed: "Passed",
  warning: "Warning",
  failed: "Failed",
  not_run: "Not run",
  not_applicable: "Not applicable",
  unavailable: "Not available",
};

function Step({ title, state, children }: { title: string; state: keyof typeof STATE; children?: ReactNode }) {
  return <li className="border-t border-line py-2">
    <h3 className="flex flex-wrap items-baseline justify-between gap-x-3 font-medium">
      {title} <span className="text-xs font-normal text-ink-2">{STATE[state]}</span>
    </h3>
    <div className="text-sm text-ink-2 empty:hidden">{children}</div>
  </li>;
}

function QueryReport({ v, searched }: { v: Verdict; searched: boolean }) {
  const domainState = v.domain_model === undefined ? "unavailable" : v.domain_model ? "passed" : "failed";
  const tmState = v.tm_status === "predicted" ? (v.tm_helices === 7 ? "passed" : "warning") : v.tm_status ?? "unavailable";
  const lysineState = v.retinal_lysine === undefined ? "unavailable"
    : v.retinal_lysine === null ? "not_applicable" : v.retinal_lysine ? "passed" : "failed";
  const motifState = v.detection === "not_a_rhodopsin" || v.detection === "heliorhodopsin" ? "not_applicable"
    : v.helixC_motif && !v.helixC_motif.includes("-") ? "passed" : "warning";
  const cladeState = v.classification === "assigned" ? "passed"
    : v.classification === "not_classified" ? "not_applicable" : "warning";
  const hintState = v.function_hint ? "passed" : v.clade_id ? "warning" : "not_applicable";
  const nearestState = !searched ? (v.nearest_records ? "not_run" : "unavailable")
    : v.nearest_records?.length ? "passed" : "warning";

  return (
    <article aria-label={`Identification report for ${v.query}`} data-testid="identify-row"
      className="rounded-lg border border-line bg-surface px-4 py-3 [overflow-wrap:anywhere]">
      <h2 className="font-mono text-base font-semibold">{v.query}</h2>
      <p className="mt-1 text-sm">
        <strong>{DETECTION[v.detection]}</strong>{" · "}
        score {v.membership_score.toFixed(4)}{v.meets_member_score ? " (≥ 0.86)" : ""}
      </p>
      {v.novel_family_hit ? <p className="text-sm">Family HMM {v.novel_family_hit}</p> : null}
      {v.identical_records.length > 0 ? <div className="mt-2 text-sm">
        <h3 className="font-medium">Identical release records</h3>
        <ul>{v.identical_records.map(r => <li key={r.source_acc}>
          <a href={href.record(r.mrdb_acc)}>{r.mrdb_acc}</a> {r.source_acc} · {r.membership_status} · {r.evidence_level}
          {r.func_class ? ` · ${r.func_class}` : ""}
        </li>)}</ul>
      </div> : null}
      <ol aria-label="Identification steps" className="mt-3 list-decimal pl-5 text-sm">
        <Step title="Rhodopsin domain" state={domainState}>
          {v.domain_model === null ? "No rhodopsin domain detected." : null}
          {v.domain_model ? <>
            {v.domain_model}{v.domain_score != null ? ` · ${v.domain_score.toFixed(1)} bits` : ""}
            {v.domain_coverage != null ? ` · ${(v.domain_coverage * 100).toFixed(1)}% HMM coverage` : ""}
          </> : null}
        </Step>
        <Step title="TM helices" state={tmState}>
          {v.tm_status === "predicted" && v.tm_helices != null ? <>
            {v.tm_helices === 7 ? "7 predicted, consistent with a rhodopsin" : `${v.tm_helices} predicted; 7 expected`}
            {v.tm_predictor ? ` · ${v.tm_predictor}` : ""}
          </> : v.tm_note}
        </Step>
        <Step title="Retinal Schiff-base lysine" state={lysineState}>
          {v.retinal_lysine === true ? (v.retinal_lysine_position != null
            ? `Lysine at residue ${v.retinal_lysine_position}` : "Lysine at the aligned site") : null}
          {v.retinal_lysine === false ? (v.retinal_lysine_position != null
            ? `No lysine at residue ${v.retinal_lysine_position}` : "No lysine at the aligned site") : null}
        </Step>
        <Step title="Key motif 85/89/96" state={motifState}>
          {v.helixC_motif ? <>{v.helixC_motif}{v.motif_class ? ` · ${v.motif_class}` : ""}</>
            : motifState === "warning" ? "Motif unavailable" : null}
        </Step>
        <Step title="Clade" state={cladeState}>
          {v.clade_id ? <a href={href.clade(v.clade_id)}>{v.clade_id}</a> : v.classification === "unassigned" ? "Unassigned" : null}
          {v.subclade_id ? ` · ${v.subclade_id}` : ""}
          {v.clade_lwr != null ? <> · LWR {v.clade_lwr.toFixed(3)}</> : v.clade_lwr === undefined && v.clade_id
            ? <span className="block">LWR not available</span> : null}
          {v.placement_flag ? <span className="block">{PLACEMENT_FLAG[v.placement_flag]}</span> : null}
        </Step>
        <Step title="Function hint" state={hintState}>
          {v.function_hint}
          {v.hint_reference ? (
            <span className="block">Nearest E1 <a href={href.record(v.hint_reference)}>{v.hint_reference}</a>
              {v.hint_identity !== null ? ` at ${(v.hint_identity * 100).toFixed(1)}% identity` : ""}</span>
          ) : null}
          {v.hint_note ? <span className="block">{HINT_NOTE[v.hint_note]}</span> : null}
        </Step>
        <Step title="Nearest records" state={nearestState}>
          {searched && v.nearest_records ? <NearestList records={v.nearest_records} query={v.query} /> : null}
        </Step>
      </ol>
    </article>
  );
}

function NearestList({ records, query }: { records: NearestRecord[]; query: string }) {
  const [expanded, setExpanded] = useState(false);
  return <section aria-label={`Nearest records for ${query}`} className="space-y-1 py-1 text-sm">
    {records.length === 0 ? <p>No records met the search criteria.</p> : (
      <ol className="list-decimal pl-6">
        {(expanded ? records : records.slice(0, 5)).map(r => <li key={r.mrdb_acc}>
          <a href={href.record(r.mrdb_acc)}>{r.mrdb_acc}</a>{" "}
          <span className="rounded bg-subtle px-1 font-medium">{r.evidence_level}</span>
          {" · "}{r.membership_status}{" · "}{r.func_class ?? "No function class"}
          {r.clade_id ? <>{" · "}<a href={href.clade(r.clade_id)}>{r.clade_id}</a></> : null}
          {" · "}{(r.identity * 100).toFixed(2)}% identity{" · "}{r.bits} bits
        </li>)}
      </ol>
    )}
    {records.length > 5 ? <button type="button" className="btn btn-secondary btn-sm" aria-expanded={expanded}
      onClick={() => setExpanded(!expanded)}>{expanded ? "Show fewer" : `Show all ${records.length}`}</button> : null}
  </section>;
}
