/**
 * PR-5 scientific regression tests: Statistics reconciliation against the exported index, top-N folding,
 * crosstab margins, basis mapping, conflict parsing, text-search golden cases, citation formatting and
 * watchlist isolation. All expected numbers are read from the export (summary.json) except the frozen
 * corpus headline values, which are asserted literally as the G5 reconciliation targets.
 */
import { describe, expect, it } from "vitest";
import type { Downloads, EvidenceIndex, Watchlist } from "../../src/data/types";
import { FIELD_LABEL, fieldCounts, matchRow, textSearch } from "../../src/features/search/textSearch";
import { apa, bibEscape, bibtex, fmtBytes } from "../../src/lib/citation";
import { NULL_KEY, OTHER_KEY, basisCategory, matrix, parseConflictDetail, reconcile, topN } from "../../src/lib/stats";
import { distribution, mv } from "../../src/lib/summary";
import { WATCHLIST_COLUMNS, watchlistTsv, type WatchlistCandidate } from "../../src/lib/watchlist";
import { json, rows, summary } from "./helpers";

// v2.2.0 counts records (unique sequences); v1.7.0 counted source entries (5,466 / 5,460), which stay
// available beside them. Record-level values are read from the representative row of each record.
const reps = () => rows().filter((r) => r.is_mrdb_representative);

describe("G5 corpus reconciliation (frozen v2.2.0 targets)", () => {
  it("headline denominators are 5,299 records / 5,292 counted (5,466 / 5,459 source entries)", () => {
    const s = summary();
    expect(mv(s, "records_total")).toBe(5299);
    expect(mv(s, "records_counted")).toBe(5292);
    expect(mv(s, "mrdb_accessions")).toBe(5299);
    expect(mv(s, "source_entries")).toBe(5466);
    expect(mv(s, "source_entries_counted")).toBe(5459);
    expect(rows().length).toBe(5466);
    expect(rows().filter((r) => r.counts_eligible).length).toBe(5459);
    expect(reps().length).toBe(5299);
    expect(reps().filter((r) => r.counts_eligible).length).toBe(5292);
    expect(new Set(rows().map((r) => r.mrdb_acc)).size).toBe(5299);
    expect(s.denominators.all_records.value).toBe(5299);
    expect(s.denominators.counted_records.value).toBe(5292);
    expect(s.denominators.mrdb_accessions.value).toBe(5299);
  });
  it("every recountable chart reconciles category by category with records-index.json", () => {
    const rec = reconcile(summary(), rows());
    expect(rec.length).toBe(12);
    for (const r of rec) {
      expect(r.mismatches, r.id).toEqual([]);
      expect(r.ok, r.id).toBe(true);
    }
  });
  it("every distribution sums to its denominator", () => {
    for (const d of summary().distributions) {
      const sum = d.items.reduce((a, b) => a + b.value, 0);
      expect(sum, d.id).toBe(d.denominator.value);
    }
  });
  it("E1 is 117 of counted records and 120 of all records; never mixed", () => {
    const s = summary();
    expect(mv(s, "e1_counted")).toBe(117);
    expect(mv(s, "e1_total")).toBe(120);
    const c = distribution(s, "evidence_level_counted");
    const a = distribution(s, "evidence_level_all");
    expect(c.items.find((i) => i.key === "E1")?.value).toBe(117);
    expect(a.items.find((i) => i.key === "E1")?.value).toBe(120);
    expect(c.denominator.id).toBe("counted_records");
    expect(a.denominator.id).toBe("all_records");
    expect(reps().filter((r) => r.evidence_level === "E1" && r.counts_eligible).length).toBe(117);
    expect(reps().filter((r) => r.evidence_level === "E1").length).toBe(120);
    // all source entries of an E1 record carry the record call (v1.7.0: 88 counted / 91 E1 source entries)
    expect(rows().filter((r) => r.evidence_level === "E1" && r.counts_eligible).length).toBe(144);
  });
  it("clade coverage is 3,727 of 4,339 member and candidate records", () => {
    const s = summary();
    expect(mv(s, "members_candidates")).toBe(4339);
    expect(mv(s, "clade_confident_members_candidates")).toBe(3727);
    const d = distribution(s, "clade_state_members_candidates");
    expect(d.denominator.value).toBe(4339);
    expect(d.items.find((i) => i.key === "confident")?.value).toBe(3727);
  });
  it("crosstabs: cells sum to the denominator and margins equal the 1-D distributions", () => {
    const s = summary();
    for (const x of s.crosstabs) {
      const m = matrix(x);
      expect(m.total, x.id).toBe(x.denominator.value);
      expect(m.rows.reduce((a, r) => a + m.rowTotal(r), 0)).toBe(m.total);
      expect(m.cols.reduce((a, c) => a + m.colTotal(c), 0)).toBe(m.total);
    }
    const ev = distribution(s, "evidence_level_counted");
    const byGroup = matrix(s.crosstabs.find((x) => x.id === "evidence_by_membership_group_counted")!);
    const levelsAsCols = byGroup.cols.includes("E1");
    for (const it of ev.items) {
      expect(levelsAsCols ? byGroup.colTotal(it.key) : byGroup.rowTotal(it.key), String(it.key)).toBe(it.value);
    }
  });
  it("membership group and evidence level are separate axes (E1 spans several membership groups)", () => {
    const groups = new Set(rows().filter((r) => r.evidence_level === "E1").map((r) => r.membership_group));
    expect(groups.size).toBeGreaterThan(1);
  });
});

describe("topN folding", () => {
  it("keeps totals, keeps null separate and counts folded categories", () => {
    const items = [{ key: "a", value: 5 }, { key: "b", value: 3 }, { key: "c", value: 2 }, { key: "d", value: 1 }, { key: null, value: 4 }];
    const r = topN(items, 2);
    expect(r.total).toBe(15);
    expect(r.items.map((i) => i.key)).toEqual(["a", "b", OTHER_KEY, NULL_KEY]);
    expect(r.items[2]).toMatchObject({ value: 3, nOther: 2 });
  });
  it("phylum (top 12) and helix-C motif (top 15) charts still total their denominators", () => {
    for (const [id, n] of [["ncbi_phylum_counted", 12], ["helixC_motif_counted", 15]] as const) {
      const d = distribution(summary(), id);
      expect(topN(d.items, n).total, id).toBe(d.denominator.value);
    }
  });
});

describe("function basis and conflicts", () => {
  it("every counted record maps to a known basis category (no UNMAPPED)", () => {
    const counted = rows().filter((r) => r.counts_eligible);
    expect(counted.filter((r) => basisCategory(r.function_basis) === "UNMAPPED").length).toBe(0);
    expect(basisCategory(null)).toBe("UNMAPPED");
    expect(basisCategory("Curated_Rule:x")).toBe("curated_rule");
  });
  it("parses every stored conflict detail and the action counts match the export", () => {
    const c = rows().filter((r) => r.call_conflict && r.is_mrdb_representative);
    expect(c.length).toBe(mv(summary(), "call_conflict"));
    const counts = new Map<string, number>();
    for (const r of c) {
      const p = parseConflictDetail(r.call_conflict_detail);
      expect(p?.action, r.source_acc).toBeTruthy();
      counts.set(p!.action!, (counts.get(p!.action!) ?? 0) + 1);
    }
    // per record, from function_call.call_conflict_detail (v1.7.0 per source entry: 450 / 16 / 8 / 6;
    // v2.0.1: 439 / 15 / 6 / 6; v2.1.0: two curated E4 calls became E2 on the MR_CLD5 clades; v2.2.0: the signed
    // DTG/DTS rule and the function review)
    expect(Object.fromEntries(counts)).toEqual({ downgraded_to_E5: 438, flag_only_E1: 16, flag_only_E2: 8, flag_only_E4_curated_rule: 28 });
    // Downgraded calls are E5 in the release; flagged-only calls keep their level.
    for (const r of c) {
      const p = parseConflictDetail(r.call_conflict_detail)!;
      if (p.action === "downgraded_to_E5") expect(r.evidence_level).toBe("E5");
      // Known v1.6.1 issue: A0A0C3UE61 (E2, identical to E1 record L1K1K8) copied its twin's detail verbatim,
      // including "action=flag_only_E1"; not corrected in v1.6.2 (outside its three approved decisions).
      if (p.action === "flag_only_E1" && r.source_acc !== "A0A0C3UE61") expect(r.evidence_level).toBe("E1");
      // v2.2.0 (decision V201-001): MRDB001838 is E1 and its detail now reads "action=flag_only_E1".
      if (p.action === "flag_only_E2") expect(r.evidence_level).toBe("E2");
    }
  });
  it("curated overrides and engineered constructs are as stored", () => {
    const ev = json<EvidenceIndex>("evidence-index.json");
    const cur = (ev.curated_overrides as unknown as { source_acc: string }[]).map((x) => x.source_acc).sort();
    // one row per record (its representative source entry); v1.7.0 also listed the identical A0A0C3UE61, A0ABY1EHF9
    expect(cur).toEqual(["A0A1I3DJQ0", "A0A3G1I4H9", "A0ABF7PQ82", "L1K1K8"]);
    expect(cur).toEqual(reps().filter((r) => r.membership_status === "typeI_member_curated").map((r) => r.source_acc).sort());
    const eng = rows().filter((r) => r.is_engineered);
    expect(eng.length).toBe(7);
    expect(eng.every((r) => !r.counts_eligible && r.wild_type_acc)).toBe(true);
  });
});

describe("text search golden cases", () => {
  const R = () => rows();
  const top = (q: string) => textSearch(R(), q).hits[0];
  it("exact accessions rank first", () => {
    expect(top("P02945")).toMatchObject({ field: "source_acc", score: 100 });
    expect(top("P02945").row.source_acc).toBe("P02945");
    expect(top("mrdb000001")).toMatchObject({ field: "mrdb_acc" });
    expect(top("MRDB000001").row.mrdb_acc).toBe("MRDB000001");
  });
  it("PDB IDs match stored protein-PDB links only", () => {
    const r = textSearch(R(), "1C3W");
    expect(r.total).toBeGreaterThan(0);
    for (const h of r.hits.filter((x) => x.field === "pdb_id")) expect(h.row.pdb_ids).toContain("1C3W");
    expect(r.hits[0].field).toBe("pdb_id");
    expect(r.hits[0].row.mrdb_acc).toBe("MRDB000001");
  });
  it("clade IDs return the confident assignments of that clade", () => {
    const r = textSearch(R(), "MR_CLD5_009", 10000);
    const confident = R().filter((x) => x.clade_id === "MR_CLD5_009").length;
    expect(r.hits.filter((h) => h.field === "clade_id").length).toBe(confident);
    expect(r.hits.filter((h) => h.field === "tentative_clade_id").every((h) => h.row.clade_id !== "MR_CLD5_009")).toBe(true);
  });
  it("helix-C motif matches the motif column exactly", () => {
    const r = textSearch(R(), "DTE", 10000);
    const n = R().filter((x) => x.helixC_motif === "DTE").length;
    expect(r.hits.filter((h) => h.field === "helixC_motif").length).toBe(n);
  });
  it("free text reports the matched field; results are deterministic and capped", () => {
    const a = textSearch(R(), "bacteriorhodopsin");
    const b = textSearch(R(), "bacteriorhodopsin");
    expect(a.hits.map((h) => h.row.source_acc)).toEqual(b.hits.map((h) => h.row.source_acc));
    expect(a.total).toBeGreaterThan(0);
    expect(a.hits.length).toBeLessThanOrEqual(200);
    expect(a.truncated).toBe(a.total > 200);
    for (const h of a.hits) expect(FIELD_LABEL[h.field]).toBeTruthy();
    expect(fieldCounts(a.hits).reduce((s, [, n]) => s + n, 0)).toBe(a.hits.length);
  });
  it("short, empty and absent queries", () => {
    expect(textSearch(R(), "").kind).toBe("empty");
    expect(textSearch(R(), "a").kind).toBe("too_short");
    expect(textSearch(R(), "zzzzqqqq").total).toBe(0);
  });
  it("watchlist identifiers are not corpus records and are not found", () => {
    const wl = json<Watchlist>("watchlist.json").candidates as unknown as WatchlistCandidate[];
    const corpus = new Set(R().map((r) => r.source_acc));
    const notInCorpus = wl.map((c) => c.resolved_accession).filter((a): a is string => !!a && !corpus.has(a)).slice(0, 20);
    expect(notInCorpus.length).toBeGreaterThan(0);
    for (const a of notInCorpus) expect(textSearch(R(), a).hits.filter((h) => h.field === "source_acc" && h.score === 100)).toEqual([]);
  });
  it("matchRow never matches PDB IDs against protein names", () => {
    const r = R().find((x) => x.pdb_ids.length === 0)!;
    expect(matchRow(r, "1C3W")).toBeNull();
  });
});

describe("watchlist isolation", () => {
  it("candidate rows and the TSV export carry no membership, evidence or function field", () => {
    const wl = json<Watchlist>("watchlist.json");
    const cands = wl.candidates as unknown as WatchlistCandidate[];
    expect(cands.length).toBe(mv(summary(), "watchlist"));
    const forbidden = /membership|evidence|func|clade|mrdb_acc|status/i;
    for (const c of cands) for (const k of Object.keys(c)) expect(k).not.toMatch(forbidden);
    for (const k of WATCHLIST_COLUMNS) expect(k).not.toMatch(forbidden);
    const tsv = watchlistTsv(cands);
    expect(tsv.split("\n").filter(Boolean).length).toBe(cands.length + 1);
    expect(tsv.split("\n")[0].split("\t")).toEqual(WATCHLIST_COLUMNS);
  });
  it("no watchlist entry is counted in any corpus distribution", () => {
    for (const d of summary().distributions) {
      if (d.id === "watchlist_family") expect(d.denominator.id).toBe("watchlist");
      else expect(d.denominator.id).not.toBe("watchlist");
    }
  });
});

describe("citation", () => {
  const d = () => json<Downloads>("downloads.json");
  it("APA and BibTeX come from CITATION.cff and cite the data release, not the website version", () => {
    const c = d().citation;
    const a = apa(c);
    expect(a).toContain("Li, C. (2026).");
    expect(a).toContain("(Version 2.2.0) [Data set].");
    expect(a).toContain("https://github.com/CongjianL/MicroRhodoDB");
    // From v2.0.0 the data release and the website software share one number (now 2.2.0), so the version is checked
    // against the dataset release (CITATION.cff) instead of the absence of the website version.
    expect(c.version).toBe(d().dataset_release);
    const b = bibtex(c);
    expect(b).toMatch(/^@misc\{li_microrhododb_220_2026,/);
    expect(b).toContain("version = {2.2.0}");
    expect(b).not.toContain("doi =");
    expect(c.doi).toBeNull();
  });
  it("escapes BibTeX specials and formats sizes", () => {
    expect(bibEscape("a & b_c 50%")).toBe("a \\& b\\_c 50\\%");
    expect(fmtBytes(999)).toBe("999 B");
    expect(fmtBytes(12379)).toBe("12 kB");
    expect(fmtBytes(1500)).toBe("1.5 kB");
  });
  it("downloads list the seven v2.2.0 release assets pinned in BINARIES.md, none of them in git", () => {
    const x = d();
    expect(x.release_files.map((f) => f.path)).toEqual([
      "microrhododb_v2.2.0_sequences.fasta", "db/microrhododb_v2.2.0.sqlite", "db/microrhododb_v2.2.0_audit.sqlite", "microrhododb_v2.2.0_parquet.tar.gz",
      "data_dictionary_v220.tsv", "data_dictionary_audit_v220.tsv", "db/microrhododb_env_v0.3.0.sqlite",
    ]);
    expect(x.release_files.every((f) => !f.in_git_at_tag && f.distribution === "GitHub Release asset")).toBe(true);
    for (const f of x.release_files) expect(f.url).toBe(`https://github.com/CongjianL/MicroRhodoDB/releases/download/v2.2.0/${f.path.split("/").pop()}`);
    expect(x.release_files[0].sha256).toBe("9e1f7b3b9e5320fdf9fee63c4b24bbe5b62fb869109f8b8a9e56443d0cc70a62");
    expect(x.release_files[1].sha256).toBe("c1f31709cdc6d0ac7d66963db01acc9064e781324fd623cef19e2b3bb54f4f24");
    expect(x.release_files[2].sha256).toBe("8796cc0adb48cb52ceb206d371afaeef7e0f9d38efd76efc047c7376b54e3f01");
    expect(x.release_files[6].sha256).toBe("e7f9c1fc67e8bcfd152c72272a70cfbe44f577c98cc39b3e2c21106f82dc46a3");
    expect(x.maintenance_placeholders.every((m) => /not supplied/.test(m.status))).toBe(true);
  });
});
