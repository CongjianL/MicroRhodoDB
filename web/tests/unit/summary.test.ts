/**
 * Home-page statistics and links: every number shown on Home comes from summary.json / clades.json,
 * and every Home link into Browse opens a selection whose size equals the number displayed.
 */
import { describe, expect, it } from "vitest";
import { applyFilters, parseBrowse } from "../../src/lib/browse";
import { drilldownQuery } from "../../src/lib/drilldown";
import { caveatMap, distribution, failingClades, metric, mv, thresholdText } from "../../src/lib/summary";
import { clades, rows, summary } from "./helpers";

const count = (q: string) => applyFilters(rows(), parseBrowse(new URLSearchParams(q)).state).length;

describe("frozen v2.0.0 headline numbers (records = unique sequences; v1.7.0 counted source entries)", () => {
  const S = summary();
  it("records, counted records, source entries, MRDB accessions, tree tips, clades", () => {
    expect(mv(S, "records_total")).toBe(5299);
    expect(mv(S, "records_counted")).toBe(5293);
    expect(mv(S, "source_entries")).toBe(5466);
    expect(mv(S, "source_entries_counted")).toBe(5460);
    expect(mv(S, "mrdb_accessions")).toBe(5299);
    expect(mv(S, "tree_tips")).toBe(472);
    expect(mv(S, "level1_clades")).toBe(17);
    expect(mv(S, "backbone_groups")).toBe(2);
    expect(mv(S, "e1_counted")).toBe(76);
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
    expect(count("group=all&evidence=E1&unique=1")).toBe(76);
    expect(count("group=all&evidence=E1")).toBe(97); // the source entries of those records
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
  it("only MR_CLD3_017 fails the corrected IQ-TREE run1 support thresholds", () => {
    const f = failingClades(C);
    expect(f.map((x) => x.clade_id)).toEqual(["MR_CLD3_017"]);
    expect(f[0].support_audit.iqtree_run1_sh_alrt).toBe(50.3);
    expect(f[0].support_audit.iqtree_run1_ufboot).toBe(72);
    expect(f[0].n_records_confident).toBe(1583); // v1.7.0: 1,646 source entries
    expect(f[0].n_records_tentative).toBe(560); // v1.7.0: 597 source entries
  });
  it("caveat text states the corrected values and thresholds", () => {
    expect(thresholdText(C)).toBe("SH-aLRT \u2265 80 and UFBoot \u2265 95");
    expect(caveatMap(C).get("MR_CLD3_017")).toBe(
      "legacy v1.6.0 assignment; corrected IQ-TREE run1 support SH-aLRT 50.3 / UFBoot 72 fails the thresholds (SH-aLRT \u2265 80 and UFBoot \u2265 95)",
    );
  });
  it("all other clades meet the thresholds with run1 support", () => {
    for (const c of C.level1) {
      if (c.clade_id === "MR_CLD3_017") continue;
      expect(c.support_audit.iqtree_run1_sh_alrt!).toBeGreaterThanOrEqual(80);
      expect(c.support_audit.iqtree_run1_ufboot!).toBeGreaterThanOrEqual(95);
    }
  });
});
