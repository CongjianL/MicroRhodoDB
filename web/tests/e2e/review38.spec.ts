/**
 * PR #38 second review: record-level calls and tree positions on record pages (ADR 0005), record-mode Browse cells
 * and TSV, unit labels, subclade E1 counts and the historical policy text.
 */
import { readFileSync } from "node:fs";
import { expect, test } from "./fixtures";

test.describe("record page: the call and the tree position belong to the record", () => {
  test("H2F487 and I0YUS5 show one call for MRDB001659 and name the assayed source entry", async ({ page, watch }) => {
    for (const acc of ["H2F487", "I0YUS5"]) {
      await page.goto(`#/record/${acc}?section=evidence`);
      await expect(page.getByTestId("ev-call-heading")).toHaveText("Call for MRDB001659 (this sequence)");
      await expect(page.getByTestId("ev-basis")).toContainText("experimental:this_protein");
      await expect(page.getByTestId("ev-assayed")).toContainText("assayed: I0YUS5");
      if (acc === "H2F487") await expect(page.getByTestId("ev-assayed")).toContainText("H2F487 itself has no experimental measurement");
      else await expect(page.getByTestId("ev-assayed")).not.toContainText("itself has no experimental measurement");
      await page.goto(`#/record/${acc}`);
      const scope = page.getByTestId("sources-scope");
      await expect(scope).toContainText("belong to the record (MRDB001659) and are shared by all its source entries");
      await expect(scope).toContainText("Organism, taxonomy, publications, measurements and structures belong to each source entry");
    }
    expect(watch.errors).toEqual([]);
  });

  test("A0ABU4D370 (MRDB005134) is not a tip; the record takes its position from the representative tip A0ABU4B2X0", async ({ page, watch }) => {
    await page.goto("#/record/A0ABU4D370?section=phylogeny");
    await expect(page.getByTestId("ph-assigned-via")).toContainText("Reference tip A0ABU4B2X0");
    await expect(page.getByTestId("ph-tip")).toContainText("A0ABU4D370 is not a tip; the record takes its position from reference tip A0ABU4B2X0");
    await expect(page.getByTestId("placement-none")).toContainText("A0ABU4B2X0 is a tip of the reference tree");
    for (const id of ["ph-tip", "ph-assigned-via", "placement-table"]) await expect(page.getByTestId(id)).not.toContainText(/placed onto|EPA-ng placement/);
    await expect(page.getByTestId("mini-tree-explorer")).toHaveAttribute("href", /tip=A0ABU4B2X0/);
    await expect(page.getByTestId("record-own-tip-link")).toHaveCount(0);
    await page.getByTestId("mini-tree-explorer").click();
    await expect(page.getByTestId("info-tip")).toHaveAttribute("data-acc", "A0ABU4B2X0");
    expect(watch.errors).toEqual([]);
  });

  test("MRDB001838 takes its position from the tip A0A411LJN5, which is not its representative A0A0C9NB29", async ({ page, watch }) => {
    for (const [acc, own] of [["A0A0C9NB29", "No"], ["A0A411LJN5", "Yes"]]) {
      await page.goto(`#/record/${acc}?section=phylogeny`);
      await expect(page.getByTestId("ph-assigned-via")).toContainText("Reference tip A0A411LJN5");
      await expect(page.getByTestId("ph-assigned-via")).toContainText("a source entry with the same sequence");
      await expect(page.getByTestId("ph-tip")).toContainText(own);
      await expect(page.getByTestId("placement-none")).toContainText("A0A411LJN5 is a tip of the reference tree");
      await expect(page.getByTestId("mini-tree-explorer")).toHaveAttribute("href", /tip=A0A411LJN5/);
    }
    expect(watch.errors).toEqual([]);
  });

  test("a record with two tips keeps the representative's; the other source entry links to its own", async ({ page, watch }) => {
    await page.goto("#/record/A0ABW8X909?section=phylogeny");
    await expect(page.getByTestId("ph-assigned-via")).toContainText("Reference tip A0A8S9SVI8");
    await expect(page.getByTestId("ph-assigned-via")).toContainText("the representative source entry");
    await expect(page.getByTestId("ph-tip")).toContainText("the record assignment comes from reference tip A0A8S9SVI8");
    await expect(page.getByTestId("record-own-tip-link")).toHaveAttribute("href", /tip=A0ABW8X909/);
    await expect(page.getByTestId("mini-tree-own-tip")).toHaveAttribute("href", /tip=A0ABW8X909/);
    expect(watch.errors).toEqual([]);
  });
});

test.describe("Browse record mode and unit labels", () => {
  test("unique=1&pdbid=6GYH&pub=1 shows MRDB001659 with 6GYH and the 2 supporting links of I0YUS5; the TSV has them", async ({ page, watch }) => {
    await page.goto("#/browse?group=all&eng=1&unique=1&pdbid=6GYH&pub=1");
    await expect(page.getByTestId("browse-count")).toHaveText("1");
    const row = page.getByTestId("results-table").locator("tbody tr");
    await expect(row).toHaveCount(1);
    await expect(row).toContainText("MRDB001659");
    await expect(row.getByTestId("cell-pdb")).toContainText("6GYH");
    await expect(row.getByTestId("cell-pdb")).toContainText("on I0YUS5");
    await page.getByRole("button", { name: "Columns" }).click();
    await page.getByLabel("Supporting publications").check();
    await expect(row.getByTestId("cell-support")).toContainText("2");
    await expect(row.getByTestId("cell-support")).toContainText("on I0YUS5");
    await page.getByRole("button", { name: "Download" }).click();
    const [d] = await Promise.all([page.waitForEvent("download"), page.getByTestId("export-tsv").click()]);
    const lines = readFileSync((await d.path())!, "utf8").split("\n");
    const head = lines[0].split("\t");
    const cell = (c: string) => lines[1].split("\t")[head.indexOf(c)];
    expect(lines.length).toBe(3);
    expect([cell("mrdb_acc"), cell("source_acc"), cell("record_pdb_ids"), cell("record_pdb_sources"), cell("record_n_support_links"), cell("record_support_sources")])
      .toEqual(["MRDB001659", "H2F487", "6GYH", "I0YUS5", "2", "I0YUS5"]);
    expect(watch.errors).toEqual([]);
  });

  test("the All tab and the table caption name the unit", async ({ page }) => {
    await page.goto("#/browse?group=all");
    const all = page.getByTestId("group-tabs").locator('[data-group="all"]');
    await expect(all).toContainText("All source entries");
    await expect(all).toContainText("5,460");
    await expect(page.getByTestId("results-table").locator("caption")).toContainText("matching source entries");
    await page.goto("#/browse?group=all&unique=1");
    await expect(all).toContainText("All records");
    await expect(all).toContainText("5,293");
    await expect(page.getByTestId("results-table").locator("caption")).toContainText("5293 matching records");
  });
});

test.describe("clade pages, Structures and Methods", () => {
  test("clade labels: tips in the corpus vs records assigned via a tip; subclades show counted E1 records", async ({ page }) => {
    await page.goto("#/clade/MR_CLD5_018");
    await expect(page.getByTestId("clade-ntips")).toContainText("83 in the v2.1.0 corpus");
    await expect(page.getByTestId("clade-formal-summary")).toContainText("82 records assigned via a reference tip");
    await expect(page.getByTestId("clade-formal")).toContainText("Records assigned via a reference tip");
    await expect(page.getByTestId("clade-ne1")).toContainText("14");
    await page.goto("#/clade/MR_CLD5_018.02");
    await expect(page.getByTestId("clade-ne1")).toContainText("2");
    await expect(page.getByTestId("clade-consensus-ne1")).toContainText("2");
    await expect(page.getByTestId("clade-e1-excluded")).toHaveCount(0);
  });

  test("Structures names linked source entries", async ({ page }) => {
    await page.goto("#/structures");
    await expect(page.getByTestId("pdb-table").locator("thead")).toContainText("Linked source entries");
    await expect(page.getByTestId("pdb-table").locator("thead")).not.toContainText("Linked records");
  });

  test("Methods quotes the historical policy text next to a plain summary", async ({ page }) => {
    await page.goto("#/methods");
    await expect(page.getByTestId("methods-policy-source")).toContainText("Historical policy text from the v1.6.0 release metadata");
    await expect(page.getByTestId("methods-conflict-rule")).toContainText("sensory_like motif conflicts only with pump calls");
    await expect(page.getByTestId("methods-engineered-policy")).toContainText("E1 extended to the wild-type entry");
    await expect(page.getByTestId("methods-watchlist-caveat")).toContainText("632/557");
  });
});

test.describe("release date: the publication day, with the database build date shown apart", () => {
  test("Home, footer, About and Citation show CITATION.cff date-released; footer and About show Database built 2026-12-20", async ({ page, watch }) => {
    const released = /^date-released:\s*"?(\d{4}-\d{2}-\d{2})"?\s*$/m.exec(readFileSync("../CITATION.cff", "utf8"))![1];
    await page.goto("#/");
    await expect(page.getByTestId("release-line")).toContainText(`Data release v2.1.0 (${released})`);
    await expect(page.getByTestId("footer-release")).toContainText(`v2.1.0 (${released})`);
    await expect(page.getByTestId("footer-database-built")).toHaveText("Database built 2026-12-20");
    await page.goto("#/about");
    await expect(page.getByText(`Release v2.1.0 (${released})`)).toBeVisible();
    await expect(page.getByTestId("about-database-built")).toHaveText("Database built 2026-12-20");
    await page.goto("#/citation");
    await expect(page.getByTestId("cite-fields")).toContainText(`Date released${released}`);
    expect(watch.errors).toEqual([]);
  });
});
