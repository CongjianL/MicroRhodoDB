import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import type { VerdictFile } from "../../src/data/identifyTypes";
import { IDENTIFY_DATABASE, IDENTIFY_RELEASE, TREE_ID, treeOfRelease } from "../../src/data/release";
import { IDENTIFY_E2E_URL, MOCK_IDENTIFY_ORIGIN } from "../identifyE2eConfig";

const ID = "result-test".padEnd(32, "x");
const JOB = `${MOCK_IDENTIFY_ORIGIN}/api/jobs/${ID}`;
const BASE = `#/identify/job/${ID}`;
const CORS = { "Access-Control-Allow-Origin": "*" };

test.use({ baseURL: IDENTIFY_E2E_URL });

function fixture(version = ""): VerdictFile {
  return JSON.parse(readFileSync(new URL(`../fixtures/identify/verdicts_v1.7.0${version}.json`, import.meta.url), "utf8"));
}

function currentFile(): VerdictFile {
  const file = fixture();
  const cases = file.verdicts.map((v, i) => ({ ...v, sequence_length: [720, 263, 231, 262, 76][i] }));
  Object.assign(cases[0], { tm_status: "predicted", tm_helices: 6, tm_predictor: "TMbed 1.0.2", tm_note: null });
  Object.assign(cases[2], {
    domain_start: 1, domain_end: 225, motif_positions: [73, 77, 84],
    tm_status: "predicted", tm_helices: 7, tm_predictor: "TMbed 1.0.2", tm_note: null,
    tm_segments: [[2, 23], [32, 54], [68, 86], [101, 122], [127, 149], [168, 188], [198, 219]],
  });
  Object.assign(cases[3], {
    domain_start: 20, domain_end: 243, motif_positions: [98, 102, 109],
    tm_status: "predicted", tm_helices: 7, tm_predictor: "TMbed 1.0.2", tm_note: null,
    tm_segments: [[22, 44], [54, 75], [93, 112], [119, 140], [145, 166], [186, 207], [215, 237]],
  });
  return {
    ...file, verdicts: cases, detection_threshold: 0.7, member_threshold: 0.86,
    tools: { hmmer: "3.4", mafft: "7.526", epa_ng: "0.3.8", diamond: "2.1.10" },
    tm_prediction: { mode: "tmbed", predictor: "TMbed 1.0.2", max_queries: 50, max_length: 1500 },
  };
}

async function mockJob(page: Page, file: VerdictFile, { tm = true, nearest = true, hasTsv = nearest, alignment = false }: {
  tm?: boolean; nearest?: boolean; hasTsv?: boolean; alignment?: boolean;
} = {}) {
  let statusRequests = 0;
  let verdictRequests = 0;
  await page.route(JOB, (route) => {
    statusRequests++;
    return route.fulfill({ headers: CORS, json: {
      status: "done", submitted: new Date().toISOString(), expires: new Date(Date.now() + 86_400_000).toISOString(),
      queries: file.verdicts.length, release: "v1.7.0", options: { tm, nearest },
      urls: { ...(hasTsv ? { nearest_tsv: `/api/jobs/${ID}/nearest.tsv` } : {}),
        ...(alignment ? { alignment_faa: `/api/jobs/${ID}/alignment.faa` } : {}) },
    } });
  });
  await page.route(`${JOB}/verdicts.json`, (route) => {
    verdictRequests++;
    return route.fulfill({ headers: CORS, json: file });
  });
  return () => ({ statusRequests, verdictRequests });
}

test("the Overview table fits at 1280 px and exposes the states of compact values", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await mockJob(page, currentFile());
  await page.goto(BASE);

  const region = page.getByRole("region", { name: "Identification overview table scroll area" });
  const table = region.getByRole("table", { name: "Identification overview" });
  const rows = table.locator("tbody tr");
  await expect(rows).toHaveCount(5);
  for (const element of [region, table]) {
    const { scrollWidth, clientWidth } = await element.evaluate((el) => ({
      scrollWidth: el.scrollWidth, clientWidth: el.clientWidth,
    }));
    expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  }
  await expect(table.getByRole("columnheader", { name: "Nearest record" })).toBeInViewport();

  const typeI = rows.filter({ has: page.getByRole("link", { name: "q_P02945", exact: true }) });
  await expect(typeI.getByRole("cell", { name: "Passed: PF01036 250.1 bits" })).toBeVisible();
  await expect(typeI.getByRole("cell", { name: "Passed: K229" })).toBeVisible();
  await expect(typeI.getByRole("link", { name: "Passed: MR_CLD3_B01" })).toHaveAttribute("href", "#/clade/MR_CLD3_B01");
  await expect(typeI.getByRole("link", { name: "Passed: MRDB000001" })).toHaveAttribute("href", "#/record/MRDB000001");
  await expect(typeI.getByText("100% · E1", { exact: true })).toBeVisible();
  const negative = rows.filter({ has: page.getByRole("link", { name: "q_ubiquitin", exact: true }) });
  await expect(negative.getByRole("cell", { name: "Failed: Absent" })).toBeVisible();
  await expect(negative.getByRole("cell", { name: "Not applicable", exact: true }).last().getByText("N/A", { exact: true })).toBeVisible();
});

test("Overview uses visible state symbols and distinct empty values in forced colours", async ({ page }) => {
  await page.emulateMedia({ forcedColors: "active" });
  const file = currentFile();
  const warning = { ...file.verdicts[3], helixC_motif: "D-D", nearest_records: [] };
  await mockJob(page, { ...file, verdicts: [warning, file.verdicts[4]] });
  await page.goto(BASE);
  const table = page.getByRole("table", { name: "Identification overview" });
  for (const [name, symbol] of [["Warning: D-D", "!"], ["Warning: None", "!"], ["Failed: Absent", "×"]]) {
    await expect(table.getByRole("cell", { name, exact: true }).locator("[aria-hidden=true]").getByText(symbol)).toBeVisible();
  }
  const legend = page.getByRole("list", { name: "Step status legend" });
  for (const [label, symbol] of [["Passed", "✓"], ["Warning", "!"], ["Failed", "×"], ["Not applicable", "–"], ["Not run", "–"], ["Not available", "–"]]) {
    await expect(legend.getByRole("listitem").filter({ hasText: label }).locator("[aria-hidden=true]")).toHaveText(symbol);
  }
});

test("unknown clade and query filters use the all-results option", async ({ page }) => {
  await mockJob(page, currentFile());
  await page.goto(BASE + "?clade=MR_CLD3_999");
  await expect(page.getByRole("combobox", { name: "Clade", exact: true })).toHaveValue("");
  await expect(page.getByRole("status")).toContainText("Showing 1–5 of 5 queries");
  await page.goto(BASE + "/nearest?query=999");
  await expect(page.getByRole("combobox", { name: "Query", exact: true })).toHaveValue("0");
  await expect(page.getByRole("table", { name: "Nearest records across queries" })).toBeVisible();
});

test("Overview pages 500 queries and preserves filters, sorting and paging in shareable URLs", async ({ page }) => {
  const file = currentFile();
  const verdicts = Array.from({ length: 500 }, (_, i) => ({
    ...file.verdicts[i % 5], query: `batch-${String(i + 1).padStart(3, "0")}`,
  }));
  const requests = await mockJob(page, { ...file, verdicts });
  await page.goto(BASE);

  const table = page.getByRole("table", { name: "Identification overview" });
  const rows = table.locator("tbody tr");
  await expect(rows).toHaveCount(50);
  await expect(page.getByRole("status")).toHaveText(/Showing 1–50 of 500 queries/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("batch-001 +499 more");
  await page.getByRole("navigation", { name: "Overview pages" }).getByRole("link", { name: "Next" }).click();
  await expect(rows.first()).toContainText("batch-051");
  await expect(page.getByRole("region", { name: "Identification overview table scroll area" })).toBeFocused();
  await expect(table.locator("thead")).toBeInViewport();
  await expect(page).toHaveURL(/page=2$/);
  await page.goBack();
  await expect(rows.first()).toContainText("batch-001");

  await page.getByRole("button", { name: "Score", exact: true }).click();
  await expect(table.getByRole("columnheader", { name: "Score" })).toHaveAttribute("aria-sort", "ascending");
  await expect(rows.first()).toContainText("batch-005");
  await page.getByRole("button", { name: "Score", exact: true }).click();
  await expect(table.getByRole("columnheader", { name: "Score" })).toHaveAttribute("aria-sort", "descending");
  await expect(rows.first()).toContainText("batch-004");
  await expect(page).toHaveURL(/sort=score&dir=desc$/);
  await page.getByRole("button", { name: /200\s*Type-I rhodopsin$/ }).click();
  await expect(page.getByRole("status")).toHaveText(/of 200 queries/);
  await page.getByRole("combobox", { name: "Clade", exact: true }).selectOption("MR_CLD3_B01");
  await page.getByRole("combobox", { name: "Function hint", exact: true }).selectOption("with");
  await page.getByLabel("Find a query").fill("MR_CLD3_B01");
  await expect(page.getByRole("status")).toHaveText(/of 100 queries/);
  await expect(rows).toHaveCount(50);
  const filteredUrl = page.url();
  expect(requests()).toEqual({ statusRequests: 1, verdictRequests: 1 });
  await page.reload();
  await expect(page).toHaveURL(filteredUrl);
  await expect(page.getByLabel("Find a query")).toHaveValue("MR_CLD3_B01");
  await expect(page.getByRole("combobox", { name: "Function hint", exact: true })).toHaveValue("with");
  await page.getByLabel("Only queries with warnings").check();
  await expect(page.getByText("No queries match these filters.")).toBeVisible();
  await page.getByRole("button", { name: /500\s*All queries/ }).click();
  await page.getByLabel("Find a query").fill("batch-001");
  await page.getByRole("combobox", { name: "Clade", exact: true }).selectOption("");
  await page.getByRole("combobox", { name: "Function hint", exact: true }).selectOption("without");
  await expect(rows).toHaveCount(1);
  await expect(rows.first().getByRole("cell", { name: "Warning: 6 7 expected" })).toBeVisible();
  await rows.first().getByRole("link", { name: "batch-001" }).click();
  await expect(page).toHaveURL(new RegExp(`${BASE}/query/1$`));
  await expect(page.getByRole("heading", { name: "batch-001", exact: true })).toBeFocused();
  const list = page.getByRole("navigation", { name: "Queries" });
  await expect(list.getByRole("link", { name: /batch-001/ })).toHaveAttribute("aria-current", "page");
  await list.getByRole("link", { name: /batch-500/ }).click();
  await expect(page.getByRole("heading", { name: "batch-500" })).toBeFocused();
  await expect(page.getByRole("navigation", { name: "Result views" })).toBeInViewport();
  await page.goBack();
  await page.goBack();
  await expect(page.getByRole("searchbox", { name: "Find a query" })).toHaveValue("batch-001");
});

test("Query detail links, step details and map text alternative work at 390 px", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockJob(page, currentFile());
  await page.goto(BASE + "/query/4");

  const tabs = page.getByRole("navigation", { name: "Result views" });
  await expect(tabs.getByRole("link", { name: "Query detail" })).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("combobox", { name: "Query", exact: true })).toHaveValue("4");
  const report = page.getByRole("article", { name: "Identification report for q_P02945" });
  const flow = report.getByRole("group", { name: "Identification steps" });
  const step = (name: RegExp) => flow.getByRole("button", { name });
  await expect(flow.getByRole("button")).toHaveCount(7);
  await expect(step(/^Clade/)).toHaveAttribute("aria-pressed", "true");
  await expect(report.getByText("Clade of the identical reference-tree tip MRDB000001 (not placed)")).toBeVisible();
  await step(/^Domain/).focus();
  await page.keyboard.press("Enter");
  await expect(step(/^Domain/)).toHaveAttribute("aria-pressed", "true");
  await expect(report.getByText("PF01036 · 250.1 bits · 98.2% HMM coverage · residues 20–243")).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(step(/^TM helices/)).toBeFocused();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Space");
  await expect(step(/^Lysine/)).toHaveAttribute("aria-pressed", "true");
  await expect(report.getByText(/Lysine at residue 229/)).toBeVisible();
  await step(/^Nearest records/).click();
  await expect(report.getByText(/nearest record 100\.0% identity/)).toBeVisible();
  const boxes = await flow.getByRole("button").evaluateAll((buttons) => buttons.map((button) => button.getBoundingClientRect().y));
  expect(boxes[0]).toBe(boxes[1]);
  expect(boxes[2]).toBeGreaterThan(boxes[1]);
  await expect(flow.getByText("›").first()).toBeHidden();
  const coordinates = report.getByRole("list", { name: "Sequence feature coordinates" });
  await expect(report.locator("figure").getByText("A", { exact: true })).toBeVisible();
  await expect(coordinates.getByRole("listitem")).toHaveText([
    "Sequence length 262 residues", "PF01036 from residue 20 to 243",
    "TM helix A from residue 22 to 44", "TM helix B from residue 54 to 75", "TM helix C from residue 93 to 112",
    "TM helix D from residue 119 to 140", "TM helix E from residue 145 to 166", "TM helix F from residue 186 to 207",
    "TM helix G from residue 215 to 237", "Helix-C motif site 85, residue D98", "Helix-C motif site 89, residue T102",
    "Helix-C motif site 96, residue D109", "Retinal Schiff-base lysine at residue 229",
  ]);
  const nearest = report.getByRole("table", { name: "Nearest records for q_P02945" });
  await expect(nearest.locator("tbody tr")).toHaveCount(5);
  await report.getByRole("button", { name: "Show all 10" }).click();
  await expect(nearest.locator("tbody tr")).toHaveCount(10);
  await report.getByRole("link", { name: "Previous" }).click();
  await expect(page).toHaveURL(/\/query\/3$/);
  await expect(page.locator("#identify-step-details")).toContainText("LWR 1.000");
  await page.getByRole("link", { name: "Next" }).click();
  await expect(report.getByRole("heading", { name: "q_P02945" })).toBeVisible();
  await page.getByRole("combobox", { name: "Query", exact: true }).selectOption("5");
  await expect(page.getByRole("button", { name: /^Nearest records · Not applicable/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Rhodopsin domain Failed" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.goto(BASE + "/query/6");
  await expect(page.getByText("Query 6 is unavailable. This job has 5 queries.")).toBeVisible();
});

test("narrow helix bars hide letters while retaining the text alternative", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const file = currentFile();
  const query = { ...file.verdicts[3], sequence_length: 1500 };
  await mockJob(page, { ...file, verdicts: [query] });
  await page.goto(BASE + "/query/1");
  const map = page.locator("figure").filter({ has: page.getByRole("heading", { name: "Sequence features" }) });
  const letter = map.getByText("A", { exact: true });
  await expect(letter).toHaveCount(1);
  await expect(letter).toBeHidden();
  await expect(map.getByRole("listitem").filter({ hasText: "TM helix A from residue 22 to 44" })).toHaveCount(1);
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(letter).toBeVisible();
});

test("Nearest records show ranks, filters and 50-row paging", async ({ page }) => {
  const file = currentFile();
  const verdicts = Array.from({ length: 20 }, (_, i) => ({ ...file.verdicts[3], query: `query-${i + 1}` }));
  await mockJob(page, { ...file, verdicts });
  await page.goto(BASE + "/nearest");
  await expect(page.getByRole("link", { name: "Nearest records (200)" })).toHaveAttribute("aria-current", "page");
  const table = page.getByRole("table", { name: "Nearest records across queries" });
  await expect(page.getByRole("link", { name: "Nearest records TSV" })).toHaveAttribute("href", `${JOB}/nearest.tsv`);
  const rows = table.locator("tbody tr");
  await expect(rows).toHaveCount(50);
  const firstQuery = rows.nth(0).getByRole("rowheader", { name: "query-1", exact: true });
  await expect(firstQuery.getByRole("link", { name: "query-1" })).toBeVisible();
  await expect(firstQuery).toHaveCSS("vertical-align", "top");
  await expect(firstQuery).toHaveCSS("padding-top", await rows.nth(0).getByRole("cell").first().evaluate((el) => getComputedStyle(el).paddingTop));
  const repeatedQuery = rows.nth(1).getByRole("rowheader", { name: "query-1", exact: true });
  await expect(repeatedQuery.getByRole("link")).toHaveCount(0);
  await expect(repeatedQuery).toHaveAccessibleName("query-1");
  await page.getByRole("navigation", { name: "Nearest record pages" }).getByRole("link", { name: "Next" }).click();
  await expect(rows).toHaveCount(30);
  await expect(page.getByRole("region", { name: "Nearest records across queries table scroll area" })).toBeFocused();
  await expect(table.locator("thead")).toBeInViewport();
  await expect(rows.first().getByRole("link", { name: "query-13", exact: true })).toBeVisible();
  await expect(page.getByRole("status")).toContainText("Showing 51–80 of 80 filtered records");
  await page.getByRole("combobox", { name: "Query", exact: true }).selectOption("17");
  await expect(rows).toHaveCount(4);
  await page.getByRole("combobox", { name: "Records per query" }).selectOption("all");
  await expect(rows).toHaveCount(10);
  await page.getByRole("combobox", { name: "Evidence", exact: true }).selectOption("E1");
  await page.getByLabel("Min identity (%)").fill("99.5");
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText("MRDB000001");
  const identity = page.getByLabel("Min identity (%)");
  await identity.fill("120");
  await expect(identity).toHaveValue("120");
  await expect(identity).toHaveAccessibleDescription("Enter a number from 0 to 100.");
  await expect(page).toHaveURL(/identity=99.5$/);
  await expect(rows).toHaveCount(1);
  await identity.fill("-1");
  await expect(identity).toHaveAttribute("aria-invalid", "true");
  await expect(page).toHaveURL(/identity=99.5$/);
  await identity.fill("100");
  await expect(identity).not.toHaveAttribute("aria-invalid", "true");
  await expect(page).toHaveURL(/identity=100$/);
  await page.getByRole("combobox", { name: "Records per query" }).selectOption("1");
  await expect(rows).toHaveCount(1);
  await expect(page).toHaveURL(/nearest\?query=17&hits=1&evidence=E1&identity=100$/);
  await rows.first().getByRole("link", { name: "query-17" }).click();
  await expect(page).toHaveURL(/\/query\/17$/);
});

test("Parameters show release provenance, counts, command and API URLs", async ({ page }) => {
  const file = currentFile();
  await mockJob(page, {
    ...file, tm_prediction: { mode: "none", predictor: null, max_queries: 50, max_length: 1500 }, nearest_search: null,
    verdicts: file.verdicts.map((v) => ({
      ...v, nearest_records: null, tm_status: v.domain_model ? "not_run" : "not_applicable", tm_predictor: null,
      tm_helices: null, tm_segments: null,
    })),
  }, { tm: false, nearest: false });
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto(BASE + "/parameters");
  await expect(page.getByRole("link", { name: "Parameters" })).toHaveAttribute("aria-current", "page");
  await expect(page.getByTestId("identify-provenance")).toContainText(file.database_sha256);
  await expect(page.getByTestId("identify-provenance")).toContainText(file.bundle!.manifest_sha256);
  await expect(page.getByRole("row").filter({ hasText: "Clade placement" })).toContainText("1 of 5 queries");
  await expect(page.getByRole("row").filter({ hasText: "Rhodopsin domain and membership score" })).toContainText("HMMER 3.4");
  await expect(page.getByRole("row").filter({ hasText: "Nearest records" })).toContainText("0 of 5 queries");
  await expect(page.getByRole("link", { name: "Nearest records TSV" })).toHaveCount(0);
  const command = "mrdb-identify queries.faa --release v1.7.0 --tm none --tm-max 50 --tm-max-length 1500 --no-nearest -o verdicts.tsv --json verdicts.json";
  await expect(page.locator("pre")).toHaveText(command);
  await page.getByRole("button", { name: "Copy command" }).click();
  await expect(page.getByText("Command copied.")).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(command);
  await expect(page.getByRole("link", { name: JOB, exact: true })).toHaveAttribute("href", JOB);
  await page.getByRole("link", { name: "Nearest records (0)" }).click();
  await expect(page.getByText("Nearest records were not searched in this job.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Nearest records", exact: true })).toBeFocused();
  await expect(page.getByRole("table")).toHaveCount(0);
  await page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link", { name: "Your jobs" }).click();
  await expect(page.getByRole("article", { name: "Job q_A0A0G4E9A8 +4 more" })).toBeVisible();
});

test("copies a filtered result link and resubmits its original FASTA and settings", async ({ page }) => {
  const file = currentFile();
  const fasta = `>previous-job\n${"A".repeat(50)}\n`;
  await mockJob(page, {
    ...file, verdicts: [file.verdicts[3]],
    nearest_search: { ...file.nearest_search!, reference_set: "E2", max_nearest: 17 },
  }, { tm: false, hasTsv: false });
  await page.route(`${JOB}/queries.faa`, (route) => route.fulfill({ headers: CORS, contentType: "text/plain", body: fasta }));
  await page.route(`${MOCK_IDENTIFY_ORIGIN}/api/health`, (route) => route.fulfill({ headers: CORS, json: {
    accepting_jobs: true, dataset_release: "1.7.0", release_tag: "v1.7.0",
  } }));
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto(BASE + "?hint=with");
  await expect(page.getByRole("button", { name: /Heliorhodopsin/ })).toBeDisabled();
  await expect(page.getByRole("link", { name: "Nearest records TSV" })).toHaveCount(0);
  await page.getByRole("button", { name: "Copy link" }).click();
  await expect(page.getByText("Result link copied.")).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(IDENTIFY_E2E_URL + BASE + "?hint=with");
  await page.getByRole("button", { name: "Resubmit" }).click();
  await expect(page.getByLabel("Protein FASTA")).toHaveValue(fasta);
  await expect(page.getByLabel("Job name")).toHaveValue("q_P02945");
  await expect(page.getByRole("checkbox", { name: "TM helices" })).not.toBeChecked();
  await expect(page.getByRole("combobox", { name: "Reference set" })).toHaveValue("E2");
  await expect(page.getByLabel("Max nearest records")).toHaveValue("17");
});

test("the job header updates its existing action feedback region", async ({ page }) => {
  await mockJob(page, currentFile());
  await page.route(`${JOB}/queries.faa`, (route) => route.fulfill({ headers: CORS, status: 503, json: { error: "unavailable" } }));
  await page.goto(BASE);
  await expect(page.getByRole("table", { name: "Identification overview" })).toBeVisible();
  const region = page.locator("main header p[aria-live=polite]");
  await expect(region).toBeEmpty();
  const original = await region.elementHandle();
  await page.getByRole("button", { name: "Resubmit" }).click();
  await expect(region).not.toBeEmpty();
  expect(await original!.evaluate((element) => element.isConnected && Boolean(element.textContent))).toBe(true);
});

for (const version of ["1.0.0", "1.1.0"]) {
  test(`Renders legacy schema ${version} without coordinates or tool versions`, async ({ page }) => {
    await mockJob(page, fixture(`.schema-${version}`), { hasTsv: false });
    await page.goto(BASE + "/query/4");
    await expect(page.getByRole("button", { name: /^TM helices · Not available/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /^Lysine · Not available/ })).toBeVisible();
    await page.getByRole("button", { name: /^Clade ·/ }).click();
    await expect(page.getByText("Clade of the identical reference-tree tip MRDB000001 (not placed)")).toBeVisible();
    await expect(page.getByText("This job predates query alignment reporting.")).toBeVisible();
    await expect(page.getByText(/does not report sequence feature coordinates/)).toBeVisible();
    await expect(page.getByRole("list", { name: "Sequence feature coordinates" })).toHaveCount(0);
    await page.getByRole("link", { name: "Parameters" }).click();
    await expect(page.getByRole("heading", { name: "Release and software" })).toBeFocused();
    await expect(page.getByText(`Schema ${version}`)).toBeVisible();
    await expect(page.getByText(/identical reference-tree tips use their existing clade/)).toBeVisible();
    await expect(page.getByText(/lacks the settings needed to reproduce this job/)).toBeVisible();
  });
}

function placementFile(): VerdictFile {
  const file = currentFile();
  return { ...file, verdicts: file.verdicts.map((v, i) => i === 2 ? {
    ...v, placement_branches: [{ edge: "E0517", lwr: 1, pendant_length: 0.0572446857, distal_length: 0.0581149522 }],
  } : { ...v, placement_branches: null }) };
}

/** A placement on the tree this website shows. Until identification moves to such a release, placements are listed only. */
const DRAWN = treeOfRelease(IDENTIFY_RELEASE) === TREE_ID;
function served(file: VerdictFile): VerdictFile {
  return { ...file, dataset_release: IDENTIFY_DATABASE.dataset_release, database_sha256: IDENTIFY_DATABASE.sha256 };
}
function drawnFile(): VerdictFile {
  const file = served(placementFile());
  Object.assign(file.verdicts[2], { clade_id: "MR_CLD5_010", subclade_id: "MR_CLD5_010.01",
    placement_branches: [{ edge: "E0309", lwr: 1, pendant_length: 0.0516354422, distal_length: 0.0581149522 }] });
  return file;
}

test("a placement on the tree of another release is listed, not drawn", async ({ page }) => {
  test.skip(DRAWN, "identification uses the tree of this website");
  await mockJob(page, placementFile());
  await page.goto(BASE + "/query/3");
  const other = page.getByTestId("placement-other-tree");
  await expect(other).toContainText("MicroRhodoDB v1.7.0 uses reference tree MR_RT_003. This website shows MR_RT_005");
  await expect(other.getByRole("list", { name: "Placement branches" })).toContainText("Best branch E0517 of MR_RT_003");
  await expect(page.getByTestId("query-tree")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Open in Phylogeny" })).toHaveCount(0);
  // the clade link opens the page that names the clades of this release
  await other.getByRole("link", { name: "MR_CLD3_009", exact: true }).click();
  await expect(page.getByTestId("published-clade-page")).toHaveAttribute("data-clade", "MR_CLD3_009");
  await expect(page.getByTestId("clade-successors")).toContainText("MR_CLD5_010");
});

test("placement shows the release branch, opens it in Phylogeny and exports SVG", async ({ page }) => {
  test.skip(!DRAWN, "identification uses the tree of another release");
  await page.setViewportSize({ width: 1280, height: 900 });
  await mockJob(page, drawnFile());
  await page.goto(BASE + "/query/3");
  const tree = page.getByRole("region", { name: "Placement on the reference tree" });
  await expect(tree.getByTestId("query-tree")).toHaveAttribute("data-visible-leaves", "42");
  await expect(tree.getByTestId("tree-query-marker")).toHaveAttribute("data-edge", "E0309");
  await expect(tree.getByTestId("tree-query-marker")).toHaveAttribute("data-best", "true");
  await expect(tree.getByText("LWR 1.000", { exact: true })).toHaveAttribute("paint-order", "stroke");
  await expect(tree.getByTestId("tree-tip-label").filter({ hasText: "A0A411LJN5" })).toHaveAttribute("data-nearest-tip", "true");
  await expect(tree.locator("#query-tree-caption")).toContainText(/MR_CLD5_010\.01.*1\.000.*A0A411LJN5.*MRDB001838.*0\.052/);
  await expect(tree.getByRole("list", { name: "Placement branches" })).toContainText("Best branch E0309");
  const legend = tree.getByRole("list", { name: "Subclade colours" });
  const strip = tree.locator('[data-group="MR_CLD5_010.01"] path');
  const swatch = legend.getByRole("listitem").filter({ hasText: "MR_CLD5_010.01" }).locator("span");
  const barColour = await strip.first().evaluate((el) => getComputedStyle(el).fill);
  await expect(swatch).toHaveCSS("background-color", barColour);
  const labels = tree.getByTestId("tree-tip-label");
  const longest = await labels.evaluateAll((elements) => elements
    .map((element) => ({ text: element.textContent!, box: (element as SVGTextElement).getBBox(),
      limit: (element as SVGTextElement).ownerSVGElement!.viewBox.baseVal.width }))
    .sort((a, b) => b.box.width - a.box.width).map(({ text, box, limit }) => ({ text, fits: box.x + box.width <= limit }))[0]);
  expect(longest.fits).toBe(true);
  expect(longest.text).not.toContain("…");
  const [download] = await Promise.all([page.waitForEvent("download"), tree.getByRole("button", { name: "Download SVG" }).click()]);
  const exported = readFileSync((await download.path())!, "utf8");
  expect(exported).toContain("E0309");
  expect(exported).toContain(longest.text);
  await tree.getByRole("link", { name: "Open in Phylogeny" }).click();
  await expect(page).toHaveURL(/edge=E0309&label=q_A0ABR6K4I3/);
  await expect(page.getByTestId("tree-canvas").getByTestId("tree-query-marker")).toContainText("q_A0ABR6K4I3");
});

test("the root-split placement draws one best marker in the report and in Phylogeny", async ({ page }) => {
  test.skip(!DRAWN, "identification uses the tree of another release");
  const file = drawnFile();
  Object.assign(file.verdicts[2].placement_branches![0], { edge: "E0599" });
  await mockJob(page, file);
  await page.goto(BASE + "/query/3");
  const tree = page.getByRole("region", { name: "Placement on the reference tree" });
  await expect(tree.getByTestId("tree-query-marker")).toHaveCount(1);
  await expect(tree.getByTestId("tree-query-marker")).toHaveAttribute("data-edge", "E0599");
  await expect(tree.getByRole("list", { name: "Placement branches" }).getByRole("listitem")).toHaveCount(1);
  await tree.getByRole("link", { name: "Open in Phylogeny" }).click();
  await expect(page.getByTestId("tree-canvas").getByTestId("tree-query-marker")).toHaveCount(1);
});

test("an identical reference tip without a clade has a scrollable 15-tip neighbourhood at 390 px", async ({ page }) => {
  test.skip(!DRAWN, "identification uses the tree of another release");
  await page.setViewportSize({ width: 390, height: 844 });
  const file = drawnFile();
  const v = file.verdicts[3];
  const tip = { ...v.identical_records.find((record) => record.is_reference_tip)!, source_acc: "G3CEP6",
    mrdb_acc: "MRDB001647", clade_id: null, subclade_id: null };
  Object.assign(v, { query: "q_G3CEP6", classification: "unassigned", clade_id: null, subclade_id: null,
    function_hint: null, hint_reference: null, identical_records: [tip] });
  await mockJob(page, file);
  await page.goto(BASE + "/query/4");
  const placement = page.getByRole("region", { name: "Placement on the reference tree" });
  await expect(placement.locator("#query-tree-caption")).toContainText("Identical to reference-tree tip G3CEP6; not placed");
  await expect(placement.getByTestId("query-tree")).toHaveAttribute("data-visible-leaves", "15");
  await expect(placement.getByTestId("tree-highlight-tip")).toBeVisible();
  const area = placement.getByRole("region", { name: "Reference subtree scroll area" });
  const tipLabel = placement.getByTestId("tree-tip-label").filter({ hasText: "G3CEP6" });
  await expect(tipLabel).toHaveText("G3CEP6 Acetabularia acetabulum (Mermaid's wine glass) (Acetabularia mediterranea)");
  await area.evaluate((el) => { el.scrollLeft = el.scrollWidth; });
  expect(await area.evaluate((el) => el.scrollLeft)).toBeGreaterThan(0);
  expect(await tipLabel.evaluate((el) => el.getBoundingClientRect().right
    <= el.closest('[aria-label="Reference subtree scroll area"]')!.getBoundingClientRect().right)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("disabled TM and nearest stages are not chosen by default", async ({ page }) => {
  const file = currentFile();
  const verdicts = file.verdicts.map((v) => ({ ...v, tm_status: "not_run" as const, tm_helices: null, tm_predictor: null,
    tm_segments: null, nearest_records: null }));
  await mockJob(page, { ...file, tm_prediction: { ...file.tm_prediction!, mode: "none", predictor: null },
    nearest_search: null, verdicts }, { tm: false, nearest: false });
  await page.goto(BASE + "/query/4");
  const flow = page.getByRole("group", { name: "Identification steps" });
  await expect(flow.getByRole("button", { name: /^Clade/ })).toHaveAttribute("aria-pressed", "true");
  await expect(flow.getByRole("button", { name: /^TM helices.*Not run/ })).toHaveAttribute("aria-pressed", "false");
});

test("query nearest table keeps record IDs, status and clade IDs on one line within its own scroll area", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await mockJob(page, currentFile());
  await page.goto(BASE + "/query/4");
  const area = page.getByRole("region", { name: "Nearest records for q_P02945 table scroll area" });
  const row = area.locator("tbody tr").first();
  for (const column of [1, 3, 5]) {
    await expect(row.locator("th,td").nth(column)).toHaveCSS("white-space", "nowrap");
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1280);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => area.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeGreaterThan(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("reference tips and ineligible or older placements have individual explanations", async ({ page }) => {
  await mockJob(page, served(currentFile()));
  await page.goto(BASE + "/query/4");
  const tree = page.getByRole("region", { name: "Placement on the reference tree" });
  if (DRAWN) {
    await expect(tree.getByTestId("tree-highlight-tip")).toBeVisible();
    await expect(tree.locator("#query-tree-caption")).toContainText(/P02945.*MRDB000001/);
  } else {
    await expect(tree.getByTestId("placement-other-tree")).toContainText("Identical to reference-tree tip P02945; not placed.");
  }
  for (const [i, message] of [
    [1, "Rhodopsin-like queries are outside Type-I placement."],
    [2, "Heliorhodopsin queries are outside Type-I placement."],
    [3, "This verdict file predates placement branch reporting."],
    [5, "The query has no rhodopsin domain for placement."],
  ] as const) {
    await page.goto(BASE + `/query/${i}`);
    await expect(tree.getByText(message)).toBeVisible();
    await expect(tree.getByTestId("query-tree")).toHaveCount(0);
  }
});

test("query alignment loads on demand, switches regions and downloads the active view", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const fasta = readFileSync(new URL("../fixtures/identify/q_A0ABR6K4I3_alignment.faa", import.meta.url), "utf8");
  const file = placementFile();
  const helio = file.verdicts[1];
  Object.assign(helio, { tm_status: "predicted", tm_helices: 7, tm_segments: file.verdicts[2].tm_segments });
  await mockJob(page, file, { alignment: true });
  let requests = 0;
  let finishRequest!: () => void;
  const pending = new Promise<void>((resolve) => { finishRequest = resolve; });
  await page.route(`${JOB}/alignment.faa`, async (route) => {
    requests++;
    await pending;
    return route.fulfill({ headers: CORS, contentType: "text/plain",
      body: `>${helio.query}|query start=1\n${"A".repeat(230)}\n${fasta}` });
  });
  await page.goto(BASE);
  await expect(page.getByRole("table", { name: "Identification overview" })).toBeVisible();
  expect(requests).toBe(0);
  await page.getByRole("link", { name: "q_A0ABR6K4I3" }).click();
  const section = page.getByRole("region", { name: "Query alignment", exact: true });
  await expect(section.getByText("Scroll here to load the query alignment.")).toBeAttached();
  await expect(section.getByRole("status")).toHaveCount(0);
  expect(requests).toBe(0);
  await section.scrollIntoViewIfNeeded();
  await expect(section.getByRole("status")).toHaveText("Loading query alignment…");
  finishRequest();
  const motif = section.getByRole("button", { name: "Helix C · motif" });
  const lysine = section.getByRole("button", { name: "Helix G · lysine" });
  await expect(motif).toHaveAttribute("aria-pressed", "true");
  expect(requests).toBe(1);
  const summary = section.locator("#query-alignment-summary");
  await expect(summary).toContainText("BR D85 → query D73 · BR T89 → query T77 · BR D96 → query S84");
  await lysine.click();
  await expect(lysine).toHaveAttribute("aria-pressed", "true");
  await expect(summary).toContainText("BR K216 → query K211");
  const [svg] = await Promise.all([page.waitForEvent("download"), section.getByRole("button", { name: "Download SVG" }).click()]);
  const xml = readFileSync((await svg.path())!, "utf8");
  expect(xml).toContain("Helix G · lysine");
  expect(xml).toContain("MRDB001838");
  const domain = section.getByRole("button", { name: /Whole domain \(\d+ columns\)/ });
  await domain.click();
  await expect(domain).toHaveAttribute("aria-pressed", "true");
  const area = section.getByRole("region", { name: "Query alignment scroll area" });
  expect(await area.evaluate((el) => el.scrollWidth > el.clientWidth)).toBe(true);
  const [faa] = await Promise.all([page.waitForEvent("download"), section.getByRole("button", { name: "Aligned FASTA" }).click()]);
  expect(readFileSync((await faa.path())!, "utf8")).toBe(fasta);
  const alignmentTitle = section.locator("svg[role=img] > title");
  await expect(alignmentTitle).toContainText("q_A0ABR6K4I3");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(results.violations).toEqual([]);

  await page.getByRole("combobox", { name: "Query", exact: true }).selectOption("2");
  await expect(alignmentTitle.filter({ hasText: "q_A0ABR6K4I3" })).toHaveCount(0);
  await section.scrollIntoViewIfNeeded();
  await expect(section.getByRole("button", { name: "Helix C", exact: true })).toBeEnabled();
  await expect(section.getByRole("button", { name: "Helix G", exact: true })).toBeEnabled();
  await expect(section.getByRole("button", { name: /· (motif|lysine)/ })).toHaveCount(0);
  await expect(section.getByText("PF18761 domain · query")).toBeVisible();
  await expect(alignmentTitle).toContainText(helio.query);
  expect(requests).toBe(1);
});

test("the query alignment can retry a failed fetch", async ({ page }) => {
  const fasta = readFileSync(new URL("../fixtures/identify/q_A0ABR6K4I3_alignment.faa", import.meta.url), "utf8");
  await mockJob(page, placementFile(), { alignment: true });
  let requests = 0;
  await page.route(`${JOB}/alignment.faa`, (route) => ++requests === 1
    ? route.fulfill({ headers: CORS, status: 503 })
    : route.fulfill({ headers: CORS, contentType: "text/plain", body: fasta }));
  await page.goto(BASE + "/query/3");
  const section = page.getByRole("region", { name: "Query alignment", exact: true });
  await section.scrollIntoViewIfNeeded();
  await section.getByRole("button", { name: "Retry" }).click();
  await expect(section.getByRole("button", { name: "Aligned FASTA" })).toBeVisible();
  expect(requests).toBe(2);
});

for (const [tab, suffix] of [["Overview", ""], ["Query detail", "/query/4"], ["Nearest records", "/nearest"], ["Parameters", "/parameters"]]) {
  test(`${tab} fits at 390 px and passes axe`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await mockJob(page, currentFile());
    await page.goto(BASE + suffix);
    await expect(page.getByRole("navigation", { name: "Result views" }).getByRole("link", { name: new RegExp(`^${tab}`) })).toHaveAttribute("aria-current", "page");
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    expect(results.violations).toEqual([]);
  });
}
