import { lazy, Suspense } from "react";
import type { Verdict } from "../../data/identifyTypes";
import { IDENTIFY_RELEASE, IDENTIFY_LABEL } from "../../data/release";
import { referenceTip } from "../../lib/identifyResults";

const PlacementTree = lazy(() => import("./PlacementTree"));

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
    {release !== IDENTIFY_RELEASE ? <p className="text-sm text-ink-2">This verdict uses v{release}. The reference tree is for {IDENTIFY_LABEL}.</p>
      : tip || branches?.length ? <Suspense fallback={<p role="status" className="text-sm text-ink-2">Loading reference tree…</p>}>
      <PlacementTree verdict={verdict} tip={tip} branches={branches ?? []} />
    </Suspense> : <p className="text-sm text-ink-2">{absent}</p>}
  </section>;
}
