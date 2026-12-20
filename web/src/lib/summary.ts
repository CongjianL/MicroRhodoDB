/** Typed accessors for exporter-owned summary values (UI never hard-codes metric values). */
import type { CladeLevel1, Clades, Summary } from "../data/types";

export type Metric = Summary["metrics"][number];
export type Distribution = Summary["distributions"][number];

export function metric(s: Summary, id: string): Metric {
  const m = s.metrics.find((x) => x.id === id);
  if (!m) throw new Error(`summary.json: metric ${id} missing`);
  return m;
}

export const mv = (s: Summary, id: string) => metric(s, id).value;

export function distribution(s: Summary, id: string): Distribution {
  const d = s.distributions.find((x) => x.id === id);
  if (!d) throw new Error(`summary.json: distribution ${id} missing`);
  return d;
}

export function distCount(d: Distribution, key: string | null): number {
  return d.items.find((i) => i.key === key)?.value ?? 0;
}

type SupportAudit = CladeLevel1["support_audit"];

/** Level-1 groups that do not meet the clade rule of the release (none is expected; pages would mark them). */
export function failingClades(c: Clades) {
  return c.level1.filter((x) => !x.support_audit.meets_clade_rule);
}

const perSearch = (values: readonly (number | null)[]) => values.map((v) => (v === null ? "\u2013" : String(v))).join(", ");

/** Support of one clade in the tree searches run1, run2 and run3; a dash where a search does not have the branch. */
export const supportBySearch = (a: SupportAudit) =>
  `SH-aLRT ${perSearch(a.sh_alrt_searches)} \u00b7 UFBoot ${perSearch(a.ufboot_searches)}`;

export const searchesText = (a: SupportAudit) => `${a.searches_passed} of ${a.ufboot_searches.length} searches`;

export function thresholdText(c: Clades): string {
  const r = c.clade_rule.level1;
  return `SH-aLRT \u2265 ${r.min_sh_alrt} and UFBoot \u2265 ${r.min_ufboot} in at least ${c.clade_rule.min_searches} of ${c.clade_rule.n_searches} tree searches`;
}

/** Short caveat text keyed by clade id, used by badges and banners. */
export function caveatMap(c: Clades): Map<string, string> {
  return new Map(
    failingClades(c).map((x) => [
      x.clade_id,
      `${supportBySearch(x.support_audit)}; does not meet the clade rule (${thresholdText(c)})`,
    ]),
  );
}
