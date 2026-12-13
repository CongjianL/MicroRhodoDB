import { useMemo, useState } from "react";
import { href } from "../../app/routes";
import type { IdenticalRecord, PlacementBranch, Verdict } from "../../data/identifyTypes";
import { downloadText } from "../../features/entry/ui";
import {
  ancestors, buildColorScheme, isDescendant, level1Mrcas, placementTargets, scopeScheme, subcladeMrcas, tipInfo,
  NEAREST_TIP_COLOR, QUERY_MARKER_COLOR, type LayoutOpts, type XTree,
} from "../../features/tree/explorerModel";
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
const noHover = () => {};

function PlacementView({ tree, verdict, tip, branches }: Props & { tree: XTree }) {
  const [selected, select] = useState<number | null>(null);
  const clade = verdict.clade_id;
  const tipPre = tip ? tree.tipPre.get(tip.source_acc) ?? null : null;
  const markers = branches.flatMap((branch, i) => placementTargets(tree, branch.edge).map((pre) => ({
    pre, edge: branch.edge, label: verdict.query, lwr: branch.lwr, best: i === 0,
  })));
  const prop = useMemo(() => buildColorScheme(tree, "subclade"), [tree]);
  const cladeRoot = clade ? level1Mrcas(tree).get(clade) ?? subcladeMrcas(tree).get(clade) : undefined;
  const required = [...markers.map((marker) => tree.nodes[marker.pre].parent), ...(tipPre === null ? [] : [tipPre])];
  const anchor = cladeRoot ?? required[0] ?? 0;
  const rootPre = [anchor, ...ancestors(tree, anchor)]
    .find((pre) => !tree.nodes[pre].isTip && required.every((target) => isDescendant(tree, target, pre))) ?? 0;
  const opts: LayoutOpts = { layout: "rect", branch: "prop", rootPre, collapsed: COLLAPSED };
  const scheme = scopeScheme(tree, prop, rootPre);
  const accessions = new Set(verdict.nearest_records?.map((record) => record.mrdb_acc));
  const nearestTips = new Set(Object.values(tree.ex.tips)
    .filter((record) => record.mrdb_acc && accessions.has(record.mrdb_acc) && isDescendant(tree, record.pre, rootPre))
    .map((record) => record.pre));
  const best = branches[0];
  const link = href.phylogeny(phyloQueryString({
    node: rootPre, color: "subclade", tip: tip?.source_acc,
    edge: best?.edge, label: best ? verdict.query : null,
  }));
  const tipCount = tree.nodes[rootPre].nTips;
  const title = `${verdict.query} · MR_RT_003 reference tree`;
  const summary = best ? `Best branch ${best.edge} · LWR ${best.lwr.toFixed(3)} · pendant length ${best.pendant_length.toFixed(3)}`
    : `Identical reference-tree tip ${tip?.source_acc}`;

  if (!markers.length && tipPre === null) return <>
    <p className="text-sm text-ink-2">The reported branch or tip could not be found in this reference tree.</p>
    <BranchList branches={branches} />
  </>;

  return <>
    <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
      <p className="text-ink-2">MR_RT_003 · {rootPre === cladeRoot && clade ? `${clade} · ` : ""}{tipCount} tips{best ? " · EPA-ng" : ""}</p>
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
        {markers.filter((marker) => marker.best).map(({ pre }, i) => {
          const node = tree.nodes[pre];
          const record = tipInfo(tree, pre);
          const group = tree.info.get(pre)?.subclade_mrca[0] ?? tree.info.get(pre)?.clade_mrca[0];
          return <span key={pre}>{i === 0 ? " · branch to " : " and "}{node.isTip
            ? <>{node.name}{record?.mrdb_acc ? <> (<RecordLink accession={record.mrdb_acc} />)</> : null}</>
            : group ?? `a clade of ${node.nTips} tips`}</span>;
        })}
        {" · pendant length "}{best.pendant_length.toFixed(3)}.
      </> : <>Identical to reference-tree tip {tip?.source_acc} {tip ? <>(<RecordLink accession={tip.mrdb_acc} />)</> : null}.</>}
    </p>
    <div className="max-h-[36rem] overflow-auto rounded-md" tabIndex={0} role="region" aria-label="Reference subtree scroll area">
      <TreeCanvas tree={tree} opts={opts} scheme={prop} cladeScheme={prop} failingGroups={NO_GROUPS}
        support={SUPPORT} selected={selected} tip={tipPre} placement={NO_PLACEMENTS} queryMarkers={markers}
        nearestTips={nearestTips} cladeSpan={null} focus={null} height={Math.min(900, Math.max(250, tipCount * 13 + 28))}
        allowVerticalScroll onSelect={select} onHover={noHover} label={title}
        describedBy={branches.length ? "query-tree-caption query-branch-list" : "query-tree-caption"}
        testId="query-tree" />
    </div>
    <BranchList branches={branches} />
    {markers.length || nearestTips.size ? <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2">
      {markers.length ? <span><span aria-hidden="true" style={{ color: QUERY_MARKER_COLOR }}>● </span> Query placement</span> : null}
      {nearestTips.size ? <span><strong style={{ color: NEAREST_TIP_COLOR }}>Bold blue</strong> · nearest record on the tree</span> : null}
    </div> : null}
  </>;
}
