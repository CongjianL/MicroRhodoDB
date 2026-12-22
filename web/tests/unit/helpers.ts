/** Shared fixtures for unit tests: the exported PR-1 data (web/public/data) and the legacy v1.6.0 oracle (site/data.js). */
import { readFileSync, existsSync } from "node:fs";
import { resolve } from "node:path";
import vm from "node:vm";
import type { Clades, Manifest, RecordsIndex, Summary, Tips } from "../../src/data/types";
import { toRows, type IndexRow } from "../../src/lib/browse";

export const WEB = resolve(__dirname, "../..");
export const REPO = resolve(WEB, "..");
const CURRENT = resolve(WEB, "public/data/current.json");
if (!existsSync(CURRENT)) {
  throw new Error("web/public/data/current.json missing: run `python tools/export_web_data.py --repo . --out web/public/data` first");
}
const DATA = resolve(WEB, "public/data", (JSON.parse(readFileSync(CURRENT, "utf8")) as { path: string }).path.replace(/^data\//, ""));

const cache = new Map<string, unknown>();
function memo<T>(k: string, f: () => T): T {
  if (!cache.has(k)) cache.set(k, f());
  return cache.get(k) as T;
}

export const readData = (rel: string) => readFileSync(resolve(DATA, rel), "utf8");
export const json = <T>(rel: string): T => memo(rel, () => JSON.parse(readData(rel)) as T);

export const manifest = () => json<Manifest>("manifest.json");
export const summary = () => json<Summary>("summary.json");
export const clades = () => json<Clades>("clades.json");
export const tips = () => json<Tips>("phylogeny/tips.json");
export const newick = () => memo("nwk", () => readData("phylogeny/MR_RT_005.rooted.treefile"));
export const rows = (): IndexRow[] => memo("rows", () => toRows(json<RecordsIndex>("records-index.json")));

export interface Legacy {
  meta: Record<string, string>;
  columns: string[];
  rows: unknown[][];
  seqs: string[];
  clades: { clade_id: string }[];
}
export type LegacyRow = Record<string, unknown> & { _i: number };

/** Legacy v1.6.0 site data, evaluated exactly as the legacy browser did (window.MRDB). */
export const legacy = (): Legacy => memo("legacy", () => {
  const ctx = { window: {} as { MRDB?: Legacy } };
  vm.runInNewContext(readFileSync(resolve(REPO, "site/data.js"), "utf8"), ctx);
  return ctx.window.MRDB!;
});

/** Legacy row objects incl. clade_display, as built by site/app.js. */
export const legacyRows = (): LegacyRow[] => memo("legacyRows", () => {
  const D = legacy();
  return D.rows.map((r, i) => {
    const o: LegacyRow = { _i: i };
    D.columns.forEach((c, j) => (o[c] = r[j]));
    o.clade_display = o.clade_confidence === "confident" ? o.clade_id
      : o.clade_confidence === "tentative" ? "TENTATIVE:" + o.tentative_clade_id : "";
    return o;
  });
});

/** Verbatim port of the legacy filter (site/app.js apply(), lines 45-50). */
export interface LegacyFilter { q: string; s: string; c: string; e: string; f: string; dm: string; ft: boolean; fx: boolean; fg: boolean }
export function legacyApply(R: LegacyRow[], o: LegacyFilter): LegacyRow[] {
  const q = o.q.toLowerCase().trim();
  return R.filter((r) => (!o.s || r.membership_status === o.s) &&
    (!o.c || r.clade_id === o.c || (o.ft && r.clade_confidence === "tentative" && r.tentative_clade_id === o.c)) &&
    (!o.e || r.evidence_level === o.e) && (!o.f || r.func_class === o.f) && (!o.dm || r.tax_domain === o.dm) &&
    (!o.fx || r.call_conflict === 1) && (o.fg || r.is_engineered !== 1) &&
    (!q || [r.mrdb_acc, r.source_acc, r.organism, r.protein_name, r.helixC_motif, r.clade_name]
      .some((v) => v && String(v).toLowerCase().includes(q))));
}

/**
 * Records and fields changed by the signed decisions of the releases after v1.6.0
 * (releases/v1.6.1/tables/identical_sequence_decisions_v161.tsv, releases/v1.6.2/tables/construction_review_decisions_v162.tsv).
 * The legacy oracle (site/data.js) was built from v1.6.0, so these cells, and the v2.2.0 record-level changes below,
 * are the only ones that may differ from it.
 * Field names follow the legacy columns (DB "basis" is "function_basis").
 */
const DECISION_TABLES = [
  "releases/v1.6.1/tables/identical_sequence_decisions_v161.tsv",
  "releases/v1.6.2/tables/construction_review_decisions_v162.tsv",
];
export const decidedChanges = (): Map<string, Set<string>> => memo("decided", () => {
  const m = new Map<string, Set<string>>();
  for (const rel of DECISION_TABLES) {
    const p = resolve(REPO, rel);
    if (!existsSync(p)) continue;
    const [head, ...lines] = readFileSync(p, "utf8").trim().split("\n");
    const h = head.split("\t");
    const ia = h.indexOf("source_acc"), iff = h.indexOf("field");
    for (const ln of lines) {
      const c = ln.split("\t");
      const f = c[iff] === "basis" ? "function_basis" : c[iff];
      if (!m.has(c[ia])) m.set(c[ia], new Set());
      m.get(c[ia])!.add(f);
    }
  }
  // v2.2.0 (ADR 0005): per-entry cells that differ from v1.7.0 because calls are made once per record. The file is
  // recomputed from both databases with independent SQL by web/scripts/record_changes_v200.py and checked by
  // tests/test_web_export.py::test_record_changes_file_is_recomputed_and_explained.
  const v2 = JSON.parse(readFileSync(resolve(REPO, "tests/data/web_record_changes_v200.json"), "utf8")) as Record<string, Record<string, unknown>>;
  for (const [acc, fields] of Object.entries(v2)) {
    if (!m.has(acc)) m.set(acc, new Set());
    for (const f of Object.keys(fields)) m.get(acc)!.add(f);
    // clade_confidence is derived from the clade fields, which the new tree changes
    if (["clade_id", "tentative_clade_id", "placement_call", "clade_source"].some((f) => f in fields)) m.get(acc)!.add("clade_confidence");
  }
  return m;
});
