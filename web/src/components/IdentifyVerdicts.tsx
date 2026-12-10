/** Provenance and verdict table for a completed identification job. */
import { Fragment, useState } from "react";
import { referenceSetLabel } from "../data/downloadCatalog";
import { href } from "../app/routes";
import type { HintNote, NearestRecord, PlacementFlag, Verdict, VerdictFile } from "../data/identifyTypes";
import { Callout } from "./common";
import { TableRegion } from "./Paged";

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
      <TableRegion label="Verdicts" testId="identify-table">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Query</th>
              <th scope="col">Detection</th>
              <th scope="col">Clade</th>
              <th scope="col">Function hint</th>
              <th scope="col">Identical release records</th>
            </tr>
          </thead>
          <tbody>{file.verdicts.map((v) => <Fragment key={v.query}>
            <Row v={v} />
            {file.nearest_search && v.nearest_records ? <tr><td colSpan={5}>
              <NearestList records={v.nearest_records} query={v.query} />
            </td></tr> : null}
          </Fragment>)}</tbody>
        </table>
      </TableRegion>
    </>
  );
}

function Row({ v }: { v: Verdict }) {
  return (
    <tr data-testid="identify-row">
      <th scope="row" className="!static !bg-transparent font-mono text-xs">{v.query}</th>
      <td>
        {DETECTION[v.detection]}
        <span className="block text-xs text-ink-2">score {v.membership_score.toFixed(4)}{v.meets_member_score ? " (≥ 0.86)" : ""}</span>
        {v.novel_family_hit ? <span className="block text-xs text-ink-2">family HMM: {v.novel_family_hit}</span> : null}
      </td>
      <td>
        {v.clade_id ? <a href={href.clade(v.clade_id)}>{v.clade_id}</a> : v.classification === "not_classified" ? "not classified" : "unassigned"}
        {v.subclade_id ? <span className="block text-xs">{v.subclade_id}</span> : null}
        {v.placement_flag ? <span className="block text-xs text-ink-2">{PLACEMENT_FLAG[v.placement_flag]}</span> : null}
      </td>
      <td>
        {v.function_hint ?? "—"}
        {v.hint_reference ? (
          <span className="block text-xs">nearest E1 <a href={href.record(v.hint_reference)}>{v.hint_reference}</a>
            {v.hint_identity !== null ? ` at ${(v.hint_identity * 100).toFixed(1)}% identity` : ""}</span>
        ) : null}
        {v.hint_note ? <span className="block text-xs text-ink-2">{HINT_NOTE[v.hint_note]}</span> : null}
        {v.helixC_motif ? <span className="block text-xs text-ink-2">helix-C motif {v.helixC_motif}{v.motif_class ? ` (${v.motif_class})` : ""}</span> : null}
      </td>
      <td>
        {v.identical_records.length === 0 ? "—" : v.identical_records.map((r) => (
          <span key={r.source_acc} className="block text-xs">
            <a href={href.record(r.mrdb_acc)}>{r.mrdb_acc}</a> {r.source_acc}: {r.membership_status}, {r.evidence_level}
            {r.func_class ? ` ${r.func_class}` : ""}
          </span>
        ))}
      </td>
    </tr>
  );
}

function NearestList({ records, query }: { records: NearestRecord[]; query: string }) {
  const [expanded, setExpanded] = useState(false);
  return <section aria-label={`Nearest records for ${query}`} className="space-y-1 py-1 text-sm">
    <h3 className="font-medium">Nearest records</h3>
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
