import { describe, expect, it } from "vitest";
import { canonicalRedirect, earlierCladeId, href, parseHash, routeForQuery, routeTitle } from "../../src/app/routes";

describe("parseHash", () => {
  it("maps root and empty hashes to Home (legacy root #/ now opens Home)", () => {
    for (const h of ["", "#", "#/", "/"]) expect(parseHash(h)).toEqual({ name: "home" });
  });
  it("keeps legacy record deep links (MRDB and source accessions)", () => {
    expect(parseHash("#/record/MRDB000001")).toMatchObject({ name: "record", accession: "MRDB000001" });
    expect(parseHash("#/record/P02945")).toMatchObject({ name: "record", accession: "P02945" });
    expect(parseHash("#/record/P02945%20")).toMatchObject({ name: "record", accession: "P02945" });
    expect(parseHash("#/record/p02945")).toMatchObject({ name: "record", accession: "P02945" });
    expect(parseHash("#/record/")).toMatchObject({ name: "not-found" });
  });
  it("parses Browse queries", () => {
    const r = parseHash("#/browse?evidence=E1&group=all");
    expect(r.name).toBe("browse");
    if (r.name === "browse") {
      expect(r.params.get("evidence")).toBe("E1");
      expect(r.params.get("group")).toBe("all");
    }
    expect(parseHash("#/browse/x")).toMatchObject({ name: "not-found" });
  });
  it("routes About, clades, section pages and unknown paths", () => {
    expect(parseHash("#/about")).toEqual({ name: "about" });
    expect(parseHash("#/clade/MR_CLD3_017")).toEqual({ name: "clade", cladeId: "MR_CLD3_017" });
    // PR-4: Phylogeny is a real page now (no longer planned); #/clade without an id opens it.
    const ph = parseHash("#/phylogeny?layout=radial&tip=QBQ84355");
    expect(ph.name).toBe("phylogeny");
    if (ph.name === "phylogeny") {
      expect(ph.params.get("layout")).toBe("radial");
      expect(ph.params.get("tip")).toBe("QBQ84355");
    }
    expect(parseHash("#/clade")).toMatchObject({ name: "phylogeny" });
    expect(parseHash("#/phylogeny/x")).toMatchObject({ name: "not-found" });
    expect(parseHash(href.phylogeny("clade=MR_CLD3_017"))).toMatchObject({ name: "phylogeny" });
    expect(routeTitle({ name: "phylogeny", params: new URLSearchParams() })).toBe("Phylogeny - MicroRhodoDB");
    // PR-5: all section pages are real pages (no "planned" route remains); query strings are kept as params.
    for (const p of ["structures", "search", "downloads", "statistics", "evidence", "watchlist", "methods", "citation", "help"]) {
      const r = parseHash(`#/${p}`);
      expect(r).toMatchObject({ name: "section", page: p });
      if (r.name === "section") expect([...r.params.keys()]).toEqual([]);
      expect(parseHash(`#/${p}/extra`)).toMatchObject({ name: "not-found" });
    }
    const sr = parseHash("#/search?mode=sequence");
    expect(sr).toMatchObject({ name: "section", page: "search" });
    if (sr.name === "section") expect(sr.params.get("mode")).toBe("sequence");
    expect(parseHash("#/novel")).toMatchObject({ name: "section", page: "watchlist" });
    expect(parseHash("#/nonsense")).toMatchObject({ name: "not-found" });
    expect(parseHash("#/about/extra/deep")).toMatchObject({ name: "not-found" });
  });
  it("redirects legacy #/novel to #/watchlist", () => {
    expect(canonicalRedirect("#/novel")).toBe("#/watchlist");
    expect(canonicalRedirect("#/novel?x=1")).toBe("#/watchlist");
    expect(canonicalRedirect("#/browse")).toBeNull();
  });
  it("href builders round-trip through parseHash", () => {
    expect(parseHash(href.record("MRDB000011"))).toMatchObject({ name: "record", accession: "MRDB000011" });
    expect(parseHash(href.clade("MR_CLD3_B01"))).toEqual({ name: "clade", cladeId: "MR_CLD3_B01" });
    expect(parseHash(href.home())).toEqual({ name: "home" });
    expect(routeTitle({ name: "section", page: "search", params: new URLSearchParams() })).toBe("Search - MicroRhodoDB");
    expect(routeTitle({ name: "section", page: "evidence", params: new URLSearchParams() })).not.toMatch(/planned/i);
  });
  it("preserves section query parameters and accepts only URL-safe 32-character job IDs", () => {
    const identify = parseHash("#/identify?tab=example");
    expect(identify).toEqual({ name: "section", page: "identify", params: new URLSearchParams("tab=example") });
    const id = "aB_01-XYZ".padEnd(32, "x");
    const job = parseHash(href.identifyJob(id));
    expect(job).toEqual({ name: "identify-job", id, tab: "overview", params: new URLSearchParams() });
    expect(routeTitle(job)).toBe("Identification results - MicroRhodoDB");
    for (const invalid of ["", id.slice(1), id + "x", id.slice(1) + "%", id.slice(1) + "/", id + "\n", id + "/extra"]) {
      expect(parseHash(href.identifyJob(invalid))).toEqual({ name: "not-found", path: "/identify/job" });
    }
    for (const malformed of [`#/identify/job//${id}`, `#/identify/job/${id}/`, `#/identify/job/%61${id.slice(1)}`,
      `#/identify/job/${id}/extra`, `#/identify/job%2F${id}`,
      `#/identify%2Fjob/${id}`]) {
      expect(parseHash(malformed)).toEqual({ name: "not-found", path: "/identify/job" });
    }
  });
  it("accepts canonical result subroutes and their supported query strings", () => {
    const id = "aB_01-XYZ".padEnd(32, "x");
    const base = href.identifyJob(id);
    const params = new URLSearchParams("q=large+batch&page=2");
    expect(parseHash(href.identifyJob(id, params))).toEqual({ name: "identify-job", id, tab: "overview", params });
    expect(parseHash(href.identifyQuery(id, 500))).toEqual({ name: "identify-job", id, tab: "query", index: 500 });
    expect(parseHash(href.identifyNearest(id, params))).toEqual({ name: "identify-job", id, tab: "nearest", params });
    expect(parseHash(href.identifyParameters(id))).toEqual({ name: "identify-job", id, tab: "parameters" });
    for (const suffix of ["/query", "/query/0", "/query/01", "/query/-1", "/query/9007199254740992", "/query/1e2",
      "/query/%31", "/query/1?x=1", "/query/1/extra", "/query//1", "/%6earest", "/nearest/", "/parameters?x=1"]) {
      expect(parseHash(base + suffix)).toEqual({ name: "not-found", path: "/identify/job" });
    }
  });
  it("requires the canonical Identify jobs path", () => {
    expect(parseHash(href.identifyJobs())).toEqual({ name: "identify-jobs" });
    for (const malformed of ["#/identify/jobs/", "#/identify//jobs", "#/identify/jobs?tab=example",
      "#/identify/jobs/extra", "#/identify/%6aobs", "#/identify%2fjobs"]) {
      expect(parseHash(malformed)).toMatchObject({ name: "not-found" });
    }
  });
});

describe("record deep links (PR-3)", () => {
  it("carries the query string (section, structure) as params", () => {
    const r = parseHash("#/record/MRDB000001?section=experimental&structure=pdb:5ZIM");
    expect(r.name).toBe("record");
    if (r.name === "record") {
      expect(r.accession).toBe("MRDB000001");
      expect(r.params.get("section")).toBe("experimental");
      expect(r.params.get("structure")).toBe("pdb:5ZIM");
    }
    const bare = parseHash("#/record/MRDB000001");
    if (bare.name === "record") expect([...bare.params.keys()]).toEqual([]);
  });
  it("rewrites lower-case well-formed accessions to upper case, keeping the query", () => {
    expect(canonicalRedirect("#/record/mrdb000001")).toBe("#/record/MRDB000001");
    expect(canonicalRedirect("#/record/p02945?section=sequence")).toBe("#/record/P02945?section=sequence");
    expect(canonicalRedirect("#/record/MRDB000001")).toBeNull();
    expect(canonicalRedirect("#/record/not-an-id")).toBeNull();
  });
  it("href.record appends a query without a duplicate '?'", () => {
    expect(href.record("MRDB000001", "section=phylogeny")).toBe("#/record/MRDB000001?section=phylogeny");
    expect(href.record("MRDB000001", "?section=phylogeny")).toBe("#/record/MRDB000001?section=phylogeny");
    expect(href.record("MRDB000001")).toBe("#/record/MRDB000001");
  });
});

describe("routeForQuery (universal search)", () => {
  it("opens record routes for MRDB and UniProt accessions (case-insensitive)", () => {
    expect(routeForQuery("MRDB000001")).toBe("#/record/MRDB000001");
    expect(routeForQuery(" p02945 ")).toBe("#/record/P02945");
    expect(routeForQuery("A0A135LS53")).toBe("#/record/A0A135LS53");
  });
  it("opens Browse over all records (engineered included) for everything else", () => {
    expect(routeForQuery("1C3W")).toBe("#/browse?group=all&eng=1&pdbid=1C3W");
    expect(routeForQuery("mr_cld5_017")).toBe("#/browse?group=all&eng=1&clade=MR_CLD5_017");
    expect(routeForQuery("MR_CLD5_017.01")).toBe("#/browse?group=all&eng=1&sub=MR_CLD5_017.01");
    expect(routeForQuery("halobacterium")).toBe("#/browse?group=all&eng=1&q=halobacterium");
    expect(routeForQuery("")).toBe("#/browse");
  });
  it("opens the page of an earlier clade, which names its successors", () => {
    expect(routeForQuery("mr_cld3_017")).toBe("#/clade/MR_CLD3_017");
    expect(routeForQuery("MR_CLD3_017.01")).toBe("#/clade/MR_CLD3_017.01");
    expect(earlierCladeId(" mr_cld3_b01 ")).toBe("MR_CLD3_B01");
    for (const q of ["MR_CLD5_017", "MR_CLD3_17", "MR_CLD3", ""]) expect(earlierCladeId(q), q).toBeNull();
  });
  it("does not treat purely numeric 4-character strings as PDB IDs", () => {
    expect(routeForQuery("1234")).toBe("#/browse?group=all&eng=1&q=1234");
  });
});
