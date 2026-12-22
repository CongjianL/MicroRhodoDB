import { useEffect, useRef, useState, type ReactNode } from "react";
import { fmtInt } from "../../lib/format";
import { pushHash } from "../../app/navigation";
import { href } from "../../app/routes";
import type { Verdict, VerdictFile } from "../../data/identifyTypes";
import { DETECTION_LABELS, STEP_LABELS, referenceTip, stepStates } from "../../lib/identifyResults";
import { NearestTable, queryHits } from "./Nearest";
import {
  BUTTON, CladeLink, FilterField, RecordLink, UNAVAILABLE, VerdictChip, functionLabel, percent, scientific,
} from "./ResultUi";
import { SequenceFeatures, helixLetter } from "./SequenceFeatures";
import { StepFlow } from "./StepFlow";
import { QueryPlacement } from "./QueryPlacement";
import { QueryAlignment, type AlignmentResource } from "./QueryAlignment";

const PLACEMENT = {
  heliorhodopsin_outgroup: "Placed in the heliorhodopsin outgroup",
  long_pendant: "Distant placement (pendant length > 1.0)",
  not_placed: "Could not be placed",
};

const HINT = {
  not_classified: "The query was not classified.",
  unassigned: "No clade was assigned.",
  not_a_member: "Function hints are given only to Type-I members, as the release's E2 rule requires: the query is not identical to a member record and does not meet the member criteria (score ≥ 0.86, retinal lysine, complete core).",
  no_E1_in_clade: "No E1 record in the clade.",
  motif_differs: "The helix-C motif differs from the nearest E1 record.",
};

export function QueryDetail({ file, id, index, searched, alignment, hasAlignment, tmDisabled }: {
  file: VerdictFile; id: string; index: number; searched: boolean | undefined;
  alignment: AlignmentResource; hasAlignment: boolean; tmDisabled: boolean;
}) {
  const list = useRef<HTMLElement>(null);
  useEffect(() => {
    const menu = list.current;
    const active = menu?.querySelector<HTMLAnchorElement>('[aria-current="page"]');
    if (!menu || !active) return;
    if (active.offsetTop < menu.scrollTop) menu.scrollTop = active.offsetTop;
    if (active.offsetTop + active.offsetHeight > menu.scrollTop + menu.clientHeight) {
      menu.scrollTop = active.offsetTop + active.offsetHeight - menu.clientHeight;
    }
  }, [index]);

  const { verdicts } = file;
  const v = verdicts[index - 1];
  return <div className="grid min-w-0 gap-4 lg:grid-cols-[minmax(10rem,15rem)_minmax(0,1fr)]">
    <nav ref={list} aria-label="Queries" className="card relative hidden max-h-[70vh] self-start overflow-auto p-1.5 lg:block">
      {verdicts.map((item, i) => <a key={i} href={href.identifyQuery(id, i + 1)}
        aria-current={i + 1 === index ? "page" : undefined}
        className="block rounded border-l-3 border-transparent px-2 py-2 text-sm wrap-anywhere aria-[current=page]:border-accent aria-[current=page]:bg-accent-soft">
        <span className="font-mono font-semibold">{item.query}</span>
        <span className="block text-xs text-ink-2">{DETECTION_LABELS[item.detection]}{item.clade_id ? ` · ${item.clade_id}` : ""}</span>
      </a>)}
    </nav>
    <div className="min-w-0 lg:hidden">
      <FilterField label="Query">
        <select className="field" value={v ? index : ""} onChange={(e) => pushHash(href.identifyQuery(id, Number(e.currentTarget.value)))}>
          {v ? null : <option value="" disabled>Choose a query</option>}
          {verdicts.map((item, i) => <option key={i} value={i + 1}>{item.query}</option>)}
        </select>
      </FilterField>
    </div>
    {v ? <QueryReport key={`${id}/${index}`} v={v} index={index} file={file} id={id} searched={searched} alignment={alignment}
      hasAlignment={hasAlignment} tmDisabled={tmDisabled || file.tm_prediction?.mode === "none" || v.tm_note === "TM-helix prediction was disabled."} />
      : <h2 tabIndex={-1} className="card p-4 text-lg">Query {fmtInt(index)} is unavailable. This job has {fmtInt(verdicts.length)} {verdicts.length === 1 ? "query" : "queries"}.</h2>}
  </div>;
}

function QueryReport({ v, index, file, id, searched, alignment, hasAlignment, tmDisabled }: {
  v: Verdict; index: number; file: VerdictFile; id: string; searched: boolean | undefined;
  alignment: AlignmentResource; hasAlignment: boolean; tmDisabled: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const states = stepStates(v, searched);
  const hits = queryHits(v, index);
  const tip = referenceTip(v);
  const clade = v.clade_id ? <CladeLink clade={v.clade_id} subclade={v.subclade_id} />
    : v.classification === "unassigned" ? "Unassigned" : "Not classified";
  const segments = v.tm_segments?.map(([start, end], i) => `${helixLetter(i)} ${start}–${end}`).join(", ");
  const lysineElsewhere = v.retinal_lysine && v.retinal_lysine_position != null && v.domain_start != null
    && v.domain_end != null && (v.retinal_lysine_position < v.domain_start || v.retinal_lysine_position > v.domain_end);
  const positions = v.motif_positions?.map((pos, i) => pos == null ? `site ${[85, 89, 96][i]} ${UNAVAILABLE.toLowerCase()}`
    : `${v.helixC_motif?.[i] ?? ""}${pos}`).join(", ");
  const search = file.nearest_search;
  const bestHit = hits[0]?.record;
  const bestBranch = v.placement_branches?.[0];
  const details: Record<keyof typeof STEP_LABELS, ReactNode> = {
    domain: v.domain_model ? <>
      {v.domain_model}{v.domain_score != null ? ` · ${v.domain_score.toFixed(1)} bits` : ""}
      {v.domain_coverage != null ? ` · ${percent(v.domain_coverage)} HMM coverage` : ""}
      {v.domain_start != null && v.domain_end != null ? ` · residues ${v.domain_start}–${v.domain_end}` : ""}
    </> : states.domain === "failed" ? "No rhodopsin domain detected." : null,
    tm: v.tm_status === "predicted" && v.tm_helices != null ? <>
      {v.tm_helices === 7 ? "7 predicted, consistent with a rhodopsin" : `${v.tm_helices} predicted (7 expected)`}
      {v.tm_predictor ? ` · ${v.tm_predictor}` : ""}
      {segments ? <div>Helix ranges {segments}</div> : null}
    </> : v.tm_note,
    lysine: v.retinal_lysine == null ? null : <>
      {v.retinal_lysine ? "Lysine" : "No lysine"}{v.retinal_lysine_position != null ? ` at residue ${v.retinal_lysine_position}` : " at the aligned site"}
      {v.domain_model === "PF18761" ? " · heliorhodopsin retinal site (PF18761 match state 230)" : " · bacteriorhodopsin position 216"}
      {lysineElsewhere ? <div>In another rhodopsin domain of the query, outside residues {v.domain_start}–{v.domain_end}</div> : null}
    </>,
    motif: v.helixC_motif ? <>
      {v.helixC_motif}{v.motif_class ? ` · ${functionLabel(v.motif_class)}` : ""}
      {positions ? <div>Query residues {positions}</div> : null}
    </> : states.motif === "warning" ? "Motif unavailable." : null,
    clade: <>
      {clade}
      {tip ? <div>{tip.clade_id ? "Clade of the identical reference-tree tip " : "Identical to reference-tree tip "}
        <RecordLink accession={tip.mrdb_acc} /> (not placed)</div>
        : v.clade_lwr != null ? ` · LWR ${v.clade_lwr.toFixed(3)}`
          : v.clade_id ? ` · LWR ${UNAVAILABLE.toLowerCase()}` : null}
      {v.placement_flag ? <div>{PLACEMENT[v.placement_flag]}</div> : null}
      {bestBranch ? <div>EPA-ng branch {bestBranch.edge} · LWR {bestBranch.lwr.toFixed(3)} · pendant length {bestBranch.pendant_length.toFixed(3)}</div> : null}
    </>,
    hint: <>
      {v.function_hint ? functionLabel(v.function_hint) : null}
      {v.hint_reference ? <div>Nearest E1 record <RecordLink accession={v.hint_reference} />
        {v.hint_identity != null ? ` at ${percent(v.hint_identity)} identity` : ""}
        {v.function_hint ? ` · matching helix-C motif${v.helixC_motif ? ` (${v.helixC_motif})` : ""}` : ""}</div> : null}
      {v.function_hint ? <div>This function hint is a hypothesis.</div> : null}
      {v.hint_note ? HINT[v.hint_note] : null}
    </>,
    nearest: bestHit ? <>{fmtInt(hits.length)} {hits.length === 1 ? "record" : "records"}
      {search ? ` in ${search.reference_set} · E-value ≤ ${scientific(search.evalue)}` : ""}
      {" · nearest record "}{percent(bestHit.identity)} identity · <RecordLink accession={bestHit.mrdb_acc} /> ({bestHit.evidence_level})</>
      : states.nearest === "warning" ? "No records met the search criteria." : null,
  };

  return <article aria-label={`Identification report for ${v.query}`} className="min-w-0 space-y-4 wrap-anywhere">
    <section aria-labelledby="query-summary" className="card space-y-3 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 id="query-summary" tabIndex={-1} className="font-mono text-xl">{v.query}</h2>
          <p className="mt-1 text-sm text-ink-2">{v.sequence_length == null ? `Length ${UNAVAILABLE.toLowerCase()}` : `${fmtInt(v.sequence_length)} aa`} · query {index} of {fmtInt(file.verdicts.length)}</p>
        </div>
        <nav aria-label="Query navigation" className="flex gap-2">
          {index > 1 ? <a className={BUTTON} href={href.identifyQuery(id, index - 1)}>Previous</a> : <button className={BUTTON} type="button" disabled>Previous</button>}
          {index < file.verdicts.length ? <a className={BUTTON} href={href.identifyQuery(id, index + 1)}>Next</a> : <button className={BUTTON} type="button" disabled>Next</button>}
        </nav>
      </div>
      <dl className="grid grid-cols-2 gap-3 border-t border-line pt-3 text-sm lg:grid-cols-4">
        <div><dt className="text-ink-2">Verdict</dt><dd><VerdictChip detection={v.detection} /></dd></div>
        <div><dt className="text-ink-2">Membership score</dt><dd>{v.membership_score.toFixed(4)}
          {v.meets_member_score ? <span className="block text-xs text-ink-2">Release-member level</span> : null}</dd></div>
        <div><dt className="text-ink-2">Clade</dt><dd>{clade}
          {v.clade_lwr != null ? <span className="block text-xs text-ink-2">LWR {v.clade_lwr.toFixed(3)}</span> : null}</dd></div>
        <div><dt className="text-ink-2">Function hint</dt><dd>{v.function_hint ? functionLabel(v.function_hint) : "No hint"}</dd></div>
      </dl>
      {v.novel_family_hit ? <p className="text-sm">Family HMM {v.novel_family_hit}</p> : null}
      {v.identical_records.length ? <div className="border-t border-line pt-3 text-sm">
        <h3 className="font-medium">Identical release records</h3>
        <ul className="mt-1 space-y-1">{v.identical_records.map((record) => <li key={`${record.mrdb_acc}/${record.source_acc}`}>
          <RecordLink accession={record.mrdb_acc} /> ({record.source_acc}) · {record.evidence_level}
          {" · "}{record.func_class ? functionLabel(record.func_class) : "Unresolved"}
          {record.is_reference_tip ? " · reference-tree tip" : ""}
        </li>)}</ul>
      </div> : null}
    </section>
    <StepFlow states={states} tmDisabled={tmDisabled} details={details} values={{
      domain: [v.domain_model, v.domain_score == null ? null : `${v.domain_score.toFixed(1)} bits`],
      tm: [v.tm_helices?.toString(), v.tm_predictor],
      lysine: [v.retinal_lysine ? `K${v.retinal_lysine_position ?? ""}` : null,
        v.retinal_lysine == null ? null : v.domain_model === "PF18761" ? "PF18761 site" : "BR K216"],
      motif: [v.helixC_motif, v.helixC_motif ? "BR 85/89/96" : null],
      clade: [v.clade_id ?? (v.classification === "unassigned" ? "Unassigned" : null),
        [v.subclade_id?.replace(v.clade_id ?? "", ""), v.clade_lwr == null ? (tip ? "Reference tip" : null) : `LWR ${v.clade_lwr.toFixed(3)}`].filter(Boolean).join(" · ")],
      hint: [v.function_hint ? functionLabel(v.function_hint) : null, v.hint_reference ? `via ${v.hint_reference}` : null],
      nearest: [bestHit ? `${hits.length} ${hits.length === 1 ? "record" : "records"}` : null,
        bestHit ? `best ${percent(bestHit.identity)}` : null],
    }} />
    <SequenceFeatures v={v} />
    <QueryPlacement verdict={v} release={file.dataset_release} />
    <QueryAlignment resource={alignment} verdict={v} hasAlignment={hasAlignment} alignmentNote={file.alignment_note} searched={searched} />
    {hits.length ? <section aria-labelledby="query-nearest" className="space-y-3">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 id="query-nearest" className="text-lg">Nearest records</h3>
        <p className="text-sm text-ink-2">{expanded ? hits.length : Math.min(hits.length, 5)} of {hits.length} shown</p>
      </div>
      <NearestTable hits={expanded ? hits : hits.slice(0, 5)} id={id} label={`Nearest records for ${v.query}`} />
      {hits.length > 5 ? <button type="button" className={BUTTON} aria-expanded={expanded}
        onClick={() => setExpanded(!expanded)}>{expanded ? "Show first 5" : `Show all ${hits.length}`}</button> : null}
    </section> : null}
  </article>;
}
