import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryPlacement } from "../../src/components/identify/QueryPlacement";
import { treeOfRelease } from "../../src/data/release";
import type { Verdict, VerdictFile } from "../../src/data/identifyTypes";
import {
  defaultStep, nearestParams, nearestWasSearched, overviewParams, readNearestState, readOverviewState, referenceTip,
  reproductionCommand, stepStates,
} from "../../src/lib/identifyResults";
import sample from "../fixtures/identify/verdicts_v1.7.0.json";

const file = sample as VerdictFile;
const [like, helio, placed, identical, negative] = file.verdicts;

describe("identification step states", () => {
  it("selects the first step that did not pass, skipping disabled stages", () => {
    const passed = stepStates({ ...identical, tm_status: "predicted", tm_helices: 7 }, true);
    expect(defaultStep(passed)).toBe("clade");
    expect(defaultStep({ ...passed, tm: "warning", nearest: "not_run" })).toBe("tm");
    expect(defaultStep({ ...passed, nearest: "not_run" })).toBe("clade");
    expect(defaultStep({ ...passed, tm: "not_run", motif: "warning" }, true)).toBe("motif");
    expect(defaultStep({ ...passed, tm: "not_run", motif: "warning" })).toBe("tm");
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

  it("reports the heliorhodopsin lysine that v2.1 rules check, and never a PF18761 motif", () => {
    const v21 = { ...helio, domain_model: "PF18761" as const, helixC_motif: null };
    expect(stepStates({ ...v21, retinal_lysine: true, retinal_lysine_position: 301 }, true))
      .toMatchObject({ lysine: "passed", motif: "not_applicable" });
    expect(stepStates({ ...v21, detection: "rhodopsin_like_not_type_I", retinal_lysine: false,
      retinal_lysine_position: null }, true)).toMatchObject({ lysine: "failed", motif: "not_applicable" });
    expect(stepStates({ ...v21, retinal_lysine: undefined }, true).lysine).toBe("not_applicable");
  });

  it("reports an inherited clade for the identical reference-tree tip", () => {
    expect(identical.clade_lwr).toBeNull();
    expect(referenceTip(identical)?.mrdb_acc).toBe("MRDB000001");
    expect(stepStates(identical, true).clade).toBe("passed");
    expect(referenceTip(placed)).toBeUndefined();
    expect(referenceTip({ ...identical, clade_lwr: undefined })?.mrdb_acc).toBe("MRDB000001");
    const unclustered = { ...referenceTip(identical)!, clade_id: null, subclade_id: null };
    expect(referenceTip({ ...identical, clade_id: null, identical_records: [unclustered] })).toBe(unclustered);
  });

  it("lists a placement on another release's tree and never draws it", () => {
    const branch = { edge: "E0517", lwr: 0.98, pendant_length: 0.05, distal_length: 0.01 };
    for (const release of ["1.6.2", "1.7.0", "2.0.1"]) {
      const markup = renderToStaticMarkup(createElement(QueryPlacement, { verdict: { ...placed, placement_branches: [branch] }, release }));
      expect(markup).toContain(`MicroRhodoDB v${release} uses reference tree MR_RT_003. This website shows MR_RT_005`);
      expect(markup).toContain("Best branch E0517 of MR_RT_003");
      expect(markup).not.toContain("Loading reference tree");
    }
    const tip = renderToStaticMarkup(createElement(QueryPlacement, { verdict: identical, release: "1.7.0" }));
    expect(tip).toContain("Identical to reference-tree tip");
    expect(tip).not.toContain("Loading reference tree");
  });

  it("draws a placement made on the tree this website shows", () => {
    const markup = renderToStaticMarkup(createElement(QueryPlacement, { verdict: identical, release: "2.2.0" }));
    expect(markup).not.toContain("cannot be drawn here");
    expect([treeOfRelease("2.2.0"), treeOfRelease("2.10.3"), treeOfRelease("3.0.0"), treeOfRelease("2.0.1")])
      .toEqual(["MR_RT_005", "MR_RT_005", "MR_RT_005", "MR_RT_003"]);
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
