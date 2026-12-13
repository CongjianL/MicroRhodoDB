import { describe, expect, it } from "vitest";
import type { Verdict, VerdictFile } from "../../src/data/identifyTypes";
import {
  defaultStep, nearestParams, nearestWasSearched, overviewParams, readNearestState, readOverviewState, referenceTip,
  reproductionCommand, stepStates,
} from "../../src/lib/identifyResults";
import sample from "../fixtures/identify/verdicts_v1.7.0.json";

const file = sample as VerdictFile;
const [like, helio, placed, identical, negative] = file.verdicts;

describe("identification step states", () => {
  it("selects the first step that did not pass or Clade when all steps passed", () => {
    const passed = stepStates({ ...identical, tm_status: "predicted", tm_helices: 7 }, true);
    expect(defaultStep(passed)).toBe("clade");
    expect(defaultStep({ ...passed, tm: "warning", nearest: "not_run" })).toBe("tm");
    expect(defaultStep({ ...passed, nearest: "not_run" })).toBe("nearest");
    expect(defaultStep(stepStates(negative, true))).toBe("domain");
  });
  it("uses all four detections, with Type-I-only classification and PF01036-only motif and lysine", () => {
    expect(stepStates(identical, true)).toEqual({
      domain: "passed", tm: "not_run", lysine: "passed", motif: "passed", clade: "passed",
      hint: "passed", nearest: "passed",
    });
    expect(stepStates(helio, true)).toMatchObject({
      domain: "passed", lysine: "not_applicable", motif: "not_applicable", clade: "not_applicable",
      hint: "not_applicable", nearest: "passed",
    });
    expect(stepStates(like, true)).toMatchObject({
      domain: "passed", lysine: "passed", motif: "passed", clade: "not_applicable",
      hint: "not_applicable", nearest: "passed",
    });
    expect(stepStates(negative, true)).toEqual({
      domain: "failed", tm: "not_applicable", lysine: "not_applicable", motif: "not_applicable",
      clade: "not_applicable", hint: "not_applicable", nearest: "not_applicable",
    });
  });

  it("reports an inherited clade for the identical reference-tree tip", () => {
    expect(identical.clade_lwr).toBeNull();
    expect(referenceTip(identical)?.mrdb_acc).toBe("MRDB000001");
    expect(stepStates(identical, true).clade).toBe("passed");
    expect(referenceTip(placed)).toBeUndefined();
    expect(referenceTip({ ...identical, clade_lwr: undefined })?.mrdb_acc).toBe("MRDB000001");
  });

  it("warns for predicted counts other than seven, partial motifs and absent results from attempted steps", () => {
    const predicted: Verdict = { ...placed, tm_status: "predicted", tm_helices: 7 };
    expect(stepStates(predicted, true).tm).toBe("passed");
    for (const count of [0, 6, 8]) expect(stepStates({ ...predicted, tm_helices: count }, true).tm).toBe("warning");
    expect(stepStates({
      ...placed, classification: "unassigned", function_hint: null, retinal_lysine: false,
      helixC_motif: "D-D", nearest_records: [],
    }, true)).toMatchObject({ clade: "warning", hint: "warning", lysine: "failed", motif: "warning", nearest: "warning" });
  });

  it("distinguishes skipped steps, empty results and fields missing from old verdict files", () => {
    expect(stepStates({ ...placed, nearest_records: null }, false).nearest).toBe("not_run");
    expect(stepStates(negative, false).nearest).toBe("not_applicable");
    expect(stepStates({ ...placed, tm_status: undefined, retinal_lysine: undefined, domain_model: undefined, nearest_records: undefined }, undefined))
      .toMatchObject({ tm: "unavailable", lysine: "unavailable", domain: "unavailable", nearest: "unavailable" });
    expect(stepStates({ ...placed, tm_status: "predicted", tm_helices: null }, true).tm).toBe("unavailable");
    expect(stepStates({ ...placed, nearest_records: undefined }, false).nearest).toBe("not_run");
    expect(nearestWasSearched({ ...file, nearest_search: undefined })).toBe(true);
    expect(nearestWasSearched({ ...file, nearest_search: null, verdicts: [] })).toBe(false);
    expect(nearestWasSearched({ ...file, nearest_search: undefined, verdicts: [] })).toBeUndefined();
  });
});

describe("reproduction command", () => {
  it("includes the release, predictor and server limits even when the nearest settings are defaults", () => {
    expect(reproductionCommand({ ...file, tm_prediction: { mode: "tmbed", predictor: "TMbed 1.0.2", max_queries: 50, max_length: 1500 } }))
      .toBe("mrdb-identify queries.faa --release v1.7.0 --tm tmbed --tm-max 50 --tm-max-length 1500 -o verdicts.tsv --json verdicts.json");
  });

  it("uses explicit opt-outs and records all non-default nearest settings including a zero minimum", () => {
    const tm = { mode: "none", predictor: null, max_queries: null, max_length: null } as const;
    expect(reproductionCommand({ ...file, tm_prediction: tm, nearest_search: null, verdicts: [] })).toBe(
      "mrdb-identify queries.faa --release v1.7.0 --tm none --no-nearest -o verdicts.tsv --json verdicts.json",
    );
    expect(reproductionCommand({
      ...file, tm_prediction: tm,
      nearest_search: { ...file.nearest_search!, reference_set: "E2", max_nearest: 20, evalue: 0.02, min_identity: 0 },
    })).toBe("mrdb-identify queries.faa --release v1.7.0 --tm none --reference-set E2 --max-nearest 20 --evalue 0.02 --min-identity 0 -o verdicts.tsv --json verdicts.json");
  });

  it("reports when the settings cannot be reconstructed from legacy provenance", () => {
    expect(reproductionCommand(file)).toBeNull();
    expect(reproductionCommand({ ...file, verdicts: [], nearest_search: undefined }, { tm: false, nearest: false }))
      .toContain("--tm none --no-nearest");
  });
});

describe("result view URL state", () => {
  it("round-trips the overview and nearest filters and omits defaults", () => {
    const overview = "verdict=heliorhodopsin&q=a+b&clade=not_classified&hint=without&warnings=1&sort=score&dir=desc&page=10";
    const nearest = "query=500&hits=all&evidence=E2&identity=90.5&page=2";
    expect(overviewParams(readOverviewState(new URLSearchParams(overview))).toString()).toBe(overview);
    expect(nearestParams(readNearestState(new URLSearchParams(nearest), 500)).toString()).toBe(nearest);
    expect(overviewParams(readOverviewState(new URLSearchParams("page=1&hint=any&verdict=all"))).toString()).toBe("");
    expect(nearestParams(readNearestState(new URLSearchParams("page=1&hits=4&evidence=any"))).toString()).toBe("");
  });

  it("defaults invalid or oversized state", () => {
    expect(overviewParams(readOverviewState(new URLSearchParams("page=1.9&verdict=unknown&hint=null&warnings=true&sort=x&dir=x"))).toString()).toBe("");
    expect(nearestParams(readNearestState(new URLSearchParams("query=9007199254740992&page=-1&hits=8&evidence=E7&identity=101"))).toString()).toBe("");
  });

  it("drops unavailable clade and query options", () => {
    const clades = ["MR_CLD3_009"];
    expect(readOverviewState(new URLSearchParams("clade=MR_CLD3_009"), clades).clade).toBe(clades[0]);
    expect(readOverviewState(new URLSearchParams("clade=MR_CLD3_999"), clades).clade).toBe("");
    expect(readNearestState(new URLSearchParams("query=999"), 5).query).toBe(0);
  });
});
