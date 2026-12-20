import { useMemo, useState } from "react";
import { href } from "../../app/routes";
import type { IdenticalRecord, PlacementBranch, Verdict } from "../../data/identifyTypes";
import { downloadText } from "../../features/entry/ui";
import {
  ancestors, buildColorScheme, isDescendant, level1Mrcas, placementTargets, scopeScheme, subcladeMrcas, tipInfo,
  NEAREST_TIP_COLOR, QUERY_MARKER_COLOR, type LayoutOpts, type XTree,
} from "../../features/tree/explorerModel";
import { TREE_ID } from "../../data/release";
import { phyloQueryString } from "../../features/tree/phyloQuery";
import { exportSvg } from "../../features/tree/svgExport";
import { TreeCanvas } from "../../features/tree/TreeCanvas";
import { useExplorerData } from "../../features/tree/useExplorer";
import { ErrorState } from "../States";
import { BUTTON, CladeLink, RecordLink } from "./ResultUi";

type Props = { verdict: Verdict; tip?: IdenticalRecord; branches: readonly PlacementBranch[] };

export default function PlacementTree(props: Props) {
  const resource = useExplorerData();
  if (resource.state === "loading") return <p role="status" className="text-sm text-ink-2">Loading reference tree…</p>;
  if (resource.state === "error") return <>
    <ErrorState error={resource.error} retry={resource.retry} what="the reference tree" />
    <BranchList branches={props.branches} />
  </>;
  return <PlacementView {...props} tree={resource.data.tree} />;
}

function BranchList({ branches }: { branches: readonly PlacementBranch[] }) {
  return branches.length ? <ul className="sr-only" id="query-branch-list" aria-label="Placement branches">
    {branches.map((branch, i) => <li key={branch.edge}>
      {i === 0 ? "Best branch " : "Branch "}{branch.edge} · LWR {branch.lwr.toFixed(3)} · pendant length {branch.pendant_length.toFixed(3)}
    </li>)}
  </ul> : null;
}

const NO_GROUPS = new Set<string>();
const SUPPORT = { show: false, sh: 0, uf: 0 };
const NO_PLACEMENTS: number[] = [];
const COLLAPSED = new Set<number>();
const NEIGHBOURHOOD_SIZE = 15;
const noHover = () => {};

function PlacementView({ tree, verdict, tip, branches }: Props & { tree: XTree }) {
  const [selected, select] = useState<number | null>(null);
  const clade = verdict.clade_id;
  const tipPre = tip ? tree.tipPre.get(tip.source_acc) ?? null : null;
  // The two rooted halves of the root split represent one unrooted branch in the placement.
  const markers = branches.flatMap((branch, i) => placementTargets(tree, branch.edge).slice(0, 1).map((pre) => ({
    pre, edge: branch.edge, label: verdict.query, lwr: branch.lwr, best: i === 0,
  })));
  const prop = useMemo(() => buildColorScheme(tree, "subclade"), [tree]);
  const subclades = subcladeMrcas(tree);
  const tipSubclade = tip?.subclade_id ? subclades.get(tip.subclade_id) : undefined;
  const cladeRoot = tipSubclade ?? (clade ? level1Mrcas(tree).get(clade) ?? subclades.get(clade) : undefined);
  const neighbourhood = tipPre !== null && cladeRoot === undefined;
  const count = Math.min(NEIGHBOURHOOD_SIZE, tree.leafOrder.length);
  const start = neighbourhood ? Math.max(0, Math.min(tree.nodes[tipPre].first - Math.floor(count / 2), tree.leafOrder.length - count)) : 0;
  const tipRange = neighbourhood ? [start, start + count - 1] as const : undefined;
  const required = [...markers.map((marker) => tree.nodes[marker.pre].parent),
    ...(tipRange ? tipRange.map((i) => tree.leafOrder[i]) : tipPre === null ? [] : [tipPre])];
  const anchor = cladeRoot ?? required[0] ?? 0;
  const rootPre = [anchor, ...ancestors(tree, anchor)]
    .find((pre) => !tree.nodes[pre].isTip && required.every((target) => isDescendant(tree, target, pre))) ?? 0;
  const opts: LayoutOpts = { layout: "rect", branch: "prop", rootPre, collapsed: COLLAPSED, tipRange };
  const scheme = scopeScheme(tree, prop, rootPre, tipRange);
  const accessions = new Set(verdict.nearest_records?.map((record) => record.mrdb_acc));
  const nearestTips = new Set(Object.values(tree.ex.tips)
    .filter((record) => record.mrdb_acc && accessions.has(record.mrdb_acc)
      && (tipRange ? tree.nodes[record.pre].first >= tipRange[0] && tree.nodes[record.pre].first <= tipRange[1]
        : isDescendant(tree, record.pre, rootPre)))
    .map((record) => record.pre));
  const best = branches[0];
  const link = href.phylogeny(phyloQueryString({
    node: rootPre, color: "subclade", tip: tip?.source_acc,
    edge: best?.edge, label: best ? verdict.query : null,
  }));
  const tipCount = tipRange ? count : tree.nodes[rootPre].nTips;
  const group = rootPre === cladeRoot ? (tipSubclade !== undefined ? tip?.subclade_id : clade) : null;
  const title = `${verdict.query} · ${TREE_ID} reference tree`;
  const summary = best ? `Best branch ${best.edge} · LWR ${best.lwr.toFixed(3)} · pendant length ${best.pendant_length.toFixed(3)}`
    : `Identical to reference-tree tip ${tip?.source_acc}; not placed`;

  if (!markers.length && tipPre === null) return <>
    <p className="text-sm text-ink-2">The reported branch or tip could not be found in this reference tree.</p>
    <BranchList branches={branches} />
  </>;

  return <>
    <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
      <p className="text-ink-2">{TREE_ID} · {group ? `${group} · ` : ""}{tipCount} tips{best ? " · EPA-ng" : ""}</p>
      <div className="flex flex-wrap gap-2">
        <a className={BUTTON} href={link}>Open in Phylogeny</a>
        <button type="button" className={BUTTON} onClick={() => downloadText("query-placement.svg", exportSvg(tree, {
          opts, scheme, cladeScheme: prop, failingGroups: NO_GROUPS, support: SUPPORT, tip: tipPre,
          placement: NO_PLACEMENTS, queryMarkers: markers, nearestTips, title, provenance: [summary],
        }).svg, "image/svg+xml")}>Download SVG</button>
      </div>
    </div>
    <p className="text-sm" id="query-tree-caption">
      {best ? <>
        {clade ? <>Placed in <CladeLink clade={clade} subclade={verdict.subclade_id} /> with LWR </> : "Best branch LWR "}
        <strong>{best.lwr.toFixed(3)}</strong> on {best.edge}
        {markers.filter((marker) => marker.best).map(({ pre }) => {
          const node = tree.nodes[pre];
          const record = tipInfo(tree, pre);
          const group = tree.info.get(pre)?.subclade_mrca[0] ?? tree.info.get(pre)?.clade_mrca[0];
          return <span key={pre}>{" · branch to "}{node.isTip
            ? <>{node.name}{record?.mrdb_acc ? <> (<RecordLink accession={record.mrdb_acc} />)</> : null}</>
            : group ?? `a clade of ${node.nTips} tips`}</span>;
        })}
        {" · pendant length "}{best.pendant_length.toFixed(3)}.
      </> : <>{summary}{tip ? <> (<RecordLink accession={tip.mrdb_acc} />)</> : null}.</>}
    </p>
    <div className="max-h-[36rem] overflow-auto rounded-md" tabIndex={0} role="region" aria-label="Reference subtree scroll area">
      <TreeCanvas tree={tree} opts={opts} scheme={prop} cladeScheme={prop} failingGroups={NO_GROUPS}
        support={SUPPORT} selected={selected} tip={tipPre} placement={NO_PLACEMENTS} queryMarkers={markers}
        nearestTips={nearestTips} cladeSpan={null} focus={null} height={Math.max(250, tipCount * 13 + 28)}
        fullTipLabels onSelect={select} onHover={noHover} label={title}
        describedBy={branches.length ? "query-tree-caption query-branch-list" : "query-tree-caption"}
        testId="query-tree" />
    </div>
    <BranchList branches={branches} />
    <ul aria-label="Subclade colours" className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2">
      {scheme.entries.map(({ key, label, color }) => <li key={key} className="flex items-center gap-1.5">
        <span aria-hidden="true" className="inline-block size-3 rounded-sm border border-line" style={{ background: color }} />{label}
      </li>)}
    </ul>
    {markers.length || nearestTips.size ? <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2">
      {markers.length ? <span><span aria-hidden="true" style={{ color: QUERY_MARKER_COLOR }}>● </span> Query placement</span> : null}
      {nearestTips.size ? <span><strong style={{ color: NEAREST_TIP_COLOR }}>Bold blue</strong> · nearest record on the tree</span> : null}
    </div> : null}
  </>;
}
