import { useMemo, useState } from "react";
import { href } from "../../app/routes";
import { CladeBadge, FlagBadge } from "../../components/Badges";
import { ErrorState, LoadingSkeleton } from "../../components/States";
import { loadNewick, loadTips, useResource } from "../../data/loaders";
import type { Clades, MrdbEntry, SourceRecord, Tips, Vocabulary } from "../../data/types";
import { CLADE_STATE_LABEL } from "../../lib/format";
import { searchesText, supportBySearch, thresholdText } from "../../lib/summary";
import { phyloQueryString } from "../tree/phyloQuery";
import { OUTGROUP_KEY, TREE_RADIUS, TreePreview, buildTreeModel, type TreeHighlight } from "../tree/TreePreview";
import { Row, Section, fmtNum, na } from "./ui";

interface Placement {
  best_edge?: string | null;
  best_lwr?: number | null;
  best_pendant?: number | null;
  lwr_weighted_pendant?: number | null;
  n_credible95?: number | null;
  placement_qc?: string | null;
  clade_call?: string | null;
  clade_call_qc?: string | null;
  subclade_call?: string | null;
  subclade_id?: string | null;
  subclade_lwr?: number | null;
  model_tag?: string | null;
  track?: string | null;
  tree_id: string;
}

/**
 * Where the record sits on the reference tree (ADR 0005: one assignment per record).
 * recordTip is the reference tip that supplies the record assignment (no placement): the representative's own tip, or
 * that of another source entry, whose sequence is the same; ownTip is the selected source entry's own tip, which can differ (or exist while the record is placed).
 * otherTips are the source entries that are tips too: three records are in the tree twice.
 */
export function recordPosition(entry: MrdbEntry, src: SourceRecord) {
  const rep = entry.sources.find((s) => s.source_acc === entry.representative_source_acc) ?? src;
  const placed = !!src.phylogeny.placement;
  const tipSource = [rep, ...entry.sources].find((s) => s.phylogeny.is_reference_tip);
  const recordTip = !placed && tipSource ? tipSource.source_acc : null;
  const ownTip = src.phylogeny.is_reference_tip ? src.source_acc : null;
  const otherTips = entry.sources.filter((s) => s.phylogeny.is_reference_tip && s.source_acc !== recordTip && s.source_acc !== ownTip);
  return { rep, placed, recordTip, recordTipRole: recordTip ? tipSource!.phylogeny.tip_role : null, ownTip, otherTips };
}

/** Which tip / clade arc to highlight on the reference-tree preview: the record's position. */
export function treeHighlight(entry: MrdbEntry, src: SourceRecord, tips: Tips): TreeHighlight | null {
  const ph = src.phylogeny;
  const { recordTip } = recordPosition(entry, src);
  if (recordTip) {
    const t = tips.tips.find((x) => x.tip === recordTip);
    if (t) return { tip: t.tip, group: null, label: `reference tip ${t.tip}` };
  }
  if (ph.clade_state === "outgroup_placed") return { tip: null, group: OUTGROUP_KEY, label: "placed in the heliorhodopsin outgroup (arc only; not a tree leaf)" };
  const g = ph.clade_state === "tentative" ? ph.tentative_clade_id : ph.clade_id;
  if (g) return { tip: null, group: g, label: `${ph.clade_state === "tentative" ? "tentative placement near" : "placed in"} ${g} (clade arc only; not a tree leaf)` };
  return null;
}

/** Explorer deep link to the record's position: the representative's tip when it supplies the assignment, otherwise
 * the placement's best branch, otherwise the clade. */
export function explorerLink(entry: MrdbEntry, src: SourceRecord): string {
  const ph = src.phylogeny;
  const { recordTip } = recordPosition(entry, src);
  if (recordTip) return href.phylogeny(phyloQueryString({ tip: recordTip }));
  if (ph.placement) return href.phylogeny(phyloQueryString({ placement: entry.mrdb_acc, src: src.source_acc === entry.representative_source_acc ? null : src.source_acc }));
  const g = ph.clade_state === "tentative" ? ph.tentative_clade_id : ph.clade_id;
  return href.phylogeny(phyloQueryString(g ? { clade: g } : {}));
}

export function PhylogenySection({ entry, src, clades, vocab, caveats }: { entry: MrdbEntry; src: SourceRecord; clades: Clades; vocab: Vocabulary; caveats: Map<string, string> }) {
  const ph = src.phylogeny;
  const pl = ph.placement as Placement | null;
  const stateDef = new Map(vocab.clade_state.map((c) => [c.state, c.definition])).get(ph.clade_state);
  const cladeKey = ph.clade_state === "tentative" ? ph.tentative_clade_id : ph.clade_id;
  const clade = cladeKey ? clades.level1.find((c) => c.clade_id === cladeKey) : undefined;
  const [showTree, setShowTree] = useState(false);
  const explorerHref = explorerLink(entry, src);
  const { rep, recordTip, recordTipRole, ownTip, otherTips } = recordPosition(entry, src);
  const ownTipHref = ownTip ? href.phylogeny(phyloQueryString({ tip: ownTip })) : null;
  const multi = entry.sources.length > 1;

  return (
    <Section id="phylogeny" title="Phylogenetic placement" lead={<>Reference tree MR_RT_005 (471 tips). Clade scheme MR_CLD5. Open it in the <a href={explorerHref} data-testid="record-explorer-link">phylogeny explorer</a>.</>}>
      <div className="grid gap-6 xl:grid-cols-2">
        <div className="card p-4">
          <h3 className="text-base">Assignment of {entry.mrdb_acc}{multi ? " (the record)" : ""}</h3>
          <dl className="mt-2">
            <Row k="Placement state" testId="ph-state">
              {CLADE_STATE_LABEL[ph.clade_state]} <code className="text-xs text-ink-2">{ph.clade_state}</code>
              {stateDef ? <span className="mt-1 block text-sm text-ink-2">{stateDef}</span> : null}
            </Row>
            {ph.placement_qc_flag ? (
              <Row k="Placement QC flag" testId="ph-qc-flag">
                <code className="text-xs">{ph.placement_qc_flag}</code>
                <span className="mt-1 block text-sm text-ink-2">The membership status is Type-I, but the MR_RT_005 placement is in the heliorhodopsin outgroup. The flag annotates the disagreement; the placement and the membership status are unchanged.</span>
              </Row>
            ) : null}
            <Row k={ph.clade_state === "tentative" ? "Tentative clade" : "Clade"}>
              <CladeBadge state={ph.clade_state} cladeId={ph.clade_id} tentativeId={ph.tentative_clade_id} failing={caveats} />
              {ph.clade_state === "tentative" ? <span className="mt-1 block text-sm text-ink-2">Tentative: the placement is near this clade but does not meet the confident-assignment criteria. It is not a confident assignment.</span> : null}
            </Row>
            <Row k="Clade name">
              {na(ph.clade_state === "tentative" ? ph.tentative_clade_name : ph.clade_name)}
              {cladeKey ? <> <a href={href.clade(cladeKey)} className="whitespace-nowrap text-sm" data-testid="record-clade-link">Clade summary</a></> : null}
            </Row>
            <Row k="Subclade">{na(ph.subclade_id, "None")}</Row>
            <Row k="Clade source">{na(ph.clade_source)}{ph.clade_lwr !== null ? <span className="text-sm text-ink-2"> · clade LWR {fmtNum(ph.clade_lwr, 3)}</span> : null}</Row>
            <Row k="Assigned via" testId="ph-assigned-via">
              {pl ? <>EPA-ng placement of the record{multi ? <> (from its representative source entry <span className="font-mono">{rep.source_acc}</span>)</> : null}</>
                : recordTip ? <>Reference tip <a className="font-mono" href={href.phylogeny(phyloQueryString({ tip: recordTip }))} data-testid="record-tip-link">{recordTip}</a>{multi ? (recordTip === rep.source_acc ? " (the representative source entry)" : " (a source entry with the same sequence)") : ""}{recordTipRole ? <> <FlagBadge>{recordTipRole}</FlagBadge></> : null}</>
                : <span className="text-ink-2">No placement or reference tip recorded for this record</span>}
              {otherTips.map((s) => (
                <span key={s.source_acc} className="mt-1 block text-sm" data-testid="record-other-tip">Also a reference tip: <a className="font-mono" href={href.phylogeny(phyloQueryString({ tip: s.source_acc }))}>{s.source_acc}</a>{s.phylogeny.tip_role ? <> <FlagBadge>{s.phylogeny.tip_role}</FlagBadge></> : null}</span>
              ))}
            </Row>
            <Row k={multi ? `Is ${src.source_acc} a reference-tree tip?` : "Reference-tree tip"} testId="ph-tip">
              {ownTip ? <>Yes{src.phylogeny.tip_role ? <> <FlagBadge>{src.phylogeny.tip_role}</FlagBadge></> : null}
                {ownTipHref && ownTip !== recordTip ? <> · <a href={ownTipHref} data-testid="record-own-tip-link">view tip {ownTip}</a></> : null}
                {ownTip !== recordTip && multi ? <span className="mt-1 block text-sm text-ink-2">This source entry is a tip of the reference tree, but the record assignment comes from {pl ? `the placement of ${rep.source_acc}` : `reference tip ${recordTip ?? rep.source_acc}`}.</span> : null}</>
                : <>No{recordTip ? <span className="mt-1 block text-sm text-ink-2">{src.source_acc} is not a tip; the record takes its position from reference tip {recordTip}.</span>
                  : pl ? <span className="mt-1 block text-sm text-ink-2">The record was placed onto the fixed reference tree.</span> : null}</>}
            </Row>
            {clade ? (
              <Row k="Clade support" testId="ph-support">
                {supportBySearch(clade.support_audit)}{" "}
                <FlagBadge tone={clade.support_audit.meets_clade_rule ? "info" : "warn"}>passes in {searchesText(clade.support_audit)}</FlagBadge>
                <span className="mt-1 block text-xs text-ink-2">One value per tree search (run1, run2, run3). A clade needs {thresholdText(clades)}.</span>
              </Row>
            ) : null}
          </dl>
        </div>

        <div className="card p-4" data-testid="placement-table">
          <h3 className="text-base">Placement details</h3>
          {pl ? (
            <>
              <dl className="mt-2 text-sm">
                <Row k="Tree / model">{pl.tree_id}{pl.model_tag ? ` · ${pl.model_tag}` : ""}</Row>
                <Row k="Best edge">{na(pl.best_edge)}</Row>
                <Row k="Best LWR">{na(fmtNum(pl.best_lwr, 3))}</Row>
                <Row k="Edges in 95% credible set">{na(pl.n_credible95)} <span className="text-ink-2">(the set members are not exported)</span></Row>
                <Row k="Pendant length (best / LWR-weighted)">{na(fmtNum(pl.best_pendant, 4))} / {na(fmtNum(pl.lwr_weighted_pendant, 4))}</Row>
                <Row k="Placement QC">{na(pl.placement_qc)}</Row>
                <Row k="Clade call (QC)">{na(pl.clade_call)}{pl.clade_call_qc ? ` (${pl.clade_call_qc})` : ""}</Row>
                <Row k="Subclade call">{na(pl.subclade_call)}{pl.subclade_id ? ` · ${pl.subclade_id}` : ""}{pl.subclade_lwr !== null && pl.subclade_lwr !== undefined ? ` · LWR ${fmtNum(pl.subclade_lwr, 3)}` : ""}</Row>
                {pl.track ? <Row k="Track">{pl.track}</Row> : null}
              </dl>
              <p className="mt-2 text-xs text-ink-2">A placement is not a reconstructed tree leaf: the sequence was placed onto the fixed reference tree, which was not re-inferred. Values are shown as recorded in v2.1.0.</p>
              {entry.sources.length > 1 ? <p className="mt-1 text-xs text-ink-2" data-testid="placement-record-level">Clade assignment and placement are made once per record, from its representative source entry {entry.representative_source_acc}; every source entry of {entry.mrdb_acc} shows the same values.</p> : null}
            </>
          ) : (
            <p className="mt-2 text-sm text-ink-2" data-testid="placement-none">{recordTip
              ? `The record's ${multi ? "source entry " : ""}${recordTip} is a tip of the reference tree; no placement was needed.`
              : "No placement recorded for this record."}</p>
          )}
        </div>
      </div>

      <div className="card mt-4 p-4" data-testid="mini-tree">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-base">Position of {entry.mrdb_acc} on the reference tree</h3>
          <span className="flex flex-wrap gap-2">
            <a className="btn btn-secondary btn-sm" href={explorerHref} data-testid="mini-tree-explorer">View in reference tree</a>
            {ownTipHref && ownTip !== recordTip ? <a className="btn btn-secondary btn-sm" href={ownTipHref} data-testid="mini-tree-own-tip">View tip {ownTip}</a> : null}
            {!showTree ? <button type="button" className="btn btn-secondary btn-sm" onClick={() => setShowTree(true)} data-testid="mini-tree-show">Show on reference tree</button> : null}
          </span>
        </div>
        {showTree ? <MiniTree entry={entry} src={src} clades={clades} /> : <p className="mt-1 text-sm text-ink-2">Loads the 471-tip tree preview (about 15 KB compressed) on request.</p>}
      </div>
    </Section>
  );
}

function MiniTree({ entry, src, clades }: { entry: MrdbEntry; src: SourceRecord; clades: Clades }) {
  const res = useResource(() => Promise.all([loadNewick(), loadTips()]), []);
  const built = useMemo(() => {
    if (res.state !== "ready") return null;
    const [nwk, tips] = res.data;
    return { model: buildTreeModel(nwk, tips, TREE_RADIUS), hl: treeHighlight(entry, src, tips) };
  }, [res, entry, src]);
  if (res.state === "loading") return <LoadingSkeleton label="Loading reference tree" lines={3} />;
  if (res.state === "error") return <ErrorState error={res.error} retry={res.retry} what="the reference tree" />;
  if (!built) return null;
  return (
    <div className="mt-2 grid items-start gap-4 md:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
      <div className="mx-auto w-full max-w-[26rem]">
        <TreePreview model={built.model} clades={clades} highlight={built.hl ?? undefined} idPrefix="record-tree" />
      </div>
      <div className="text-sm">
        {built.hl ? (
          <p data-testid="mini-tree-caption">
            {built.hl.tip ? <>The marked circle is reference tip <span className="font-mono">{built.hl.tip}</span>.</> : <>The outlined ring segment is {built.hl.label}. The record itself is not drawn as a leaf.</>}
          </p>
        ) : (
          <p data-testid="mini-tree-caption">This record has no clade or reference-tip position to mark ({CLADE_STATE_LABEL[src.phylogeny.clade_state].toLowerCase()}).</p>
        )}
        <p className="mt-2 text-ink-2">Branch lengths to scale; ring segments are level-1 clades and backbone groups.</p>
      </div>
    </div>
  );
}
