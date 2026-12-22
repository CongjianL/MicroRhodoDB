import { describe, expect, it } from "vitest";
import type { Publications } from "../../src/data/types";
import { conflictRows, explorerRows, pubMap, recordPubMap } from "../../src/lib/evidence";
import { mv } from "../../src/lib/summary";
import { json, rows, summary } from "./helpers";

const none = { level: "", basis: "", group: "", conflict: false, eng: false };

describe("Evidence explorer counts records, like the cards and the crosstab (ADR 0005)", () => {
  it("E1 x experimental:this_protein gives the crosstab cell (117)", () => {
    const x = summary().crosstabs.find((c) => c.id === "evidence_by_basis_category_counted")!;
    const cell = x.cells.find((c) => c.row === "experimental:this_protein" && c.col === "E1")!;
    const list = explorerRows(rows(), { ...none, level: "E1", basis: "experimental:this_protein" });
    expect(list.length).toBe(117);
    expect(cell.value).toBe(117);
    expect(new Set(list.map((r) => r.mrdb_acc)).size).toBe(117);
  });

  it("no filter gives the 5,292 counted records; engineered included gives 5,299", () => {
    expect(explorerRows(rows(), none).length).toBe(5292);
    expect(explorerRows(rows(), none).length).toBe(mv(summary(), "records_counted"));
    expect(explorerRows(rows(), { ...none, eng: true }).length).toBe(5299);
    expect(explorerRows(rows(), { ...none, level: "E1", eng: true }).length).toBe(120);
  });

  it("the conflict list has 490 records, as summary.json call_conflict", () => {
    expect(conflictRows(rows()).length).toBe(490);
    expect(conflictRows(rows()).length).toBe(mv(summary(), "call_conflict"));
  });

  it("publications of a record include those of its assayed non-representative source entries", () => {
    const refs = recordPubMap(rows(), pubMap(json<Publications>("publications.json")));
    // The representatives H2F487 and A0A0C9NB29 have no links; the assayed siblings I0YUS5 and A0A411LJN5 do.
    for (const [acc, representative, assayed] of [["MRDB001659", "H2F487", "I0YUS5"], ["MRDB001838", "A0A0C9NB29", "A0A411LJN5"]]) {
      const rep = rows().find((r) => r.mrdb_acc === acc && r.is_mrdb_representative)!;
      expect([rep.source_acc, rep.e1_representative]).toEqual([representative, assayed]);
      expect(pubMap(json<Publications>("publications.json")).get(representative)).toBeUndefined();
      expect(refs.get(acc)?.length ?? 0).toBeGreaterThan(0);
    }
  });
});
