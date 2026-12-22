/**
 * PR-5 / Gate G5: Statistics, Evidence, Structures, Watchlist, Search, Downloads, Methods, Citation, Help.
 * Chart totals reconcile with the release, the watchlist is isolated, search golden cases hold, and no
 * page claims to compute the official membership score.
 */
import { expect, test } from "./fixtures";
import { mockStructures, molstarChunk } from "./structureMocks";
import { databaseFiles, referenceSetLabel, referenceSets, structureAssets } from "../../src/data/downloadCatalog";
import { fmtBytes } from "../../src/lib/citation";

const SECTIONS = ["statistics", "evidence", "structures", "watchlist", "search", "downloads", "methods", "citation", "help"];

test.describe("PR-5 section pages", () => {
  test("every section page renders an h1 and never claims to be the official classifier", async ({ page, watch }) => {
    for (const p of SECTIONS) {
      await page.goto(`#/${p}`);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await page.waitForLoadState("networkidle");
      const text = (await page.locator("main").innerText()).toLowerCase();
      expect(text, `${p} claims an official classification`).not.toMatch(/official (membership )?classifier(?! is)|computes the official membership score/);
    }
    expect(molstarChunk(watch)).toEqual([]);
  });

  test("Statistics: frozen denominators and 12/12 runtime reconciliation", async ({ page, watch }) => {
    await page.goto("#/statistics");
    await expect(page.getByTestId("stat-records-total")).toContainText("5,299");
    await expect(page.getByTestId("stat-records-total")).toContainText("5,466 UniProtKB source entries");
    await page.waitForLoadState("networkidle");
    const before = watch.dataFiles().filter((f) => f === "records-index.json");
    await expect(page.getByTestId("stat-records-counted")).toContainText("5,292");
    await expect(page.getByTestId("stat-mrdb")).toContainText("5,299");
    await page.getByTestId("load-recount").click();
    await expect(page.getByTestId("recon-status")).toContainText("12 of 12", { timeout: 30_000 });
    expect(watch.dataFiles()).toContain("records-index.json");
    expect.soft(before, "records index fetched before the recount was requested").toEqual([]);
    await expect(page.getByTestId("crosstab-total")).toContainText("5,292");
  });

  test("Evidence: E1 counted 117 vs total 120 records (engineered toggle)", async ({ page }) => {
    await page.goto("#/evidence");
    await expect(page.getByTestId("e1-row-count")).toContainText("117");
    await page.getByTestId("e1-include-engineered").check();
    await expect(page.getByTestId("e1-row-count")).toContainText("120");
  });

  test("Evidence: explorer and conflicts count records (117 = crosstab cell, 5,292 counted, 490 conflicts)", async ({ page }) => {
    await page.goto("#/evidence?level=E1&basis=experimental%3Athis_protein");
    await expect(page.getByTestId("ev-records-count")).toContainText("117 counted records at E1");
    const table = page.getByTestId("ev-records-table");
    // Records whose representative has no publication links show those of the assayed sibling (I0YUS5, A0A411LJN5).
    // 50 records a page, in accession order: MRDB001659 is on the first page and MRDB001838 on the second
    for (const [acc, entry, next] of [["MRDB001659", "H2F487", false], ["MRDB001838", "A0A0C9NB29", true]] as const) {
      if (next) await page.getByRole("navigation", { name: "Pagination" }).first().getByRole("button", { name: "Next" }).click();
      const row = table.locator("tr", { hasText: acc });
      await expect(row).toContainText(entry);
      await expect(row.getByRole("link", { name: /^PMID|^DOI/ }).first()).toBeVisible();
    }
    await page.goto("#/evidence");
    await expect(page.getByTestId("ev-records-count")).toContainText("5,292 counted records");
    await expect(page.getByTestId("crosstab-basis")).toContainText("5,292");
    await expect(page.getByTestId("conflict-all")).toHaveText("All (490)");
  });

  test("Structures: release provenance warning; Mol* loads only on click", async ({ page, watch }) => {
    const log = await mockStructures(page);
    await page.goto("#/structures");
    await expect(page.getByTestId("pdb-table")).toBeVisible();
    await page.getByTestId("tab-release").click();
    await expect(page.getByTestId("release-models")).toBeVisible();
    await expect(page.getByTestId("release-provenance-warning").first()).toBeVisible();
    await page.getByTestId("tab-pdb").click();
    await page.waitForLoadState("networkidle");
    expect(molstarChunk(watch), "Mol* must not load before the click").toEqual([]);
    expect(log.hits).toEqual([]);
    await page.getByTestId("pdb-filter-q").fill("5ZIM");
    await page.getByTestId("view-pdb-5ZIM").click();
    await expect(page.getByTestId("structure-viewer")).toBeVisible();
    await expect(page.getByTestId("structure-viewer")).toHaveAttribute("data-phase", "ready", { timeout: 60_000 });
    expect(molstarChunk(watch).length).toBe(1);
    expect(log.hits[0]).toMatch(/5zim/i);
  });

  test("Watchlist: isolated, 181 candidates, no membership/evidence columns", async ({ page, watch }) => {
    await page.goto("#/watchlist");
    await expect(page.getByTestId("watchlist-isolation")).toContainText(/not admitted/i);
    await expect(page.getByTestId("wl-count")).toContainText("181");
    const headers = (await page.getByTestId("wl-table").locator("th").allInnerTexts()).join(" | ").toLowerCase();
    expect(headers).not.toMatch(/membership|evidence|mrdb accession/);
    expect(watch.dataFiles().filter((f) => /^records-index\.json$|^records\//.test(f))).toEqual([]);
  });

  test("Text search: accession and PDB golden cases", async ({ page }) => {
    await page.goto("#/search?q=P02945");
    await expect(page.getByTestId("text-hit-P02945")).toBeVisible();
    await page.goto("#/search?q=1C3W");
    await expect(page.getByTestId("text-hit-P02945")).toBeVisible();
    await expect(page.getByTestId("text-hit-P02945").locator("[data-field]")).toHaveAttribute("data-field", /pdb/);
  });

  test("Sequence search: worker example, validation codes, cancel, not-a-classifier notice", async ({ page }) => {
    await page.goto("#/search?mode=sequence");
    await expect(page.getByTestId("seq-not-classifier")).toContainText("does not compute the official membership score");
    await page.getByTestId("seq-example").click();
    await expect(page.getByTestId("seq-input")).not.toHaveValue("");
    await page.getByTestId("seq-run").click();
    const top = page.getByTestId("seq-hit-1");
    await expect(top).toBeVisible({ timeout: 90_000 });
    await expect(top).toHaveAttribute("data-acc", "P02945");
    await expect(top).toHaveAttribute("data-identity", "1");

    const cases: [string, string][] = [
      ["MKLLV", "too_short"],
      ["ACGTACGTACGTACGTACGTACGTACGTACGTACGTACGT", "nucleotide"],
      [">a\nMKVLLAGLLLAAGSALAQNGT\n>b\nMKVLLAGLLLAAGSALAQNGT", "multi_record"],
      ["M".repeat(5001), "too_long"],
    ];
    for (const [seq, code] of cases) {
      await page.getByTestId("seq-input").fill(seq);
      await page.getByTestId("seq-run").click();
      await expect(page.getByTestId("seq-invalid").locator("[data-code]")).toHaveAttribute("data-code", code);
    }
    // Hold the fresh worker's corpus request so cancellation is independent of search speed.
    await page.reload();
    await page.context().route("**/sequences/corpus.fasta", () => {});
    await page.getByTestId("seq-example").click();
    await expect(page.getByTestId("seq-input")).not.toHaveValue("");
    await page.getByTestId("seq-run").click();
    await page.getByTestId("seq-cancel").click();
    await expect(page.getByTestId("seq-cancelled")).toBeVisible();
  });

  test("Downloads groups discovery assets and fits a 390 px viewport", async ({ page, watch }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("#/downloads");
    const repo = "https://github.com/CongjianL/MicroRhodoDB";
    const database = page.getByTestId("dl-database");
    const identify = page.getByTestId("dl-identify");
    const structures = page.getByTestId("dl-structures");
    const tree = page.getByTestId("dl-tree");
    const checksums = page.getByTestId("dl-checksums");
    await expect(page.locator("main section h2")).toHaveText(["Database", "Discovery kit", "Structures", "Phylogenetic tree"]);
    await expect(database.locator("li > div:first-child a")).toHaveText(databaseFiles.map(f => f.label));
    for (const file of databaseFiles) {
      const path = `v2.2.0/${file.path.split("/").pop()}`;
      await expect(database.getByRole("link", { name: file.label, exact: true })).toHaveAttribute("href", `${repo}/releases/download/${path}`);
      await expect(database.getByRole("link", { name: `Mirror for ${file.label}`, exact: true })).toHaveAttribute("href", `https://microrhododb.org/downloads/${path}`);
    }
    await expect(database).toContainText("pip install microrhododb==2.2.0");
    await expect(structures.locator("li > div:first-child a")).toHaveText([
      "Structure index (v1.7.0 snapshot)", "Experimental structures archive (v1.7.0 snapshot)", "AlphaFold fetch script",
    ]);
    for (const file of structureAssets) {
      const asset = `v1.7.0/${file.name}`;
      const link = page.getByRole("link", { name: file.label, exact: true });
      await expect(link).toHaveAttribute("href", `${repo}/releases/download/${asset}`);
      await expect(page.getByRole("listitem").filter({ has: link })).toContainText(fmtBytes(file.bytes));
      await expect(page.getByRole("link", { name: `Mirror for ${file.label}`, exact: true })).toHaveAttribute("href", `https://microrhododb.org/downloads/${asset}`);
    }
    await expect(structures.getByRole("link", { name: "CC BY 4.0" })).toHaveAttribute("href", "https://creativecommons.org/licenses/by/4.0/");
    await expect(identify.getByRole("link", { name: "Identify sequences online" })).toHaveAttribute("href", "#/identify");
    const sets = identify.getByRole("table", { name: "Reference sets" });
    await expect(sets.getByRole("rowheader")).toHaveText(["E1", "E1–E2", "E1–E3", "E1–E4", "E1–E5"]);
    for (const { level, records, bytes } of referenceSets) {
      const label = referenceSetLabel(level);
      const row = sets.getByRole("row").filter({ has: page.getByRole("link", { name: `Download ${label} FASTA`, exact: true }) });
      const asset = `v2.2.0/mrdb-reference-set_v2.2.0_${level}.faa`;
      await expect(row.getByRole("cell").first()).toHaveText(records.toLocaleString("en-US"));
      await expect(row).toContainText(fmtBytes(bytes));
      await expect(row.getByRole("link", { name: `Download ${label} FASTA`, exact: true })).toHaveAttribute("href", `${repo}/releases/download/${asset}`);
      await expect(row.getByRole("link", { name: `Mirror for ${label} FASTA`, exact: true })).toHaveAttribute("href", `https://microrhododb.org/downloads/${asset}`);
    }
    await expect(tree.getByRole("link", { name: "Reference tree (Newick)" })).toHaveAttribute("href", `${repo}/raw/v2.2.0/refpkg/MR_RT_005/tree/MR_RT_005.rooted.treefile`);
    await expect(checksums.getByRole("link", { name: "BINARIES.md", exact: true })).toHaveAttribute("href", `${repo}/blob/v2.2.0/BINARIES.md`);
    await expect(checksums.getByRole("link", { name: "GitHub releases", exact: true })).toHaveAttribute("href", `${repo}/releases`);
    await expect(page.getByTestId("dl-license")).toContainText("CC BY 4.0");
    await expect(page.locator('main a[href*="export_manifest.json"]')).toHaveCount(0);
    await expect(page.getByRole("heading", { name: /Repository documents and tools|Website data files|Long-term availability|Release files|Reference package MR_RT_005/ })).toHaveCount(0);
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
    expect(watch.dataFiles().filter((f) => f === "export_manifest.json")).toEqual([]);
  });

  test("Citation: no DOI minted; BibTeX cites the dataset version from CITATION.cff", async ({ page }) => {
    await page.goto("#/citation");
    await expect(page.getByTestId("cite-doi")).toContainText("none minted");
    const bib = await page.getByTestId("cite-bibtex").innerText();
    // From v2.0.0 the dataset release and the website software share one number (now 2.2.0).
    expect(bib).toContain("version = {2.2.0}");
    expect(bib).toMatch(/^@misc\{li_microrhododb_220_2026,/);
    expect(bib).not.toMatch(/doi\s*=/);
  });
});
