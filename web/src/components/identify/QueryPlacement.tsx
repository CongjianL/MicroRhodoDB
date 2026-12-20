import { lazy, Suspense } from "react";
import type { Verdict } from "../../data/identifyTypes";
import { RELEASE_LABEL, TREE_ID, treeOfRelease } from "../../data/release";
import { referenceTip } from "../../lib/identifyResults";
import { CladeLink } from "./ResultUi";

const PlacementTree = lazy(() => import("./PlacementTree"));

/** Branch and tip positions hold for one tree only, so a placement on another tree is listed, never drawn on this one. */
function OtherTree({ verdict, release }: { verdict: Verdict; release: string }) {
  const tip = referenceTip(verdict);
  return <div className="space-y-2 text-sm" data-testid="placement-other-tree">
    <p className="text-ink-2">
      MicroRhodoDB v{release} uses reference tree {treeOfRelease(release)}. This website shows {TREE_ID}, the tree of {RELEASE_LABEL}, so
      the placement cannot be drawn here.{verdict.clade_id ? <> The page of <CladeLink clade={verdict.clade_id} /> lists the clades that replace it.</> : null}
    </p>
    {tip ? <p>Identical to reference-tree tip <span className="font-mono">{tip.source_acc}</span>; not placed.</p> : null}
    {verdict.placement_branches?.length ? <ul aria-label="Placement branches">
      {verdict.placement_branches.map((branch, i) => <li key={branch.edge}>
        {i === 0 ? "Best branch " : "Branch "}{branch.edge} of {treeOfRelease(release)} · LWR {branch.lwr.toFixed(3)} · pendant length {branch.pendant_length.toFixed(3)}
      </li>)}
    </ul> : null}
  </div>;
}

export function QueryPlacement({ verdict, release }: { verdict: Verdict; release: string }) {
  const tip = referenceTip(verdict);
  const branches = verdict.placement_branches;
  const absent = {
    heliorhodopsin: "Heliorhodopsin queries are outside Type-I placement.",
    rhodopsin_like_not_type_I: "Rhodopsin-like queries are outside Type-I placement.",
    not_a_rhodopsin: "The query has no rhodopsin domain for placement.",
    type_I_rhodopsin: verdict.placement_branches === undefined ? "This verdict file predates placement branch reporting."
      : "EPA-ng did not return a placement branch.",
  }[verdict.detection];
  return <section aria-labelledby="query-placement" className="card space-y-3 p-4">
    <h3 id="query-placement" className="text-lg">Placement on the reference tree</h3>
    {treeOfRelease(release) !== TREE_ID && (tip || branches?.length) ? <OtherTree verdict={verdict} release={release} />
      : tip || branches?.length ? <Suspense fallback={<p role="status" className="text-sm text-ink-2">Loading reference tree…</p>}>
      <PlacementTree verdict={verdict} tip={tip} branches={branches ?? []} />
    </Suspense> : <p className="text-sm text-ink-2">{absent}</p>}
  </section>;
}
