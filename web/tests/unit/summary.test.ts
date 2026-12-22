/**
 * Home-page statistics and links: every number shown on Home comes from summary.json / clades.json,
 * and every Home link into Browse opens a selection whose size equals the number displayed.
 */
import { describe, expect, it } from "vitest";
import { applyFilters, parseBrowse } from "../../src/lib/browse";
import { drilldownQuery } from "../../src/lib/drilldown";
import { caveatMap, distribution, failingClades, metric, mv, searchesText, supportBySearch, thresholdText } from "../../src/lib/summary";
import { clades, rows, summary } from "./helpers";

const count = (q: string) => applyFilters(rows(), parseBrowse(new URLSearchParams(q)).state).length;

describe("frozen v2.2.0 headline numbers (records = unique sequences; v1.7.0 counted source entries)", () => {
  const S = summary();
  it("records, counted records, source entries, MRDB accessions, tree tips, clades", () => {
    expect(mv(S, "records_total")).toBe(5299);
    expect(mv(S, "records_counted")).toBe(5292);
    expect(mv(S, "source_entries")).toBe(5466);
    expect(mv(S, "source_entries_counted")).toBe(5459);
    expect(mv(S, "mrdb_accessions")).toBe(5299);
    expect(mv(S, "tree_tips")).toBe(471);
    expect(mv(S, "level1_clades")).toBe(18);
    expect(mv(S, "backbone_groups")).toBe(2);
    expect(mv(S, "e1_counted")).toBe(117);
  });
  it("every metric with a denominator states it", () => {
    for (const m of S.metrics) if (m.denominator) expect(m.denominator.value).toBeGreaterThan(0);
  });
});

describe("Home links open selections of the displayed size", () => {
  const S = summary();
  // Home builds its links with drilldownQuery (src/lib/drilldown.ts), which adds unique=1: one row per record.
  const drill = (id: string, f: Parameters<typeof drilldownQuery>[1]) => count(drilldownQuery(id, f)!);
  it("stat cards", () => {
    expect(drill(metric(S, "records_total").denominator!.id, {})).toBe(mv(S, "records_total"));
    expect(drill(metric(S, "typeI_members").denominator!.id, { group: "member" })).toBe(mv(S, "typeI_members"));
    expect(drill(metric(S, "e1_counted").denominator!.id, { evidence: "E1" })).toBe(mv(S, "e1_counted"));
    expect(count("group=all&evidence=E1&unique=1")).toBe(117);
    expect(count("group=all&evidence=E1")).toBe(144); // the source entries of those records
  });
  it("function links (counted records: engineered hidden)", () => {
    for (const it of distribution(S, "func_class_counted").items) expect(count(`group=all&func=${it.key}&unique=1`)).toBe(it.value);
  });
  it("clade legend: confident records, and confident + tentative with tent=1", () => {
    // the same queries as src/features/tree/CladeLegend.tsx
    for (const c of clades().level1) {
      expect(count(`group=all&clade=${c.clade_id}&unique=1&eng=1`), c.clade_id).toBe(c.n_records_confident);
      expect(count(`group=all&clade=${c.clade_id}&tent=1&unique=1&eng=1`), c.clade_id).toBe(c.n_records_confident + c.n_records_tentative);
    }
  });
});

describe("phylogenetic-uncertainty disclosure", () => {
  const C = clades();
  it("every clade passes the rule in at least two of the three searches; six groups pass in two only", () => {
    expect(failingClades(C)).toEqual([]);
    expect(caveatMap(C).size).toBe(0);
    const passes = (sh: number | null, uf: number | null) => sh !== null && uf !== null && sh >= 80 && uf >= 95;
    for (const c of [...C.level1, ...C.subclades]) {
      const a = c.support_audit;
      expect(a.searches_passed, c.clade_id).toBe(a.sh_alrt_searches.filter((sh, i) => passes(sh, a.ufboot_searches[i])).length);
      expect(a.meets_clade_rule, c.clade_id).toBe(a.searches_passed >= 2);
    }
    expect(C.level1.filter((c) => c.support_audit.searches_passed === 2).map((c) => c.clade_id)).toEqual(
      ["MR_CLD5_005", "MR_CLD5_012", "MR_CLD5_014", "MR_CLD5_017", "MR_CLD5_018", "MR_CLD5_B02"]);
  });
  it("support is written for each search, with a dash where a search lacks the branch", () => {
    const a = C.level1.find((c) => c.clade_id === "MR_CLD5_014")!.support_audit;
    expect(supportBySearch(a)).toBe("SH-aLRT 93.6, 93.7, \u2013 \u00b7 UFBoot 99, 97, \u2013");
    expect(searchesText(a)).toBe("2 of 3 searches");
    expect(thresholdText(C)).toBe("SH-aLRT \u2265 80 and UFBoot \u2265 95 in at least 2 of 3 tree searches");
  });
  it("a clade that did not meet the rule would be marked", () => {
    const broken = JSON.parse(JSON.stringify(C)) as typeof C;
    (broken.level1[0].support_audit as { meets_clade_rule: boolean }).meets_clade_rule = false;
    expect(failingClades(broken).map((c) => c.clade_id)).toEqual(["MR_CLD5_001"]);
    expect(caveatMap(broken).get("MR_CLD5_001")).toContain("does not meet the clade rule");
  });
});

describe("clades of the earlier reference tree", () => {
  const C = clades();
  const published = (id: string) => C.published.clades.find((c) => c.clade_id === id)!;
  it("name the clades that hold their records now", () => {
    expect(C.published.clades.length).toBe(49);
    expect(published("MR_CLD3_017").successors.map((s) => [s.clade_id, s.n_shared])).toEqual([["MR_CLD5_009", 870], ["MR_CLD5_007", 678]]);
    expect(published("MR_CLD3_B01").successors).toEqual([{ clade_id: "MR_CLD5_B02", n_shared: 90, frac_of_published: 1, frac_of_current: 1 }]);
    expect(published("MR_CLD3_B02").successors).toEqual([]);
    expect(published("MR_CLD3_009.01").successors.map((s) => [s.clade_id, s.n_shared])).toEqual([["MR_CLD5_B01", 22]]);
    expect(published("MR_CLD3_002.01").successors.map((s) => [s.clade_id, s.n_shared])).toEqual([["MR_CLD5_002.01", 28], ["MR_CLD5_002", 3]]);
  });
  it("never share an ID with a current clade", () => {
    const current = new Set([...C.level1, ...C.subclades].map((c) => c.clade_id));
    expect(C.published.clades.filter((c) => current.has(c.clade_id))).toEqual([]);
  });
});
