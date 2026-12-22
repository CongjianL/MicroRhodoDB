import { describe, expect, it } from "vitest";
import {
  activeFilterKeys, applyFilters, DEFAULT_STATE, filterQuery, parseBrowse, recordLinks, serializeBrowse, sortRows, statusesForGroup,
  type BrowseState,
} from "../../src/lib/browse";
import { distCount, distribution, mv } from "../../src/lib/summary";
import { RECORD_TSV_COLUMNS, toTSV } from "../../src/lib/exporters";
import { rows, summary } from "./helpers";

const P = (q: string) => parseBrowse(new URLSearchParams(q));

describe("Browse URL state", () => {
  it("defaults to Type-I members with engineered constructs hidden", () => {
    const { state, ignored } = P("");
    expect(state).toEqual(DEFAULT_STATE);
    expect(ignored).toEqual([]);
    expect(serializeBrowse(state)).toBe("");
  });

  it("round-trips a fully specified state through the canonical query string", () => {
    const s: BrowseState = {
      ...DEFAULT_STATE, group: "all", status: "typeI_member_core", q: "halo rhodopsin", func: "proton_pump",
      evidence: "E1", clade: "MR_CLD5_009", tent: true, sub: "MR_CLD5_009.01", state: "tentative", domain: "none",
      motif: "DTE", residue: "K", pdb: true, pdbid: "1C3W", afdb: "0", conflict: true, curated: true, unique: true, eng: true, pub: true,
      lin: "Bacteroidota", lmin: 200, lmax: 400, sort: "length", dir: "desc", page: 3, size: 100,
    };
    const q = serializeBrowse(s);
    const back = P(q);
    expect(back.ignored).toEqual([]);
    expect(back.state).toEqual(s);
    expect(serializeBrowse(back.state)).toBe(q);
  });

  it("reports invalid parameters instead of silently applying them", () => {
    const { state, ignored } = P("evidence=E9&group=foo&clade=XYZ&page=0&size=7&domain=Viruses&bogus=1&sort=nope&eng=maybe");
    expect(state).toEqual(DEFAULT_STATE);
    expect(ignored.map((x) => x.key).sort()).toEqual(["bogus", "clade", "domain", "eng", "evidence", "group", "page", "size", "sort"].sort());
  });

  it("accepts status=<group name> as an alias for group (spec example status=member)", () => {
    expect(P("status=member").state.group).toBe("member");
    expect(P("status=candidate").state).toMatchObject({ group: "candidate", status: "" });
    expect(P("status=typeI_member_curated").state).toMatchObject({ group: "member", status: "typeI_member_curated" });
    expect(P("status=all").ignored).toEqual([{ key: "status", value: "all" }]);
  });

  it("filterQuery excludes sort and paging; activeFilterKeys excludes population controls", () => {
    const s = { ...P("group=all&eng=1&func=sensory&sort=length&page=2").state };
    expect(filterQuery(s)).toBe("group=all&func=sensory&eng=1");
    expect(activeFilterKeys(s)).toEqual(["func"]);
  });
});

describe("Browse filtering on the exported index", () => {
  const all = rows();
  const S = summary();
  const count = (q: string) => applyFilters(all, P(q).state).length;

  const distinctRecords = (q: string) => new Set(applyFilters(all, P(q).state).map((r) => r.mrdb_acc)).size;

  it("index has 5,466 source entries and 5,299 MRDB accessions (one representative entry each)", () => {
    expect(all.length).toBe(mv(S, "source_entries"));
    expect(all.length).toBe(5466);
    expect(new Set(all.map((r) => r.mrdb_acc)).size).toBe(mv(S, "records_total"));
    expect(mv(S, "records_total")).toBe(5299);
    const reps = all.filter((r) => r.is_mrdb_representative);
    expect(reps.length).toBe(5299);
    expect(new Set(reps.map((r) => r.mrdb_acc)).size).toBe(5299);
    expect(count("group=all&eng=1&unique=1")).toBe(5299);
  });

  it("default view = Type-I member source entries minus engineered constructs (3,087); unique=1 counts records", () => {
    const members = mv(S, "typeI_members");
    const reps = all.filter((r) => r.is_mrdb_representative);
    const engMembers = reps.filter((r) => r.membership_group === "member" && r.is_engineered).length;
    expect(count("")).toBe(3087);
    expect(count("unique=1")).toBe(members - engMembers);
    expect(count("unique=1")).toBe(2991);
    expect(count("eng=1&unique=1")).toBe(members);
    // every source entry of a record shares the record's calls, so a call filter keeps whole records
    expect(distinctRecords("")).toBe(count("unique=1"));
  });

  it("group tabs (engineered included) reproduce the membership_group distribution", () => {
    const d = distribution(S, "membership_group");
    for (const g of ["member", "candidate", "boundary", "outgroup", "rejected"]) {
      expect(count(`group=${g}&eng=1&unique=1`)).toBe(distCount(d, g));
      expect(distinctRecords(`group=${g}&eng=1`)).toBe(distCount(d, g));
    }
    expect(count("group=all&eng=1")).toBe(5466);
    expect(count("group=all")).toBe(mv(S, "source_entries_counted"));
    expect(count("group=all&unique=1")).toBe(mv(S, "records_counted"));
  });

  it("evidence and function filters over counted records reproduce the summary distributions", () => {
    const ev = distribution(S, "evidence_level_counted");
    for (const e of ["E1", "E2", "E3", "E4", "E5"]) expect(count(`group=all&evidence=${e}&unique=1`)).toBe(distCount(ev, e));
    const fc = distribution(S, "func_class_counted");
    for (const it of fc.items) expect(count(`group=all&func=${it.key}&unique=1`)).toBe(it.value);
  });

  it("domain=none selects records without an assigned domain", () => {
    const d = distribution(S, "tax_domain_counted");
    expect(count("group=all&domain=none&unique=1")).toBe(distCount(d, null));
    expect(count("group=all&domain=Archaea&unique=1")).toBe(distCount(d, "Archaea"));
  });

  it("every status of a group is covered by statusesForGroup", () => {
    const groups = new Map<string, Set<string>>();
    for (const r of all) (groups.get(r.membership_group) ?? groups.set(r.membership_group, new Set()).get(r.membership_group)!).add(r.membership_status);
    for (const [g, ss] of groups) for (const s of ss) expect(statusesForGroup(g as never)).toContain(s);
  });

  it("PDB, AFDB, publications and length filters", () => {
    // structure links belong to source entries; the summary counts records with any linked entry
    expect(count("group=all&eng=1&pdb=1")).toBe(65);
    expect(distinctRecords("group=all&eng=1&pdb=1")).toBe(mv(S, "records_with_pdb"));
    expect(distinctRecords("group=all&eng=1&afdb=1")).toBe(mv(S, "records_with_afdb"));
    expect(count("group=all&eng=1&pdbid=1C3W")).toBe(1);
    expect(applyFilters(all, P("group=all&eng=1&pdbid=1C3W").state)[0].source_acc).toBe("P02945");
    const lr = applyFilters(all, P("group=all&eng=1&lmin=250&lmax=260").state);
    expect(lr.every((r) => r.length >= 250 && r.length <= 260)).toBe(true);
  });
});

describe("sorting", () => {
  const all = rows();
  it("is stable, numeric for numbers, and puts missing values last in both directions", () => {
    for (const dir of ["asc", "desc"] as const) {
      const s = sortRows(all, "membership_score", dir);
      const vals = s.map((r) => r.membership_score);
      const firstNull = vals.findIndex((v) => v === null);
      if (firstNull >= 0) expect(vals.slice(firstNull).every((v) => v === null)).toBe(true);
      const nums = vals.filter((v): v is number => v !== null);
      for (let i = 1; i < nums.length; i++) expect(dir === "asc" ? nums[i] >= nums[i - 1] : nums[i] <= nums[i - 1]).toBe(true);
    }
    const byLen = sortRows(all, "length", "asc");
    for (let i = 1; i < byLen.length; i++) {
      if (byLen[i].length === byLen[i - 1].length) expect(byLen[i]._i).toBeGreaterThan(byLen[i - 1]._i);
    }
    expect(sortRows(all, "", "asc")).toBe(all);
  });
});

describe("unique=1 structure and publication filters look at every source entry of the record", () => {
  const all = rows();
  const P1 = (q: string) => applyFilters(all, parseBrowse(new URLSearchParams(q)).state);
  const accs = (q: string) => new Set(P1(q).map((r) => r.mrdb_acc));
  it("pdb=1 gives the 57 records with a PDB entry (Statistics, Structures)", () => {
    expect(P1("group=all&eng=1&unique=1&pdb=1").length).toBe(57);
    expect(P1("group=all&eng=1&unique=1&pdb=1").length).toBe(mv(summary(), "records_with_pdb"));
    expect(P1("group=all&unique=1&pdb=1").length).toBe(mv(summary(), "records_with_pdb_counted"));
    expect(accs("group=all&eng=1&unique=1&pdb=1")).toContain("MRDB001659");
    expect(accs("group=all&eng=1&unique=1&pdbid=8ANQ")).toContain("MRDB001838");
  });
  it("afdb=1 gives the 4,293 records with an AlphaFold DB model; afdb=0 the rest", () => {
    expect(P1("group=all&eng=1&unique=1&afdb=1").length).toBe(4293);
    expect(P1("group=all&eng=1&unique=1&afdb=1").length).toBe(mv(summary(), "records_with_afdb"));
    expect(P1("group=all&unique=1&afdb=1").length).toBe(mv(summary(), "records_with_afdb_counted"));
    expect(P1("group=all&eng=1&unique=1&afdb=0").length).toBe(5299 - 4293);
  });
  it("pub=1 includes records whose supporting links are on an assayed sibling", () => {
    const want = new Set(all.filter((r) => r.n_support_links > 0).map((r) => r.mrdb_acc));
    const got = accs("group=all&eng=1&unique=1&pub=1");
    expect(got).toEqual(want);
    expect(got).toContain("MRDB001659");
    expect(got).toContain("MRDB001838");
  });
  it("without unique=1 the filters stay per source entry", () => {
    expect(P1("group=all&eng=1&pdb=1").length).toBe(all.filter((r) => r.n_pdb > 0).length);
  });
});

describe("unique=1 shows, sorts and exports the record-level structure and publication links", () => {
  const all = rows();
  const sel = (q: string) => applyFilters(all, parseBrowse(new URLSearchParams(q)).state);
  it("MRDB001659: the representative H2F487 is listed with 6GYH and the 2 supporting links of I0YUS5", () => {
    const list = sel("group=all&eng=1&unique=1&pdbid=6GYH&pub=1");
    expect(list.map((r) => [r.mrdb_acc, r.source_acc])).toEqual([["MRDB001659", "H2F487"]]);
    const x = recordLinks(all).get("MRDB001659")!;
    expect([...x.pdbIds]).toEqual(["6GYH"]);
    expect([x.nPdb, x.nSupport, x.pdbSources, x.pubSources]).toEqual([1, 2, ["I0YUS5"], ["I0YUS5"]]);
    expect([list[0].n_pdb, list[0].n_support_links]).toEqual([0, 0]); // the per-entry fields stay the representative's
    const tsv = toTSV(list, recordLinks(all)).split("\n");
    const head = tsv[0].split("\t");
    const row = Object.fromEntries(head.map((h, i) => [h, tsv[1].split("\t")[i]]));
    expect(head.slice(-RECORD_TSV_COLUMNS.length)).toEqual([...RECORD_TSV_COLUMNS]);
    expect([row.source_acc, row.n_pdb, row.pdb_ids, row.n_support_links]).toEqual(["H2F487", "0", "", "0"]);
    expect([row.record_n_pdb, row.record_pdb_ids, row.record_pdb_sources, row.record_n_support_links, row.record_support_sources])
      .toEqual(["1", "6GYH", "I0YUS5", "2", "I0YUS5"]);
  });
  it("sorting by PDB, AlphaFold DB or publications uses the record-level values", () => {
    const links = recordLinks(all);
    const list = sel("group=all&eng=1&unique=1");
    for (const [key, val] of [["n_pdb", (a: string) => links.get(a)!.nPdb], ["n_support_links", (a: string) => links.get(a)!.nSupport],
      ["has_afdb", (a: string) => (links.get(a)!.afdb ? 1 : 0)]] as const) {
      const v = sortRows(list, key, "desc", links).map((r) => val(r.mrdb_acc));
      expect(v).toEqual([...v].sort((a, b) => b - a));
    }
    // record-level afdb sort puts the 9 records whose model is only on a sibling with the other 4,284 records
    const byAfdb = sortRows(list, "has_afdb", "desc", links).slice(0, 4293);
    expect(byAfdb.every((r) => links.get(r.mrdb_acc)!.afdb)).toBe(true);
    expect(byAfdb.filter((r) => !r.has_afdb).length).toBe(9);
  });
  it("without unique=1 the TSV keeps the per-entry columns only", () => {
    expect(toTSV(sel("group=all&pdbid=6GYH")).split("\n")[0].split("\t")).not.toContain("record_pdb_ids");
  });
});
