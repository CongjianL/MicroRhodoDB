/**
 * PR-4 Clade Explorer pages (#/clade/<id>): all 18 level-1 clades and 2 backbone groups, a subclade,
 * support in each tree search, the pages of the earlier MR_CLD3 clades, tips that are absent from
 * the corpus, and unknown ids. Values are compared with clades.json / explorer.json, not hard-coded.
 */
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { dataJson, expect, expectNoHorizontalOverflow, fmt, test } from "./fixtures";

const OUT = resolve(process.env.SCREENSHOT_DIR ?? "test-results/screenshots");

interface Clade {
  clade_id: string; kind?: string; n_tips_in_tree?: number; n_tips: number; n_records_confident?: number; n_records_tentative?: number; n_E1: number;
  support_audit: { sh_alrt_searches: (number | null)[]; ufboot_searches: (number | null)[]; searches_passed: number; meets_clade_rule: boolean };
}
interface Clades { level1: Clade[]; subclades: (Clade & { parent_clade_id: string })[] }

test.describe("Clade Explorer pages", () => {
  test("every level-1 clade and backbone group page renders its tips, subtree and support", async ({ page, watch }) => {
    test.setTimeout(180_000);
    await page.goto("#/about");
    const clades = await dataJson<Clades>(page, "clades.json");
    expect(clades.level1.length).toBe(20);
    for (const c of clades.level1) {
      await page.goto(`#/clade/${c.clade_id}`);
      const cp = page.getByTestId("clade-page");
      await expect(cp).toHaveAttribute("data-clade", c.clade_id);
      const n = c.n_tips_in_tree ?? c.n_tips;
      await expect(cp.getByTestId("clade-ntips")).toContainText(String(n));
      await expect(page.getByTestId("clade-tree-canvas")).toHaveAttribute("data-visible-leaves", String(n));
      await expect(page.getByTestId("clade-member")).toHaveCount(n);
      const a = c.support_audit;
      const list = (v: (number | null)[]) => v.map((x) => x ?? "\u2013").join(", ");
      await expect(cp.getByTestId("clade-support")).toContainText(`SH-aLRT ${list(a.sh_alrt_searches)} \u00b7 UFBoot ${list(a.ufboot_searches)}`);
      await expect(cp.getByTestId("clade-support")).toContainText(`passes in ${a.searches_passed} of 3 searches`);
      await expect(cp).toHaveAttribute("data-rule-met", "true");
      await expect(cp.getByTestId("clade-records")).toContainText(`${fmt(c.n_records_confident ?? 0)} / ${fmt(c.n_records_tentative ?? 0)}`);
    }
    expect(clades.level1.filter((c) => !c.support_audit.meets_clade_rule)).toEqual([]);
    expect(watch.errors).toEqual([]);
  });

  test("MR_CLD5_009: 2 subclades, 4 counted E1 records, formal assignments apart from placements", async ({ page, watch }) => {
    await page.goto("#/clade/MR_CLD5_009");
    const cp = page.getByTestId("clade-page");
    await expect(cp.getByTestId("clade-robustness")).toHaveText("None");
    await expect(cp.getByTestId("clade-subclades").locator("tbody tr")).toHaveCount(2);
    await expect(cp.getByTestId("clade-e1").locator("tbody tr")).toHaveCount(4);
    await expect(cp.getByTestId("clade-ne1")).toContainText("4");
    // formal assignments (tips + placements passing QC) are shown apart from the placement table
    await expect(cp.getByTestId("clade-formal-total")).toHaveText("877");
    await expect(cp.getByTestId("clade-formal-tips")).toHaveText("48");
    await expect(cp.getByTestId("clade-formal-placements")).toHaveText("829");
    await expect(cp.getByTestId("clade-placements-assigned").locator("td")).toHaveText(["assigned", "829", "458", "1,287"]);
    await expect(cp.getByTestId("clade-placements-failing-qc")).toContainText("tentative (distant_assigned) records");
    await expect(cp.getByTestId("clade-assignments")).toContainText("placements are never tips");
    await expect(cp.getByTestId("clade-placement-only")).toHaveCount(0);
    await expect(cp.getByTestId("sub-formal-MR_CLD5_009.02")).toHaveText("300");
    await expect(cp.getByTestId("sub-placed-MR_CLD5_009.02")).toContainText("439");
    await expect(cp.getByTestId("sub-placed-MR_CLD5_009.02")).toContainText("(278 / 161)");
    // subtree legend counts are those of the 48 tips below the MRCA
    const n = await cp.getByTestId("legend-ingroup").locator("li span.tabular-nums").allInnerTexts();
    expect(n.reduce((s, x) => s + Number(x), 0)).toBe(48);
    await expect(cp.getByTestId("legend-outgroup-title")).toHaveCount(0);
    // links into the explorer and Browse
    await expect(cp.getByTestId("clade-browse")).toHaveAttribute("href", /#\/browse\?.*clade=MR_CLD5_009/);
    await cp.getByTestId("clade-in-tree").click();
    await expect(page).toHaveURL(/#\/phylogeny\?.*clade=MR_CLD5_009/);
    await expect(page.getByTestId("tree-canvas")).toBeVisible();
    expect(watch.errors).toEqual([]);
  });

  test("MR_CLD5_018 passes in two of three searches; a dash marks a search without the branch", async ({ page, watch }) => {
    await page.goto("#/clade/MR_CLD5_018");
    const cp = page.getByTestId("clade-page");
    await expect(cp.getByTestId("clade-support")).toContainText("SH-aLRT 95.7, 95.4, 95.2 \u00b7 UFBoot 91, 98, 99");
    await expect(cp.getByTestId("clade-support")).toContainText("passes in 2 of 3 searches");
    await expect(cp.getByTestId("clade-robustness")).toContainText("caveat");
    await expect(cp.getByTestId("clade-earlier")).toContainText("MR_CLD3_");
    await page.goto("#/clade/MR_CLD5_014");
    await expect(cp.getByTestId("clade-support")).toContainText("SH-aLRT 93.6, 93.7, \u2013");
    expect(watch.errors).toEqual([]);
  });

  test("subclade page and backbone group pages", async ({ page, watch }) => {
    await page.goto("#/clade/MR_CLD5_009.01");
    const cp = page.getByTestId("clade-page");
    await expect(cp.getByTestId("clade-support")).toContainText("passes in 3 of 3 searches");
    await expect(page.getByTestId("clade-member")).toHaveCount(22);
    await expect(page.getByRole("navigation", { name: /breadcrumb/i }).getByRole("link", { name: "MR_CLD5_009" })).toBeVisible();

    for (const [id, total, placed] of [["MR_CLD5_B01", "22", "18"], ["MR_CLD5_B02", "90", "86"]]) {
      await page.goto(`#/clade/${id}`);
      await expect(cp).toHaveAttribute("data-clade", id);
      await expect(cp).toContainText(/backbone group/i);
      await expect(page.getByTestId("clade-member")).toHaveCount(4);
      await expect(cp.getByTestId("clade-formal-total")).toHaveText(total);
      await expect(cp.getByTestId("clade-placements-total")).toHaveText(placed);
      await expect(cp.getByTestId("clade-placements-failing-qc")).toHaveCount(0);
      await expect(cp.getByTestId("clade-placement-only")).toHaveCount(0);
    }
    expect(watch.errors).toEqual([]);
  });

  test("MR_CLD5_010 names the engineered E1 record excluded from the official count", async ({ page, watch }) => {
    await page.goto("#/clade/MR_CLD5_010");
    const cp = page.getByTestId("clade-page");
    await expect(cp.getByTestId("clade-e1").locator("tbody tr")).toHaveCount(10);
    await expect(cp.getByTestId("clade-ne1")).toContainText("9");
    await expect(cp.getByTestId("clade-consensus-ne1")).toContainText("9");
    const ex = cp.getByTestId("clade-e1-excluded");
    await expect(ex).toContainText("10 E1 records");
    await expect(ex).toContainText("9 are counts-eligible");
    await expect(ex).toContainText("A0A8X6EH36");
    await expect(ex).toContainText("MRDB003178");
    await expect(ex).toContainText("engineered");
    // the tip of MRDB001838 is a source entry with the representative's sequence
    await expect(cp.getByTestId("clade-e1").getByRole("link", { name: "reference tip" }).and(page.locator('[href="#/phylogeny?tip=A0A411LJN5"]'))).toHaveCount(1);
    await page.goto("#/clade/MR_CLD5_009");
    await expect(page.getByTestId("clade-e1-excluded")).toHaveCount(0);
    expect(watch.errors).toEqual([]);
  });

  test("earlier clade IDs open a page with the clades that hold their records now", async ({ page, watch }) => {
    await page.goto("#/clade/MR_CLD3_017");
    const old = page.getByTestId("published-clade-page");
    await expect(old).toHaveAttribute("data-clade", "MR_CLD3_017");
    await expect(old).toContainText("Clade of reference tree MR_RT_003");
    const rows = page.getByTestId("clade-successors").locator("tbody tr");
    await expect(rows).toHaveCount(2);
    await expect(rows.first()).toContainText("870");
    await rows.first().getByRole("link", { name: "MR_CLD5_009" }).click();
    await expect(page.getByTestId("clade-page")).toHaveAttribute("data-clade", "MR_CLD5_009");
    await page.goto("#/clade/MR_CLD3_B02");
    await expect(old).toContainText("are in no clade now");
    await expect(page.getByTestId("clade-successors")).toHaveCount(0);
    // a subclade whose records are now a backbone group, and one with records outside the subclades of their clade
    await page.goto("#/clade/MR_CLD3_009.01");
    await expect(rows).toHaveCount(1);
    await expect(rows.first()).toContainText("MR_CLD5_B01");
    await expect(rows.first()).not.toContainText("no subclade");
    await expect(old).toContainText("3 of its records are in no clade now");
    await page.goto("#/clade/MR_CLD3_002.01");
    await expect(rows).toHaveCount(2);
    await expect(rows.nth(1)).toContainText("MR_CLD5_002, no subclade");
    await expect(old).not.toContainText("in no clade now");
    expect(watch.errors).toEqual([]);
  });

  test("text search and the tree explorer link an earlier clade ID to its page", async ({ page, watch }) => {
    await page.goto("#/search?q=MR_CLD3_017");
    await expect(page.getByTestId("earlier-clade")).toContainText("earlier reference tree MR_RT_003");
    await page.getByTestId("earlier-clade").getByRole("link").click();
    await expect(page.getByTestId("published-clade-page")).toHaveAttribute("data-clade", "MR_CLD3_017");
    await page.goto("#/search?q=MR_CLD3_999");
    await expect(page.getByTestId("text-status")).toContainText("No corpus record matches");
    await page.goto("#/phylogeny?clade=MR_CLD3_009.01");
    await page.getByTestId("clade-missing").getByRole("link").click();
    await expect(page.getByTestId("published-clade-page")).toHaveAttribute("data-clade", "MR_CLD3_009.01");
    await page.goto("#/phylogeny?clade=MR_CLD5_999");
    await expect(page.getByTestId("clade-missing")).toContainText("MR_CLD5_999 is not a clade of MR_RT_005");
    await page.goto("#/phylogeny?clade=MR_CLD5_B01");
    await expect(page.getByTestId("tree-toolbar")).toBeVisible();
    await expect(page.getByTestId("clade-missing")).toHaveCount(0);
    expect(watch.errors).toEqual([]);
  });

  test("MR_CLD5_001 lists the 2 reference tips that are not in the corpus without inventing entries", async ({ page, watch }) => {
    await page.goto("#/clade/MR_CLD5_001");
    for (const acc of ["QBQ84355", "QBQ84358"]) {
      const row = page.locator(`[data-testid=clade-member][data-acc="${acc}"]`);
      await expect(row).toContainText(/not in corpus/i);
      await expect(row.locator('a[href*="#/record/"]')).toHaveCount(0);
    }
    expect(watch.errors).toEqual([]);
  });

  test("unknown clade ids show the not-found page; #/clade opens the explorer", async ({ page, watch }) => {
    await page.goto("#/clade/MR_CLD5_999");
    await expect(page.getByTestId("not-found")).toBeVisible();
    await page.goto("#/clade/MR_CLD3_999");
    await expect(page.getByTestId("not-found")).toBeVisible();
    await page.goto("#/clade");
    await expect(page.getByTestId("tree-canvas")).toBeVisible();
    expect(watch.errors).toEqual([]);
  });

  for (const w of [375, 768, 1440]) {
    test(`responsive ${w}px clade page has no horizontal overflow`, async ({ page, watch }) => {
      await page.setViewportSize({ width: w, height: 900 });
      await page.goto("#/clade/MR_CLD5_009");
      await expect(page.getByTestId("clade-tree-canvas")).toBeVisible();
      await page.evaluate(() => document.fonts.ready);
      await expectNoHorizontalOverflow(page);
      mkdirSync(OUT, { recursive: true });
      await page.screenshot({ path: resolve(OUT, `pr4_clade_009_${w}.png`) });
      expect(watch.errors).toEqual([]);
    });
  }
});
