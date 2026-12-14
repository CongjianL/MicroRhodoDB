import { useMemo, type ReactNode } from "react";
import { fmtInt } from "../../lib/format";
import { pushHash, replaceHash } from "../../app/navigation";
import { href } from "../../app/routes";
import type { Verdict, VerdictFile } from "../../data/identifyTypes";
import { DETECTIONS, summarizeVerdicts } from "../../lib/identifyJobs";
import { DETECTION_LABELS, overviewParams, readOverviewState, referenceTip, stepStates, type StepState } from "../../lib/identifyResults";
import {
  FilterField, HintCaveat, Pagination, RecordLink, ScrollTable, StepChip, StepValue, UNAVAILABLE,
  functionLabel, pageRange,
} from "./ResultUi";

const IDENTITY_FORMAT = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });
const COLUMNS = {
  query: "Query", length: "Length", verdict: "Verdict", score: "Score", domain: "Domain", tm: "TM",
  lysine: "Lysine", motif: "Motif", clade: "Clade", hint: "Function hint", nearest: "Nearest record",
};
type State = ReturnType<typeof readOverviewState>;
type Row = { v: Verdict; index: number; steps: ReturnType<typeof stepStates> };

function sortValue(v: Verdict, sort: State["sort"]): string | number | null | undefined {
  switch (sort) {
    case "input": return null;
    case "query": return v.query;
    case "length": return v.sequence_length;
    case "verdict": return DETECTIONS.indexOf(v.detection);
    case "score": return v.membership_score;
    case "domain": return v.domain_model;
    case "tm": return v.tm_helices;
    case "lysine": return v.retinal_lysine == null ? null : Number(v.retinal_lysine);
    case "motif": return v.helixC_motif;
    case "clade": return v.subclade_id ?? v.clade_id;
    case "hint": return v.function_hint;
    case "nearest": return v.nearest_records?.[0]?.identity;
  }
}

function compare(a: Row, b: Row, { sort, direction }: State) {
  const left = sortValue(a.v, sort);
  const right = sortValue(b.v, sort);
  if (left == null || right == null) return Number(left == null) - Number(right == null);
  const comparison = typeof left === "number" && typeof right === "number"
    ? left - right : String(left).localeCompare(String(right), "en", { numeric: true });
  return direction === "asc" ? comparison : -comparison;
}

export function Overview({ file, id, params, searched }: {
  file: VerdictFile; id: string; params: URLSearchParams; searched: boolean | undefined;
}) {
  const { verdicts } = file;
  const counts = useMemo(() => summarizeVerdicts(verdicts), [verdicts]);
  const clades = useMemo(() => [...new Set(verdicts.flatMap(({ clade_id }) => clade_id ? [clade_id] : []))].sort(), [verdicts]);
  const state = readOverviewState(params, clades);
  const queries = useMemo(() => verdicts.map((v, i) => ({ v, index: i + 1, steps: stepStates(v, searched) })), [verdicts, searched]);
  const search = state.find.trim().toLowerCase();
  const rows = queries.filter(({ v, steps }) =>
    (state.detection === "all" || v.detection === state.detection)
    && (!search || [v.query, v.clade_id, v.subclade_id].some((value) => value?.toLowerCase().includes(search)))
    && (!state.clade || (state.clade === v.classification || state.clade === v.clade_id))
    && (state.hint === "any" || (state.hint === "with") === Boolean(v.function_hint))
    && (!state.warnings || Object.values(steps).includes("warning")),
  ).sort((a, b) => compare(a, b, state));
  const range = pageRange(rows.length, state.page);
  const url = (next: State) => href.identifyJob(id, overviewParams(next));
  const update = (change: Partial<State>, replace = false) => (replace ? replaceHash : pushHash)(url({ ...state, ...change, page: 1 }));

  return <section aria-label="Overview" className="space-y-4">
    <h2 tabIndex={-1} className="text-lg">Overview</h2>
    <div role="group" aria-label="Filter by verdict" className="grid grid-cols-2 gap-2 min-[760px]:grid-cols-5">
      {(["all", ...DETECTIONS] as const).map((detection) => {
        const count = detection === "all" ? verdicts.length : counts[detection];
        return <button type="button" key={detection} disabled={count === 0} aria-pressed={state.detection === detection}
          onClick={() => update({ detection })}
          className="card min-w-0 px-3 py-2 text-left text-sm hover:border-accent aria-pressed:border-accent aria-pressed:bg-accent-soft disabled:cursor-not-allowed disabled:bg-subtle disabled:text-ink-2">
          <strong className="block text-2xl tabular-nums">{fmtInt(count)}</strong>
          {detection === "all" ? "All queries" : DETECTION_LABELS[detection]}
        </button>;
      })}
    </div>
    <div className="card grid min-w-0 gap-3 p-3 min-[760px]:grid-cols-[2fr_1fr_1fr_auto] min-[760px]:items-end">
      <FilterField label="Find a query">
        <input className="field" type="search" placeholder="Query name or clade" value={state.find}
          onChange={(e) => update({ find: e.currentTarget.value }, true)} />
      </FilterField>
      <FilterField label="Clade">
        <select className="field" value={state.clade} onChange={(e) => update({ clade: e.currentTarget.value })}>
          <option value="">Any clade</option>
          {clades.map((clade) => <option key={clade}>{clade}</option>)}
          <option value="unassigned">Unassigned</option>
          <option value="not_classified">Not classified</option>
        </select>
      </FilterField>
      <FilterField label="Function hint">
        <select className="field" value={state.hint} onChange={(e) => update({ hint: readOverviewState(new URLSearchParams({ hint: e.currentTarget.value })).hint })}>
          <option value="any">Any</option><option value="with">With a hint</option><option value="without">Without a hint</option>
        </select>
      </FilterField>
      <label className="flex min-h-10 items-center gap-2 text-sm font-medium">
        <input type="checkbox" className="size-4 accent-accent" checked={state.warnings} onChange={(e) => update({ warnings: e.currentTarget.checked })} />
        Only queries with warnings
      </label>
    </div>
    <p role="status" className="text-sm text-ink-2">
      {rows.length ? `Showing ${fmtInt(range.start + 1)}–${fmtInt(range.end)} of ${fmtInt(rows.length)} queries` : "No queries match these filters."}
      {rows.length ? ` · sorted by ${state.sort === "input" ? "input order" : COLUMNS[state.sort].toLowerCase()}` : null}
    </p>
    {rows.length ? <>
      <ScrollTable label="Identification overview" className="[&_td]:px-2.5 [&_th]:px-2.5">
        <thead><tr>{(Object.keys(COLUMNS) as (keyof typeof COLUMNS)[]).map((column) =>
          <th key={column} scope="col" aria-sort={state.sort === column ? (state.direction === "asc" ? "ascending" : "descending") : undefined}>
            <button type="button" className="inline-flex min-h-6 items-center gap-1 whitespace-nowrap text-left hover:underline"
              onClick={() => update({ sort: column, direction: state.sort === column && state.direction === "asc" ? "desc" : "asc" })}>
              {COLUMNS[column]} <span aria-hidden="true">{state.sort === column ? (state.direction === "asc" ? "↑" : "↓") : "↕"}</span>
            </button>
          </th>,
        )}</tr></thead>
        <tbody>{rows.slice(range.start, range.end).map((row) => <OverviewRow key={row.index} {...row} id={id} />)}</tbody>
      </ScrollTable>
      <Pagination {...range} label="Overview pages" getHref={(page) => url({ ...state, page })} />
    </> : null}
    <ul aria-label="Step status legend" className="flex flex-wrap gap-x-3 gap-y-2 text-sm">
      {(["passed", "warning", "failed", "not_applicable", "not_run", "unavailable"] as const).map((status) =>
        <li key={status}><StepChip state={status} /></li>,
      )}
    </ul>
    <HintCaveat file={file} />
  </section>;
}

function StepCell({ state, value, link, children }: {
  state: StepState; value?: string | number | null; link?: string; children?: ReactNode;
}) {
  return <td><StepValue state={state} value={value} link={link} />
    {children != null ? <div className="mt-1 text-xs wrap-anywhere text-ink-2">{children}</div> : null}
  </td>;
}

function OverviewRow({ v, index, steps, id }: Row & { id: string }) {
  const hit = steps.nearest === "passed" ? v.nearest_records?.[0] : undefined;
  const tip = referenceTip(v);
  return <tr>
    <th scope="row" className="min-w-32">
      <a href={href.identifyQuery(id, index)} className="font-mono wrap-anywhere underline">{v.query}</a>
      {v.identical_records[0] ? <div className="mt-1 text-xs text-ink-2">Identical to <RecordLink accession={v.identical_records[0].mrdb_acc} />
        {v.identical_records.length > 1 ? ` +${v.identical_records.length - 1}` : ""}</div> : null}
    </th>
    <td className="num">{v.sequence_length ?? UNAVAILABLE}</td>
    <td className="wrap-anywhere">{DETECTION_LABELS[v.detection]}
      {v.meets_member_score ? <div className="mt-1 text-xs text-ink-2">Release-member score</div> : null}
      {v.novel_family_hit ? <div className="mt-1 text-xs text-ink-2">Family HMM {v.novel_family_hit}</div> : null}
    </td>
    <td className="num">{v.membership_score.toFixed(4)}</td>
    <StepCell state={steps.domain} value={v.domain_model}>
      {v.domain_model && v.domain_score != null ? `${v.domain_score.toFixed(1)} bits` : null}
    </StepCell>
    <StepCell state={steps.tm} value={v.tm_helices}>
      {steps.tm === "warning" ? <span className="whitespace-nowrap">7 expected</span> : null}
    </StepCell>
    <StepCell state={steps.lysine}
      value={v.retinal_lysine ? (v.retinal_lysine_position != null ? `K${v.retinal_lysine_position}` : "Present") : "Absent"} />
    <StepCell state={steps.motif} value={v.helixC_motif} />
    <StepCell state={steps.clade} value={v.subclade_id ?? v.clade_id ?? "Unassigned"} link={v.clade_id ? href.clade(v.clade_id) : undefined}>
      {tip ? <>Clade of the identical reference-tree tip <RecordLink accession={tip.mrdb_acc} /> (not placed)</>
        : v.clade_id ? (v.clade_lwr == null ? `LWR ${UNAVAILABLE.toLowerCase()}` : `LWR ${v.clade_lwr.toFixed(3)}`) : null}
    </StepCell>
    <StepCell state={steps.hint} value={v.function_hint ? functionLabel(v.function_hint) : null}>
      {v.function_hint && v.hint_reference ? <><RecordLink accession={v.hint_reference} />
        {v.hint_identity != null ? ` · ${IDENTITY_FORMAT.format(v.hint_identity)}` : ""}</> : null}
    </StepCell>
    <StepCell state={steps.nearest} value={hit?.mrdb_acc} link={hit ? href.record(hit.mrdb_acc) : undefined}>
      {hit ? `${IDENTITY_FORMAT.format(hit.identity)} · ${hit.evidence_level}` : null}
    </StepCell>
  </tr>;
}
