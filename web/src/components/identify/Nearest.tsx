import { pushHash, replaceHash } from "../../app/navigation";
import { fmtInt } from "../../lib/format";
import { href } from "../../app/routes";
import type { NearestRecord, Verdict, VerdictFile } from "../../data/identifyTypes";
import { nearestParams, readNearestState, stepStates } from "../../lib/identifyResults";
import { EvidenceBadge } from "../Badges";
import { PercentFilter } from "../PercentFilter";
import {
  CladeLink, FilterField, Pagination, RecordLink, ScrollTable, StepChip,
  functionLabel, nearestSettings, pageRange, percent, scientific,
} from "./ResultUi";

type Hit = { record: NearestRecord; rank: number; query: string; index: number };
type State = ReturnType<typeof readNearestState>;

export function queryHits(v: Verdict, index: number): Hit[] {
  return (v.nearest_records ?? []).map((record, i) => ({ record, rank: i + 1, query: v.query, index }));
}

export function NearestTable({ hits, id, showQuery, label }: { hits: Hit[]; id: string; showQuery?: boolean; label: string }) {
  return <ScrollTable label={label} className="[&_tbody_th.record-id]:whitespace-nowrap">
    <thead><tr>
      {(showQuery ? ["Query", "#"] : ["#"]).concat(
        "Record", "Evidence", "Status", "Function class", "Clade", "Identity", "Coverage", "Bits", "E-value",
      ).map((column) => <th scope="col" className="whitespace-nowrap" key={column}>{column}</th>)}
    </tr></thead>
    <tbody>{hits.map(({ record, rank, query, index }, i) => <tr key={`${index}/${rank}`}>
      {showQuery ? <>
        <th scope="row" className="min-w-32">
          {hits[i - 1]?.index === index ? <span className="sr-only">{query}</span>
            : <a href={href.identifyQuery(id, index)} className="font-mono wrap-anywhere underline">{query}</a>}
        </th>
        <td className="num">{rank}</td>
        <td className="whitespace-nowrap"><RecordLink accession={record.mrdb_acc} /></td>
      </> : <>
        <td className="num">{rank}</td>
        <th scope="row" className="record-id"><RecordLink accession={record.mrdb_acc} /></th>
      </>}
      <td><EvidenceBadge level={record.evidence_level} /></td>
      <td className="whitespace-nowrap">{record.membership_status}</td>
      <td>{record.func_class ? functionLabel(record.func_class) : "Unresolved"}</td>
      <td className="whitespace-nowrap">{record.clade_id ? <CladeLink clade={record.clade_id} subclade={record.subclade_id} /> : "Unassigned"}</td>
      <td className="num whitespace-nowrap">{percent(record.identity)}</td>
      <td className="num whitespace-nowrap">{percent(record.query_coverage)}</td>
      <td className="num whitespace-nowrap">{record.bits}</td>
      <td className="num whitespace-nowrap">{scientific(record.evalue)}</td>
    </tr>)}</tbody>
  </ScrollTable>;
}

export function Nearest({ file, id, params, searched }: {
  file: VerdictFile; id: string; params: URLSearchParams; searched: boolean | undefined;
}) {
  const state = readNearestState(params, file.verdicts.length);
  if (!searched) return <section className="space-y-4">
    <h2 tabIndex={-1} className="text-lg">Nearest records</h2>
    <p className="card p-4">{searched === false ? "Nearest records were not searched in this job."
      : "Nearest record search details are not available in this verdict file."}</p>
  </section>;
  const allHits = file.verdicts.flatMap((v, i) => queryHits(v, i + 1));
  const hits = allHits.filter(({ record, rank, index }) =>
    (!state.query || index === state.query)
    && (state.limit === "all" || rank <= Number(state.limit))
    && (state.evidence === "any" || record.evidence_level <= state.evidence)
    && (!state.identity || record.identity >= Number(state.identity) / 100),
  );
  const selected = state.query ? file.verdicts[state.query - 1] : undefined;
  const selectedState = selected ? stepStates(selected, searched).nearest : undefined;
  const range = pageRange(hits.length, state.page);
  const url = (next: State) => href.identifyNearest(id, nearestParams(next));
  const update = (change: Partial<State>, replace = false) => (replace ? replaceHash : pushHash)(url({ ...state, ...change, page: 1 }));
  return <section className="space-y-4" aria-label="Nearest records">
    <h2 tabIndex={-1} className="text-lg">Nearest records</h2>
    <p className="text-sm text-ink-2">
      {file.nearest_search ? `DIAMOND ${file.nearest_search.diamond_version} · ${nearestSettings(file.nearest_search)}. ` : null}
      Nearest records are ranked by sequence similarity.
    </p>
    <div className="card grid gap-3 p-3 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr_1fr]">
      <FilterField label="Query">
        <select className="field" value={state.query} onChange={(e) => update({ query: Number(e.currentTarget.value) })}>
          <option value={0}>All queries</option>
          {file.verdicts.map((v, i) => <option key={i} value={i + 1}>{v.query}</option>)}
        </select>
      </FilterField>
      <FilterField label="Records per query">
        <select className="field" value={state.limit} onChange={(e) => update({ limit: readNearestState(new URLSearchParams({ hits: e.currentTarget.value })).limit })}>
          <option value="4">Top 4</option><option value="1">Top 1</option><option value="all">All</option>
        </select>
      </FilterField>
      <FilterField label="Evidence">
        <select className="field" value={state.evidence} onChange={(e) => update({ evidence: readNearestState(new URLSearchParams({ evidence: e.currentTarget.value })).evidence })}>
          <option value="any">Any</option><option value="E1">E1 only</option>
          {["E2", "E3", "E4", "E5"].map((level) => <option key={level} value={level}>E1–{level}</option>)}
        </select>
      </FilterField>
      <PercentFilter label="Min identity (%)" allowEmpty value={state.identity} onChange={(identity) => update({ identity }, true)} />
    </div>
    <p role="status" className="text-sm text-ink-2">
      {hits.length ? `Showing ${fmtInt(range.start + 1)}–${fmtInt(range.end)} of ${fmtInt(hits.length)} filtered records · ${fmtInt(allHits.length)} total`
        : "No nearest records meet these filters."}
    </p>
    {hits.length ? <>
      <NearestTable hits={hits.slice(range.start, range.end)} id={id} showQuery label="Nearest records across queries" />
      <Pagination {...range} label="Nearest record pages" getHref={(page) => url({ ...state, page })} />
    </> : selected && selectedState && selectedState !== "passed" ? <p className="flex flex-wrap items-center gap-2 text-sm">
      <a className="font-mono underline" href={href.identifyQuery(id, state.query)}>{selected.query}</a><StepChip state={selectedState} />
    </p> : null}
  </section>;
}
