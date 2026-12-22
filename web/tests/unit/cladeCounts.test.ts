/**
 * PR-4a: formal assignments vs EPA-ng placements on clade pages (cladeCounts) and the MR_CLD5_010
 * E1 note. Values come from clades.json; the expected numbers were recomputed from the v2.2.0 core
 * tables (clade_assignment, one row per record) with SQL independent of the exporter (see also
 * tests/test_web_pr4a.py). v1.7.0 counted source entries; the differences are the record unit.
 */
import { describe, expect, it } from "vitest";
import type { CladeLevel1, Subclade } from "../../src/data/types";
import { cladeCounts } from "../../src/features/tree/cladeCounts";
import { clades, rows } from "./helpers";

const l1 = (id: string) => clades().level1.find((c) => c.clade_id === id) as CladeLevel1;
const sub = (id: string) => clades().subclades.find((c) => c.clade_id === id) as Subclade;

describe("cladeCounts: formal assignments are not placement counts", () => {
  it("backbone groups have their own clade call: 104 placements, all formal assignments", () => {
    const b = ["MR_CLD5_B01", "MR_CLD5_B02"].map((id) => cladeCounts(l1(id)));
    expect(b.map((m) => m.callField)).toEqual(["clade_call", "clade_call"]);
    expect(b.map((m) => [m.formalTips, m.formalPlacements, m.formalTotal, m.placementsTotal])).toEqual([[4, 18, 22, 18], [4, 86, 90, 86]]);
    for (const id of ["MR_CLD5_B01", "MR_CLD5_B02"]) expect(l1(id).placement_only_records).toEqual([]);
  });

  it("MR_CLD5_009 (level 1): 877 formal = 48 tips + 829; 458 long-pendant placements are the tentative records", () => {
    const c = l1("MR_CLD5_009");
    const m = cladeCounts(c);
    expect(m.callField).toBe("clade_call");
    expect([m.formalTips, m.formalPlacements, m.formalTotal]).toEqual([48, 829, 877]);
    expect(m.placementRows.find((r) => r.call === "assigned")).toMatchObject({ ok: 829, longPendant: 458 });
    expect(m.assignedCallFailingQc).toBe(458);
    expect(m.failingQcMeaning).toBe("tentative_level1");
    expect(m.formalTotal).toBe(c.n_records_confident);
    expect(c.placement_only_records).toBeNull();
  });

  it("MR_CLD5_009.02 (subclade): 300 formal, not the 439 placements with subclade call assigned", () => {
    const s = sub("MR_CLD5_009.02");
    const m = cladeCounts(s);
    expect(m.callField).toBe("subclade_call");
    expect([m.formalTips, m.formalPlacements, m.formalTotal]).toEqual([22, 278, 300]);
    expect(m.placementRows.find((r) => r.call === "assigned")).toMatchObject({ ok: 278, longPendant: 161, total: 439 });
    expect(m.failingQcMeaning).toBe("placement_only");
    expect(m.formalTotal).toBe(s.n_records_assigned);
  });

  it("every group: formal total = tips + placements; formal placements = assigned & QC ok; level-1 failing = tentative", () => {
    for (const c of [...clades().level1, ...clades().subclades]) {
      const m = cladeCounts(c);
      expect(m.formalTotal, c.clade_id).toBe(m.formalTips + m.formalPlacements);
      expect(m.formalPlacements, c.clade_id).toBe(c.placement_counts.by_call_and_qc.assigned?.ok ?? 0);
      // formal tips are records whose representative source entry is a tip; tips in the corpus are source entries
      expect(m.formalTips, c.clade_id).toBeLessThanOrEqual(c.n_reference_tips_in_corpus);
      if (c.level === 1) {
        expect(m.formalTotal, c.clade_id).toBe((c as CladeLevel1).n_records_confident);
        expect(m.assignedCallFailingQc, c.clade_id).toBe((c as CladeLevel1).n_records_tentative);
      } else {
        expect(m.formalTotal, c.clade_id).toBe(c.n_records_assigned);
      }
    }
  });
});

describe("MR_CLD5_010 E1 note", () => {
  // E1 records per level-1 clade, recomputed from the records index (representative entries carry the record call)
  const e1Records = (id: string) => rows().filter((r) => r.is_mrdb_representative && r.clade_id === id && r.evidence_level === "E1");

  it("10 E1 records, 9 counted; the excluded one is engineered A0A8X6EH36; the consensus uses the 9 counted records", () => {
    const c = l1("MR_CLD5_010");
    expect(c.e1_anchors.length).toBe(10);
    expect(c.e1_anchors.map((e) => e.mrdb_acc).sort()).toEqual(e1Records("MR_CLD5_010").map((r) => r.mrdb_acc).sort());
    expect(c.e1_anchors.filter((e) => e.counts_eligible).length).toBe(9);
    expect(c.function_consensus.n_E1).toBe(9);
    expect(cladeCounts(c).e1Excluded).toEqual([{ source_acc: "A0A8X6EH36", mrdb_acc: "MRDB003178", is_engineered: true }]);
  });

  it("MR_CLD5_B01: 6 E1 records, 5 counted; the excluded one is the engineered MrHR T74D (v2.2.0)", () => {
    const c = l1("MR_CLD5_B01");
    expect(c.e1_anchors.length).toBe(6);
    expect(c.function_consensus.n_E1).toBe(5);
    expect(cladeCounts(c).e1Excluded).toEqual([{ source_acc: "A0A7M4DUE4", mrdb_acc: "MRDB002882", is_engineered: true }]);
  });

  it("no other group has an excluded E1 record; the consensus counts the same records", () => {
    for (const c of clades().level1.filter((x) => x.clade_id !== "MR_CLD5_010" && x.clade_id !== "MR_CLD5_B01")) {
      expect(cladeCounts(c).e1Excluded, c.clade_id).toEqual([]);
      expect(c.e1_anchors.length, c.clade_id).toBe(e1Records(c.clade_id).length);
      expect(c.function_consensus.n_E1, c.clade_id).toBe(c.e1_anchors.length);
    }
  });
});
