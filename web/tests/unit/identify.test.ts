/**
 * The identification job page validates the server’s verdict JSON with parseVerdictFile.
 * The fixture is written by the Python CLI (mrdb-identify --json; tests/test_identify_cli.py keeps it current), so
 * accepting it is the cross-language contract. The file is accepted only for the release and database the site serves.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { IDENTIFY_DATABASE } from "../../src/data/release";
import { parseVerdictFile } from "../../src/lib/identify";

const WEB = resolve(__dirname, "../..");
const FIXTURE = readFileSync(resolve(WEB, "tests/fixtures/identify/verdicts_v2.2.0.json"), "utf8");
/** The same queries against v1.7.0, the release identification used before. */
const FIXTURE_170 = readFileSync(resolve(WEB, "tests/fixtures/identify/verdicts_v1.7.0.json"), "utf8");
/** Written by package 1.7.1 (schema 1.0.0, before identification bundles); the job reader also accepts this earlier schema. */
const FIXTURE_100 = readFileSync(resolve(WEB, "tests/fixtures/identify/verdicts_v1.7.0.schema-1.0.0.json"), "utf8");
const SERVED = IDENTIFY_DATABASE;
const SERVED_170 = { dataset_release: "1.7.0", sha256: "06d2bd8b50bb86c3b7652f20fd514e37cf4ab0afe445f6c378aa12ebfacd0974" };

describe("parseVerdictFile", () => {
  it("accepts the verdict file written by mrdb-identify --json for the served release", () => {
    const r = parseVerdictFile(FIXTURE, SERVED);
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(r.file.verdicts.map((v) => [v.query, v.detection])).toEqual([
      ["q_A0A0G4E9A8", "rhodopsin_like_not_type_I"],
      ["q_A0A143YUX7", "heliorhodopsin"],
      ["q_A0ABR6K4I3", "type_I_rhodopsin"],
      ["q_P02945", "type_I_rhodopsin"],
      ["q_ubiquitin", "not_a_rhodopsin"],
    ]);
    expect(r.file.verdicts[2].clade_id).toBe("MR_CLD5_010");
    expect(r.file.verdicts[2]).toMatchObject({ domain_model: "PF01036", clade_lwr: 1, retinal_lysine: true });
    expect(r.file.verdicts[4]).toMatchObject({ domain_model: null, tm_status: "not_applicable", tm_helices: null });
    expect(r.file.schema_version).toBe("1.3.0");
    expect(r.file.bundle?.manifest_sha256).toMatch(/^[0-9a-f]{64}$/);
  });
  it("accepts a schema 1.0.0 file written before identification bundles, with the same verdicts", () => {
    const old = parseVerdictFile(FIXTURE_100, SERVED_170);
    const now = parseVerdictFile(FIXTURE_170, SERVED_170);
    expect(old.ok && now.ok).toBe(true);
    if (!old.ok || !now.ok) return;
    expect(old.file.schema_version).toBe("1.0.0");
    expect(old.file.bundle).toBeUndefined();
    expect(old.file.verdicts).toEqual(now.file.verdicts.map(({ nearest_records, domain_model, domain_score,
      domain_coverage, retinal_lysine, retinal_lysine_position, clade_lwr, tm_helices, tm_status, tm_predictor,
      tm_note, ...v }) => v));
    expect(old.file.verdicts[0].tm_status).toBeUndefined();
    const prior = readFileSync(resolve(WEB, "tests/fixtures/identify/verdicts_v1.7.0.schema-1.1.0.json"), "utf8");
    expect(parseVerdictFile(prior, SERVED_170).ok).toBe(true);
  });
  it("accepts a file made from a repository checkout (bundle null)", () => {
    expect(parseVerdictFile(edit((d) => { d.bundle = null; }), SERVED).ok).toBe(true);
  });
});

const edit = (f: (d: Record<string, unknown>) => void) => {
  const d = JSON.parse(FIXTURE) as Record<string, unknown>;
  f(d);
  return JSON.stringify(d);
};

describe("parseVerdictFile refuses files it cannot show", () => {
  it("text that is not JSON", () => {
    expect(parseVerdictFile("query\tdetection\n", SERVED)).toMatchObject({ ok: false, kind: "not_json" });
  });
  it("JSON that is not a verdict file", () => {
    expect(parseVerdictFile('{"records": []}', SERVED)).toMatchObject({ ok: false, kind: "not_a_verdict_file" });
    expect(parseVerdictFile("[1, 2]", SERVED)).toMatchObject({ ok: false, kind: "not_a_verdict_file" });
  });
  it("another schema version", () => {
    const r = parseVerdictFile(edit((d) => { d.schema_version = "2.2.0"; }), SERVED);
    expect(r).toMatchObject({ ok: false, kind: "schema_version" });
    if (!r.ok) expect(r.reason).toContain("2.2.0");
  });
  it("a file made against another release, naming both releases", () => {
    const r = parseVerdictFile(FIXTURE_170, SERVED);
    expect(r).toMatchObject({ ok: false, kind: "other_release" });
    if (!r.ok) expect([r.reason.includes("v1.7.0"), r.reason.includes("v2.2.0")]).toEqual([true, true]);
  });
  it("a bundle field that is not the bundle provenance", () => {
    const r = parseVerdictFile(edit((d) => { d.bundle = { format_version: "1.0.0", manifest_sha256: "x" }; }), SERVED);
    expect(r).toMatchObject({ ok: false, kind: "invalid" });
  });
  it("the served release number but another database", () => {
    const r = parseVerdictFile(edit((d) => { d.database_sha256 = "0".repeat(64); }), SERVED);
    expect(r).toMatchObject({ ok: false, kind: "other_database" });
  });
});

describe("parseVerdictFile checks every verdict against the schema", () => {
  const verdict0 = (f: (v: Record<string, unknown>) => void) =>
    edit((d) => { f((d.verdicts as Record<string, unknown>[])[0]); });
  it("an unknown detection outcome, naming where", () => {
    const r = parseVerdictFile(verdict0((v) => { v.detection = "member"; }), SERVED);
    expect(r).toMatchObject({ ok: false, kind: "invalid" });
    if (!r.ok) expect(r.reason).toContain("verdicts[0].detection");
  });
  it("a clade ID that is not an MR_CLD ID (it would become a link)", () => {
    const r = parseVerdictFile(edit((d) => {
      (d.verdicts as Record<string, unknown>[])[2].clade_id = "javascript:alert(1)";
    }), SERVED);
    expect(r).toMatchObject({ ok: false, kind: "invalid" });
    if (!r.ok) expect(r.reason).toContain("verdicts[2].clade_id");
  });
  it("an identical record without an MRDB accession", () => {
    const r = parseVerdictFile(edit((d) => {
      const v = (d.verdicts as Record<string, Record<string, unknown>[]>[])[3];
      v.identical_records[0].mrdb_acc = "P02945";
    }), SERVED);
    expect(r).toMatchObject({ ok: false, kind: "invalid" });
    if (!r.ok) expect(r.reason).toContain("verdicts[3].identical_records[0].mrdb_acc");
  });
  it("a missing field and an unexpected one", () => {
    expect(parseVerdictFile(verdict0((v) => { delete v.function_hint; }), SERVED)).toMatchObject({ kind: "invalid" });
    expect(parseVerdictFile(verdict0((v) => { v.evidence_level = "E2"; }), SERVED)).toMatchObject({ kind: "invalid" });
  });
  it("requires search provenance and identification report fields from schema 1.2.0 on", () => {
    expect(parseVerdictFile(edit(d => { delete d.nearest_search; }), SERVED)).toMatchObject({ kind: "invalid" });
    expect(parseVerdictFile(verdict0(v => { delete v.nearest_records; }), SERVED)).toMatchObject({ kind: "invalid" });
    expect(parseVerdictFile(verdict0(v => { delete v.tm_status; }), SERVED)).toMatchObject({ kind: "invalid" });
    expect(parseVerdictFile(edit(d => { (d.nearest_search as Record<string, unknown>).max_nearest = 2.5; }), SERVED))
      .toMatchObject({ kind: "invalid" });
  });
  it("reads schema 1.3.0 with the not_a_member hint note, and still reads schema 1.2.0", () => {
    expect(parseVerdictFile(verdict0(v => { Object.assign(v, { function_hint: null, hint_reference: null, hint_identity: null,
      hint_note: "not_a_member" }); }), SERVED).ok).toBe(true);
    expect(parseVerdictFile(edit(d => { d.schema_version = "1.2.0"; }), SERVED).ok).toBe(true);
    expect(parseVerdictFile(verdict0(v => { v.hint_note = "not_a_candidate"; }), SERVED)).toMatchObject({ kind: "invalid" });
  });
  it("rejects invalid report values", () => {
    for (const field of [{ domain_coverage: 1.2 }, { retinal_lysine_position: 0 }, { tm_helices: 7.5 },
      { tm_status: "skipped" }]) {
      expect(parseVerdictFile(verdict0(v => { Object.assign(v, field); }), SERVED)).toMatchObject({ kind: "invalid" });
    }
  });
  it("validates the length and residue values of each coordinate tuple", () => {
    const valid = { motif_positions: [null, 2, 3], tm_segments: [[1, 2], [3, 4]] };
    expect(parseVerdictFile(verdict0(v => { Object.assign(v, valid); }), SERVED).ok).toBe(true);
    for (const [key, malformed] of Object.entries({
      motif_positions: [[1, 2], [1, 2, 3, 4], [null, "2", 3]],
      tm_segments: [[[1]], [[1, 2, 3]], [[1, null]], [[0, 2]]],
    })) {
      for (const value of malformed) {
        expect(parseVerdictFile(verdict0(v => { v[key] = value; }), SERVED))
          .toMatchObject({ ok: false, kind: "invalid", reason: expect.stringContaining(key) });
      }
    }
  });
  it("a score outside 0-1", () => {
    expect(parseVerdictFile(verdict0((v) => { v.membership_score = 1.5; }), SERVED)).toMatchObject({ kind: "invalid" });
  });
});
