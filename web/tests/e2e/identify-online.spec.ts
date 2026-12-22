import { readFileSync } from "node:fs";
import { gzipSync } from "node:zlib";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { buildCsp } from "../../csp.config";
import { IDENTIFY_E2E_URL, MOCK_IDENTIFY_ORIGIN } from "../identifyE2eConfig";

const API = `${MOCK_IDENTIFY_ORIGIN}/api`;
const ID = "aB_01-XYZ".padEnd(32, "x");
const JOB = `${API}/jobs/${ID}`;
const JOB_HASH = `#/identify/job/${ID}`;
const JOBS_HASH = "#/identify/jobs";
const SUBMITTED = new Date().toISOString();
const EXPIRES = new Date(Date.now() + 7 * 86_400_000).toISOString();
const VERDICTS = readFileSync(new URL("../fixtures/identify/verdicts_v2.2.0.json", import.meta.url), "utf8");
const CORS = {
  "Access-Control-Allow-Origin": "*", "Access-Control-Expose-Headers": "Retry-After",
  "Access-Control-Allow-Methods": "GET, POST, DELETE", "Access-Control-Allow-Headers": "Content-Type",
};
const LIMITS = { max_sequences: 500, max_bytes: 1_000_000, min_length: 30, max_length: 5000 };

test.use({ baseURL: IDENTIFY_E2E_URL });

function json(route: Route, body: unknown, status = 200, headers: Record<string, string> = {}) {
  return route.fulfill({ status, json: body, headers: { ...CORS, ...headers } });
}

function health(page: Page, accepting = true, status = 200, datasetRelease = "2.2.0", limits = LIMITS, metadata = {}) {
  return page.route(`${API}/health`, (route) => json(route, {
    status: status === 200 ? "ok" : "unavailable", accepting_jobs: accepting,
    dataset_release: status === 200 ? datasetRelease : null,
    release_tag: status === 200 ? `v${datasetRelease}` : null,
    fasta_limits: limits, reference_sets: { E1: 76, E2: 176, E3: 1323, E4: 2308, E5: 5173 },
    ...metadata,
  }, status));
}

function job(status: "queued" | "running" | "done" | "failed", error: string | null = null) {
  return { id: ID, status, submitted: SUBMITTED, expires: EXPIRES, position: status === "queued" ? 2 : null, error };
}

test("hands a Search query to Identify once without putting it in the URL or submitting it", async ({ page }) => {
  await health(page);
  let submissions = 0;
  await page.route(`${API}/jobs`, (route) => { submissions++; return route.abort(); });
  const sequence = "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQAPILSRVGDGTQDNLSGAEK";

  await page.goto("#/search?mode=sequence");
  await page.getByTestId("seq-input").fill(sequence);
  const identify = page.getByTestId("seq-identify");
  await expect(identify).toHaveAttribute("href", "#/identify");
  await identify.click();

  await expect(page).toHaveURL(`${IDENTIFY_E2E_URL}#/identify`);
  await expect(page.getByRole("heading", { name: "Sequences", exact: true })).toBeVisible();
  await expect(page.getByText(/confidential or unpublished sequences/)).toBeVisible();
  const fasta = page.getByLabel("Protein FASTA");
  await expect(fasta).toHaveValue(`>query\n${sequence}`);

  await page.reload();
  await expect(fasta).toHaveValue("");
  expect(submissions).toBe(0);
});

test("submits the example and shows queued, running and downloadable verdicts", async ({ page }) => {
  await page.clock.install();
  await health(page, true, 200, "2.2.0", LIMITS, {
    tools: { hmmer: "3.4", mafft: "7.526", epa_ng: "0.3.8", diamond: "2.1.10", tm_predictor: "TMbed 1.0.2" },
    models: ["PF01036.25", "PF18761.8", "MerMAID", "bestrhodopsin", "schizorhodopsin", "viral_rhodopsin", "xenorhodopsin"], thresholds: { detection: 0.70, member: 0.86 },
    tm_max_queries: 50, tm_max_length: 1500,
  });
  let polls = 0;
  let summaryRequests = 0;
  const states = ["queued", "running", "done"] as const;
  await page.route(`${API}/jobs`, (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON()).toMatchObject({
      reference_set: "E3", max_nearest: 8, evalue: 1e-5, min_identity: null, tm: false, nearest: true,
    });
    expect(route.request().postDataJSON()).not.toHaveProperty("name");
    expect(route.request().postDataJSON().fasta).toMatch(/^>P02945 [^\n]+\n[A-Z]+\n>ubiquitin\n[A-Z]+\n$/);
    return json(route, job("queued"), 202);
  });
  await page.route(JOB, (route) => json(route, {
    ...job(states[Math.min(polls++, states.length - 1)]),
    stage: { step: 3, of: 5, stage: "tm", label: "Predicting TM helices" },
  }));
  await page.route(`${JOB}/verdicts.json`, (route) => {
    summaryRequests++;
    return route.fulfill({ headers: CORS, contentType: "application/json", body: VERDICTS });
  });
  await page.route(`${JOB}/verdicts.tsv`, (route) => route.fulfill({
    contentType: "text/tab-separated-values", body: "query\tdetection\n",
    headers: { ...CORS, "Content-Disposition": 'attachment; filename="verdicts.tsv"' },
  }));
  const pageErrors: string[] = [];
  const consoleMessages: string[] = [];
  const requests: { url: string; referer: string | undefined; body: string | null }[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  page.on("console", (message) => consoleMessages.push(message.text()));
  page.on("request", (request) => requests.push({
    url: request.url(), referer: request.headers().referer, body: request.postData(),
  }));

  await page.goto("#/identify");
  await expect(page.locator('meta[http-equiv="Content-Security-Policy"]')).toHaveAttribute("content", buildCsp(MOCK_IDENTIFY_ORIGIN));
  await expect(page.getByText(/confidential or unpublished sequences/)).toBeVisible();
  await expect(page.getByText(/deleted 7 days after submission/)).toBeVisible();
  await expect(page.getByText("Always", { exact: true })).toHaveCount(4);
  await expect(page.getByText("PF01036.25, PF18761.8 + 5 family HMMs")).toBeVisible();
  await expect(page.getByText("MerMAID, bestrhodopsin, schizorhodopsin, viral_rhodopsin, xenorhodopsin")).toBeVisible();
  await expect(page.getByText(/Detection at score ≥ 0.70/)).toBeVisible();
  await expect(page.getByText("MAFFT 7.526 + EPA-ng 0.3.8")).toBeVisible();
  await expect(page.getByText("TMbed 1.0.2")).toBeVisible();
  await expect(page.getByText(/First 50 queries.*1,500 residues/)).toBeVisible();
  await expect(page.getByLabel("Reference set")).toHaveValue("E5");
  await page.getByLabel("Reference set").selectOption("E3");
  await page.getByRole("checkbox", { name: "TM helices" }).uncheck();
  await page.getByLabel("Max nearest records").fill("8");
  await page.getByRole("button", { name: "Load example" }).click();
  await expect(page.getByText("2 sequences · 338 residues")).toBeVisible();
  await page.getByLabel("Job name").fill("Example analysis");
  await page.getByRole("button", { name: "Run identification", exact: true }).click();
  await expect(page).toHaveURL(IDENTIFY_E2E_URL + JOBS_HASH);
  await expect(page).toHaveTitle("Your jobs - MicroRhodoDB");
  await expect(page.getByRole("link", { name: "Your jobs 1" })).toHaveAttribute("aria-current", "page");
  const card = page.getByRole("article", { name: "Job Example analysis" });
  await expect(card.getByText("Queued · position 2")).toBeVisible();
  await expect(card.getByText("Reference set E3 · TMbed off · 2 sequences")).toBeVisible();
  await page.clock.fastForward(2200);
  await expect(card.getByText("Running")).toBeVisible();
  await expect(card.getByText("Step 3 of 5 · Predicting TM helices")).toBeVisible();
  await expect(card.getByRole("progressbar")).toHaveAttribute("value", "3");
  await page.clock.fastForward(4200);
  const toast = page.getByRole("status");
  await expect(toast).toContainText("Example analysis has finished.");
  await expect(toast.getByRole("link", { name: "View results" })).toHaveAttribute("href", JOB_HASH);
  await expect(card.getByText(/Type-I rhodopsins/)).toBeVisible();
  await page.clock.fastForward(12_000);
  expect(polls).toBe(3);
  expect(summaryRequests).toBe(1);
  await page.reload();
  await expect(card.getByText(/Type-I rhodopsins/)).toBeVisible();
  expect(summaryRequests).toBe(1);
  await card.getByRole("link", { name: "View results" }).click();
  await expect(page).toHaveURL(IDENTIFY_E2E_URL + JOB_HASH);
  const table = page.getByRole("table", { name: "Identification overview" });
  await expect(table.locator("tbody tr")).toHaveCount(5);
  await expect(table.getByRole("row").filter({ hasText: "q_P02945" })).toContainText("Type-I rhodopsin");
  await expect(table.getByRole("row").filter({ hasText: "q_ubiquitin" })).toContainText("Not a rhodopsin");
  await expect(page.getByRole("link", { name: "Nearest records TSV" })).toHaveAttribute("href", `${JOB}/nearest.tsv`);
  await expect(page.getByTestId("identify-hint-caveat")).toContainText("hypothesis");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Example analysis");
  await expect(page.locator("time").first()).toHaveAttribute("datetime", SUBMITTED);
  await expect(page.locator("time").last()).toHaveAttribute("datetime", EXPIRES);

  for (const format of ["json", "tsv"]) {
    const link = page.getByRole("link", { name: `Download ${format.toUpperCase()}` });
    await expect(link).toHaveAttribute("href", `${JOB}/verdicts.${format}`);
    const download = page.waitForEvent("download");
    await link.click();
    expect((await download).suggestedFilename()).toBe(`verdicts.${format}`);
  }
  await page.clock.fastForward(12_000);
  expect(polls).toBe(4);
  expect(pageErrors).toEqual([]);
  expect(consoleMessages.join("\n")).not.toMatch(new RegExp(`${ID}|MLELLPTAVEGVSQAQ`));
  for (const request of requests) {
    expect(`${request.url} ${request.referer ?? ""}`).not.toContain("MLELLPTAVEGVSQAQ");
    if (request.url.startsWith(API)) expect(request.referer).toBeUndefined();
    if (request.url !== `${API}/jobs`) expect(request.body ?? "").not.toContain("MLELLPTAVEGVSQAQ");
  }
  await page.goBack();
  await expect(page).toHaveURL(IDENTIFY_E2E_URL + JOBS_HASH);
  await page.goForward();
  await expect(page).toHaveURL(IDENTIFY_E2E_URL + JOB_HASH);
  await page.reload();
  await expect(page.getByRole("link", { name: "Overview" })).toHaveAttribute("aria-current", "page");
});

test("shows the failure reason and stops polling without requesting verdicts", async ({ page }) => {
  await page.clock.install();
  let polls = 0;
  let verdictRequests = 0;
  await page.route(JOB, (route) => {
    polls++;
    return json(route, job("failed", "Identification timed out after 900 seconds."));
  });
  await page.route(`${JOB}/verdicts.json`, (route) => { verdictRequests++; return route.abort(); });
  await page.goto(JOB_HASH);
  await expect(page.getByRole("status")).toHaveText("Failed");
  await expect(page.getByRole("alert")).toHaveText("Identification timed out after 900 seconds.");
  await page.clock.fastForward(12_000);
  expect(polls).toBe(1);
  expect(verdictRequests).toBe(0);
});

test("says when a job has expired or is unknown", async ({ page }) => {
  await page.route(JOB, (route) => json(route, { error: "not_found", detail: "no such identification job" }, 404));
  await page.goto(JOB_HASH);
  await expect(page.getByRole("alert")).toHaveText("This identification job has expired or its link is unknown.");
  await expect(page.getByRole("table", { name: "Identification overview" })).toHaveCount(0);
});

test("refuses an online verdict file made against another release", async ({ page }) => {
  const old = JSON.parse(VERDICTS);
  old.dataset_release = "1.7.0";
  await page.route(JOB, (route) => json(route, job("done")));
  await page.route(`${JOB}/verdicts.json`, (route) => json(route, old));
  await page.goto(JOB_HASH);
  await expect(page.getByTestId("identify-refusal")).toContainText("was made against MicroRhodoDB v1.7.0");
  await expect(page.getByTestId("identify-refusal")).toContainText("identification on this site uses v2.2.0");
  await expect(page.getByRole("table", { name: "Identification overview" })).toHaveCount(0);
});

test("an invalid result link opens the not-found page without calling the API or echoing the path", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", (request) => { if (request.url().startsWith(API)) requests.push(request.url()); });
  await page.goto(`${JOB_HASH}/extra`);
  await expect(page.getByTestId("not-found")).toBeVisible();
  await expect(page.getByTestId("not-found")).not.toContainText(ID);
  await expect(page).toHaveTitle("Page not found - MicroRhodoDB");
  expect(requests).toEqual([]);
});

for (const [name, mock, message] of [
  ["unavailable", (page: Page) => health(page, false, 503), /identification server is unavailable/],
  ["not accepting jobs", (page: Page) => health(page, false), /currently not accepting jobs/],
  ["unreachable", (page: Page) => page.route(`${API}/health`, (route) => route.abort()), /Could not reach the identification server/],
] as const) {
  test(`hides submission when the server is ${name} and links to local installation`, async ({ page }) => {
    await mock(page);
    await page.goto("#/identify");
    await expect(page.getByRole("status")).toHaveText(message);
    await expect(page.getByRole("button", { name: "Run identification", exact: true })).toHaveCount(0);
    await expect(page.getByText("mrdb-identify my_proteins.faa --release v2.2.0 -o verdicts.tsv --json verdicts.json", { exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "mrdb-identify locally" })).toHaveAttribute(
      "href", "https://github.com/CongjianL/MicroRhodoDB#identify-your-own-sequences",
    );
    await expect(page.getByRole("link", { name: "identification container image" })).toHaveAttribute(
      "href", "https://github.com/CongjianL/MicroRhodoDB/blob/main/server/README.md#local-identification-with-the-image",
    );
    await expect(page.getByText(/TSV \(for reading\) and JSON \(for programs\)/)).toBeVisible();
  });
}

test("offers local identification when the server serves a different release", async ({ page }) => {
  await health(page, true, 200, "1.7.0");
  await page.goto("#/identify");
  await expect(page.getByRole("status")).toHaveText(
    "The identification server uses MicroRhodoDB v1.7.0. Identification requires v2.2.0.",
  );
  await expect(page.getByLabel("Protein FASTA")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Run identification", exact: true })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "mrdb-identify locally", exact: true })).toBeVisible();
});

for (const [status, response, message] of [
  [429, { error: "rate_limited", detail: "try again later" }, "The submission rate limit was reached. Try again in 90 seconds."],
  [413, { error: "too_large", detail: "the request is larger than the server limit; use the local option" },
    "the request is larger than the server limit; use the local option"],
] as const) {
  test(`explains HTTP ${status} after submission and keeps the FASTA available`, async ({ page }) => {
    await health(page);
    await page.route(`${API}/jobs`, (route) => json(route, response, status, status === 429 ? { "Retry-After": "90" } : {}));
    await page.goto("#/identify");
    await page.getByRole("button", { name: "Load example" }).click();
    await page.getByRole("button", { name: "Run identification", exact: true }).click();
    await expect(page.getByRole("alert")).toHaveText(message);
    await expect(page.getByLabel("Protein FASTA")).toHaveValue(/^>P02945/);
    await expect(page).toHaveURL(/#\/identify$/);
  });
}

test("refuses invalid FASTA inline, then accepts a FASTA file", async ({ page }) => {
  await health(page);
  const submissions: (string | null)[] = [];
  await page.route(`${API}/jobs`, (route) => {
    submissions.push(route.request().postDataJSON().fasta);
    return json(route, job("queued"), 202);
  });
  await page.route(JOB, (route) => json(route, job("queued")));
  await page.goto("#/identify");
  const fasta = page.getByLabel("Protein FASTA");
  await fasta.fill(">short\nMM");
  await expect(fasta).toHaveAttribute("aria-invalid", "true");
  await expect(page.locator("#identify-fasta-error")).toHaveText(/at least 30 residues/);
  await page.getByRole("button", { name: "Run identification", exact: true }).click();
  expect(submissions).toEqual([]);

  const uploaded = `>uploaded\r\n${"M".repeat(30)}\r\n`;
  await page.getByLabel("Choose FASTA file").setInputFiles({
    name: "queries.faa", mimeType: "text/plain", buffer: Buffer.from(uploaded),
  });
  await expect(fasta).toHaveValue(/^>uploaded\nM+/);
  await expect(fasta).toHaveAttribute("aria-invalid", "false");
  await page.getByRole("button", { name: "Run identification", exact: true }).click();
  await expect(page).toHaveURL(IDENTIFY_E2E_URL + JOBS_HASH);
  expect(submissions).toEqual([uploaded]);
});

for (const tab of ["local", "submit", "unknown"]) {
  test(`cleans a legacy Identify bookmark (${tab}) without adding history`, async ({ page }) => {
    await health(page);
    await page.goto("#/help");
    await page.goto(`#/identify?${new URLSearchParams({ tab })}`);
    await expect(page.getByLabel("Protein FASTA")).toBeVisible();
    await expect(page).toHaveURL(IDENTIFY_E2E_URL + "#/identify");
    await expect(page.getByRole("tablist")).toHaveCount(0);
    await page.goBack();
    await expect(page).toHaveURL(IDENTIFY_E2E_URL + "#/help");
  });
}

for (const scenario of ["one", "two", "oversized", "invalid UTF-8"] as const) {
  test(`handles a FASTA drop: ${scenario}`, async ({ page }) => {
    await health(page, true, 200, "2.2.0", { ...LIMITS, max_bytes: 64 });
    await page.goto("#/identify");
    const field = page.getByLabel("Protein FASTA");
    const zone = page.getByTestId("identify-dropzone");
    const original = ">original\n" + "M".repeat(30);
    const replacement = ">replacement\n" + "M".repeat(30);
    await field.fill(original);
    const transfer = await page.evaluateHandle(({ scenario, replacement }) => {
      const dt = new DataTransfer();
      let content: BlobPart = replacement;
      if (scenario === "oversized") content = "M".repeat(65);
      if (scenario === "invalid UTF-8") content = new Uint8Array([255]);
      dt.items.add(new File([content], "one.faa"));
      if (scenario === "two") dt.items.add(new File([replacement], "two.faa"));
      return dt;
    }, { scenario, replacement });
    await zone.dispatchEvent("dragenter", { dataTransfer: transfer });
    await field.dispatchEvent("dragenter", { dataTransfer: transfer });
    await zone.dispatchEvent("dragleave", { dataTransfer: transfer });
    await zone.dispatchEvent("dragover", { dataTransfer: transfer });
    const hint = page.getByText("Drop a FASTA file to load it");
    await expect(hint).toBeVisible();
    await zone.dispatchEvent("drop", { dataTransfer: transfer });
    await expect(hint).toHaveCount(0);
    if (scenario === "one") await expect(field).toHaveValue(replacement);
    if (scenario === "two") {
      await expect(page.locator("#identify-fasta-error")).toHaveText("Drop one FASTA file at a time.");
      await expect(field).toHaveValue(original);
    }
    if (scenario === "oversized") await expect(page.locator("#identify-fasta-error")).toContainText("The FASTA exceeds 64 bytes.");
    if (scenario === "invalid UTF-8") await expect(page.locator("#identify-fasta-error")).toHaveText("The FASTA file is not UTF-8 text.");
  });
}

test("empty and directory drops leave the current sequence in place", async ({ page }) => {
  await health(page);
  await page.goto("#/identify");
  const field = page.getByLabel("Protein FASTA");
  for (const directory of [false, true]) {
    const fasta = `>${directory ? "directory" : "empty"}\n` + "M".repeat(30);
    await field.fill(fasta);
    const transfer = await page.evaluateHandle((directory) => {
      const data = new DataTransfer();
      if (directory) {
        data.items.add(new File([], "folder"));
        // A synthetic File has no filesystem entry. Model the entry supplied by a directory drag.
        Object.defineProperty(data, "items", { value: [{ webkitGetAsEntry: () => ({ isDirectory: true }) }] });
      } else {
        Object.defineProperty(data, "types", { value: ["Files"] });
      }
      return data;
    }, directory);
    await page.getByTestId("identify-dropzone").dispatchEvent("drop", { dataTransfer: transfer });
    await expect(page.locator("#identify-fasta-error")).toHaveText("Drop a FASTA file here.");
    await expect(field).toHaveValue(fasta);
  }
});

test("ignores a second file while submitting", async ({ page }) => {
  await health(page);
  await page.route(`${API}/jobs`, () => {});
  await page.goto("#/identify");
  const original = ">private\n" + "M".repeat(30);
  const field = page.getByLabel("Protein FASTA");
  await field.fill(original);
  await page.getByRole("button", { name: "Run identification", exact: true }).click();
  await expect(page.getByLabel("Choose FASTA file")).toBeDisabled();
  const transfer = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    data.items.add(new File([">replacement"], "replacement.faa"));
    return data;
  });
  const zone = page.getByTestId("identify-dropzone");
  await zone.dispatchEvent("dragenter", { dataTransfer: transfer });
  await expect(page.getByText("Drop a FASTA file to load it")).toHaveCount(0);
  await zone.dispatchEvent("drop", { dataTransfer: transfer });
  await expect(field).toHaveValue(original);
});

test("outside drops prevent file navigation only while Identify is mounted", async ({ page }) => {
  await health(page, false);
  await page.goto("#/identify");
  await expect(page.getByRole("status")).toContainText("not accepting jobs");
  const canceled = () => page.evaluate(() => ["Files", "text/plain"].map((type) => {
    const transfer = new DataTransfer();
    if (type === "Files") transfer.items.add(new File(["query"], "query.faa"));
    else transfer.setData(type, "query");
    return ["dragover", "drop"].map((name) => !document.body.dispatchEvent(new DragEvent(name, {
      cancelable: true, bubbles: true, dataTransfer: transfer,
    })));
  }));
  expect(await canceled()).toEqual([[true, true], [false, false]]);
  await page.goto("#/help");
  await expect(page.getByRole("heading", { name: "Help", exact: true })).toBeVisible();
  expect(await canceled()).toEqual([[false, false], [false, false]]);
});

test("slows hidden job polling and returns to the visible cadence", async ({ page }) => {
  await page.clock.install();
  await page.addInitScript(() => {
    Object.defineProperty(document, "hidden", { configurable: true, value: true });
  });
  let polls = 0;
  await page.route(JOB, (route) => {
    polls++;
    return json(route, job("queued"));
  });
  await page.goto(JOB_HASH);
  await expect(page.getByRole("status")).toHaveText("Checking identification status…");
  await page.clock.fastForward(12_000);
  expect(polls).toBe(0);
  await page.clock.fastForward(49_000);
  await expect(page.getByRole("status")).toHaveText("Queued · position 2");
  expect(polls).toBe(1);
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await page.clock.fastForward(4_500);
  await expect.poll(() => polls).toBe(2);
});

test("stops polling after repeated outages and lets the user resume when the server recovers", async ({ page }) => {
  await page.clock.install();
  let polls = 0;
  await page.route(JOB, (route) => ++polls <= 4
    ? json(route, { error: "unavailable" }, 503, { "Retry-After": "20" })
    : json(route, job("running")));
  await page.goto(JOB_HASH);
  await expect(page.getByRole("alert")).toContainText("This page will check again automatically.");
  await page.clock.fastForward(15_000);
  expect(polls).toBe(1);
  for (let next = 2; next <= 4; next++) {
    await page.clock.fastForward(21_000);
    await expect.poll(() => polls).toBe(next);
  }
  const retry = page.getByRole("button", { name: "Check status again" });
  await expect(retry).toBeVisible();
  await page.clock.fastForward(60_000);
  expect(polls).toBe(4);
  await retry.click();
  await expect(page.getByRole("status")).toContainText("Running");
  expect(polls).toBe(5);
});

test("accepts an uploaded FASTA at the server's configured minimum", async ({ page }) => {
  await health(page, true, 200, "2.2.0", { ...LIMITS, min_length: 29 });
  const fasta = `>short\n${"M".repeat(29)}\n`;
  await page.route(`${API}/jobs`, (route) => {
    expect(route.request().postDataJSON().fasta).toBe(fasta);
    return json(route, job("queued"), 202);
  });
  await page.route(JOB, (route) => json(route, job("queued")));
  await page.goto("#/identify");
  await page.getByLabel("Choose FASTA file").setInputFiles({
    name: "queries.faa", mimeType: "text/plain", buffer: Buffer.from(fasta),
  });
  await expect(page.getByLabel("Protein FASTA")).toHaveAttribute("aria-invalid", "false");
  await page.getByRole("button", { name: "Run identification", exact: true }).click();
  await expect(page).toHaveURL(IDENTIFY_E2E_URL + JOBS_HASH);
});

test("the online submission form fits a phone viewport and has no serious accessibility violations", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await health(page);
  await page.goto("#/identify");
  await expect(page.getByLabel("Protein FASTA")).toBeVisible();
  await expect(page.getByText("MAFFT + EPA-ng", { exact: true })).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "TM helices" })).toBeChecked();
  await expect(page.getByRole("checkbox", { name: "Nearest records" })).toBeChecked();
  await expect(page.getByLabel("Reference set")).toBeVisible();
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.filter((violation) => violation.impact === "serious" || violation.impact === "critical")).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1);
});

test("validates nearest parameters while they are enabled", async ({ page }) => {
  await health(page);
  let submissions = 0;
  await page.route(`${API}/jobs`, (route) => { submissions++; return json(route, job("queued"), 202); });
  await page.route(JOB, (route) => json(route, job("queued")));
  await page.goto("#/identify");
  const max = page.getByLabel("Max nearest records");
  await max.fill("99");
  await page.getByLabel("E-value").fill("0");
  await expect(page.getByLabel("E-value")).toHaveJSProperty("validationMessage", "E-value must be greater than 0.");
  await page.getByRole("button", { name: "Load example" }).click();
  await page.getByRole("button", { name: "Run identification", exact: true }).click();
  await expect(max).toBeFocused();
  expect(submissions).toBe(0);
  await page.getByRole("checkbox", { name: "Nearest records" }).uncheck();
  await expect(max).toBeVisible();
  await expect(max).toBeDisabled();
  await page.getByRole("button", { name: "Run identification", exact: true }).click();
  await expect(page).toHaveURL(IDENTIFY_E2E_URL + JOBS_HASH);
  expect(submissions).toBe(1);
});

const REGISTRY_KEY = "mrdb.identify.jobs.v1";
const FASTA = `>saved_query\n${"M".repeat(32)}\n`;
const SAVED = {
  id: ID, name: "Saved analysis", created: SUBMITTED, expires: EXPIRES, queries: 1,
  options: { tm: false, nearest: false },
  search: { reference_set: "E2", max_nearest: 12, evalue: 1e-8, min_identity: 60 },
  status: "failed", error: "Identification timed out.",
};

function seedJobs(page: Page, jobs: (typeof SAVED)[]) {
  return page.addInitScript(({ key, jobs }) => localStorage.setItem(key, JSON.stringify(jobs)), { key: REGISTRY_KEY, jobs });
}

test("resubmits the original FASTA, name, optional analyses and search settings", async ({ page }) => {
  await seedJobs(page, [SAVED]);
  await health(page);
  await page.route(`${JOB}/queries.faa`, (route) => route.fulfill({ headers: CORS, contentType: "text/plain", body: FASTA }));
  await page.goto(JOBS_HASH);
  const card = page.getByRole("article", { name: "Job Saved analysis" });
  await expect(card.getByText(SAVED.error)).toBeVisible();
  await card.getByRole("button", { name: "Resubmit" }).click();
  await expect(page).toHaveURL(IDENTIFY_E2E_URL + "#/identify");
  await expect(page.getByLabel("Protein FASTA")).toHaveValue(FASTA);
  await expect(page.getByLabel("Job name")).toHaveValue(SAVED.name);
  await expect(page.getByRole("checkbox", { name: "TM helices" })).not.toBeChecked();
  await expect(page.getByRole("checkbox", { name: "Nearest records" })).not.toBeChecked();
  await expect(page.getByLabel("Reference set")).toHaveValue("E2");
  await expect(page.getByLabel("Reference set")).toBeDisabled();
  await expect(page.getByLabel("Max nearest records")).toHaveValue("12");
  await expect(page.getByLabel("E-value")).toHaveValue("1e-8");
  await expect(page.getByLabel("Minimum identity (%)")).toHaveValue("60");
});

for (const status of [204, 404]) {
  test(`confirms deletion and removes the job after HTTP ${status}`, async ({ page }) => {
    await seedJobs(page, [SAVED]);
    let deletes = 0;
    await page.route(JOB, (route) => {
      expect(route.request().method()).toBe("DELETE");
      deletes++;
      return status === 404 ? json(route, { error: "not_found" }, 404) : route.fulfill({ status, headers: CORS });
    });
    await page.goto(JOBS_HASH);
    const remove = page.getByRole("button", { name: "Delete job Saved analysis" });
    page.once("dialog", (dialog) => dialog.dismiss());
    await remove.click();
    await expect(remove).toBeVisible();
    expect(deletes).toBe(0);
    page.once("dialog", async (dialog) => {
      expect(dialog.message()).toContain("Saved analysis");
      await dialog.accept();
    });
    await remove.click();
    await expect(page.getByText("No jobs from this browser yet")).toBeVisible();
    await expect(page.getByRole("link", { name: "Your jobs 0" })).toBeVisible();
    expect(await page.evaluate((key) => JSON.parse(localStorage.getItem(key)!), REGISTRY_KEY)).toEqual([]);
    expect(deletes).toBe(1);
  });
}

test("copies the absolute result link", async ({ page, context }) => {
  await seedJobs(page, [SAVED]);
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto(JOBS_HASH);
  const region = page.getByRole("article", { name: "Job Saved analysis" }).locator("p[aria-live=polite]");
  await expect(region).toBeEmpty();
  const original = await region.elementHandle();
  await page.getByRole("button", { name: "Copy link" }).click();
  await expect(region).toHaveText("Result link copied.");
  expect(await original!.evaluate((element) => element.isConnected && element.textContent)).toBe("Result link copied.");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(IDENTIFY_E2E_URL + JOB_HASH);
});

test("treats a locally expired job as expired without a server request and restores its settings", async ({ page }) => {
  const expired = {
    ...SAVED, status: "queued", created: new Date(Date.now() - 8 * 86_400_000).toISOString(), expires: SUBMITTED,
  };
  await seedJobs(page, [expired]);
  await health(page);
  const requests: string[] = [];
  page.on("request", (request) => { if (request.url().startsWith(JOB)) requests.push(request.url()); });
  await page.goto(JOBS_HASH);
  const card = page.getByRole("article", { name: "Job Saved analysis" });
  await expect(card.getByText("Expired", { exact: true })).toBeVisible();
  await card.getByRole("button", { name: "Resubmit" }).click();
  await expect(page.getByRole("status")).toContainText("The sequences are gone.");
  await expect(page.getByLabel("Protein FASTA")).toHaveValue("");
  await expect(page.getByLabel("Job name")).toHaveValue(SAVED.name);
  await expect(page.getByLabel("Reference set")).toHaveValue("E2");
  await expect(page.getByRole("checkbox", { name: "TM helices" })).not.toBeChecked();
  await page.getByRole("link", { name: "Your jobs 1" }).click();
  await page.getByRole("button", { name: "Remove job Saved analysis" }).click();
  await expect(page.getByText("No jobs from this browser yet")).toBeVisible();
  expect(requests).toEqual([]);
});

test("records a 404 as expired and stops polling", async ({ page }) => {
  await page.clock.install();
  await seedJobs(page, [{ ...SAVED, status: "queued" }]);
  let requests = 0;
  await page.route(JOB, (route) => { requests++; return json(route, { error: "not_found" }, 404); });
  await page.goto(JOBS_HASH);
  await expect(page.getByText("Expired", { exact: true })).toBeVisible();
  await page.clock.fastForward(30_000);
  expect(requests).toBe(1);
  expect(await page.evaluate((key) => JSON.parse(localStorage.getItem(key)!)[0].status, REGISTRY_KEY)).toBe("expired");
});

test("submits and shows jobs with local storage blocked", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, "localStorage", { get() { throw new DOMException("Blocked", "SecurityError"); } });
  });
  await health(page);
  await page.route(`${API}/jobs`, (route) => json(route, job("queued"), 202));
  await page.route(JOB, (route) => json(route, job("queued")));
  await page.goto("#/identify");
  await expect(page.getByText(/Jobs will not be remembered in this browser/)).toBeVisible();
  await page.getByRole("button", { name: "Load example" }).click();
  await page.getByRole("button", { name: "Run identification", exact: true }).click();
  await expect(page).toHaveURL(IDENTIFY_E2E_URL + JOBS_HASH);
  await expect(page.getByText(/Jobs will not be remembered in this browser/)).toBeVisible();
  await expect(page.getByRole("article", { name: "Job P02945 +1 more" })).toBeVisible();
  await page.reload();
  await expect(page.getByText("No jobs from this browser yet")).toBeVisible();
});

test("stacks job cards at 390 px with accessible actions", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await seedJobs(page, [{ ...SAVED, name: "A".repeat(80) }]);
  await page.goto(JOBS_HASH);
  const card = page.getByRole("article", { name: /^Job / });
  await expect(card.getByRole("button", { name: "Resubmit" })).toBeVisible();
  expect(await card.evaluate((element) => getComputedStyle(element).gridTemplateColumns.split(" "))).toHaveLength(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.filter((violation) => violation.impact === "serious" || violation.impact === "critical")).toEqual([]);
});

test("sends opted-in notifications and updates the title while hidden, then clears the count on focus", async ({ page }) => {
  await page.clock.install();
  await seedJobs(page, [{ ...SAVED, status: "queued" }]);
  await page.addInitScript(() => {
    const notifications: string[] = [];
    class FakeNotification {
      static permission = "default";
      static async requestPermission() { return this.permission = "granted"; }
      constructor(title: string) { notifications.push(title); }
    }
    Object.defineProperty(window, "Notification", { value: FakeNotification });
    Object.defineProperty(window, "testNotifications", { value: notifications });
  });
  let current: "running" | "done" = "running";
  await page.route(JOB, (route) => json(route, job(current)));
  await page.route(`${JOB}/verdicts.json`, (route) =>
    route.fulfill({ headers: CORS, contentType: "application/json", body: VERDICTS }));
  await page.goto(JOBS_HASH);
  await expect(page.getByText("Running", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Notify me when jobs finish" }).click();
  await expect(page.getByText("Browser notifications on")).toBeVisible();
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", { configurable: true, value: true });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  current = "done";
  await page.clock.fastForward(12_000);
  await expect(page).toHaveTitle("Your jobs - MicroRhodoDB");
  await page.clock.fastForward(49_000);
  await expect(page.getByRole("status")).toContainText("Saved analysis has finished.");
  await expect(page).toHaveTitle("(1) Your jobs - MicroRhodoDB");
  expect(await page.evaluate(() => Reflect.get(window, "testNotifications"))).toEqual(["Saved analysis has finished"]);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page).toHaveTitle("Your jobs - MicroRhodoDB");
});

const PROTEOME_LIMITS = {
  accepting_jobs: true, max_proteins: 100000, max_bytes: 50000000, max_upload_bytes: 50500000,
  min_length: 30, max_length: 5000, rate_limit: 3, max_domain: 2000,
};
const PROTEOME_SUMMARY = {
  total_proteins: 7, with_domain: 4, without_domain: 1, too_short: 1, too_long: 1, nucleotide_like: 1,
  novel_family_hits: [{ query: "q_A0A0G4E9A8", novel_family_hit: "bestrhodopsin" }],
};

test("scans a dropped gzip proteome and reuses the result views at 390 px", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await health(page, true, 200, "2.2.0", LIMITS, { proteome_limits: PROTEOME_LIMITS });
  const archive = gzipSync(">protein\nMKWPLV\n");
  const verdicts = JSON.parse(VERDICTS);
  verdicts.verdicts = verdicts.verdicts.filter((entry: { query: string }) => entry.query !== "q_ubiquitin");
  let done = false;
  let placing = false;
  let finishUpload!: () => void;
  const waitForUpload = new Promise<void>((resolve) => { finishUpload = resolve; });
  const scan = { kind: "proteome", file_only: false, queries: 7 };
  await page.route(`${API}/proteome-jobs`, async (route) => {
    if (route.request().method() === "OPTIONS") return route.fulfill({ status: 204, headers: CORS });
    expect(route.request().headers()["content-type"]).toBe("application/gzip");
    expect(route.request().postDataBuffer()).toEqual(archive);
    await waitForUpload;
    return json(route, { ...job("queued"), ...scan }, 202);
  });
  await page.route(JOB, (route) => json(route, {
    ...job(done ? "done" : "running"), ...scan,
    stage: placing
      ? { step: 2, of: 5, stage: "placement", label: "Placing on the reference tree", proteins_scanned: 7, proteins_total: 7 }
      : { step: 1, of: 1, stage: "scan", label: "Scanning proteins", proteins_scanned: 3, proteins_total: 7 },
    urls: { nearest_tsv: `/api/jobs/${ID}/nearest.tsv`, alignment_faa: `/api/jobs/${ID}/alignment.faa` },
  }));
  await page.route(`${JOB}/summary.json`, (route) => json(route, PROTEOME_SUMMARY));
  await page.route(`${JOB}/verdicts.json`, (route) => json(route, verdicts));

  await page.goto("#/identify");
  await page.getByRole("button", { name: "Proteome scan", exact: true }).click();
  const input = page.getByLabel("Choose proteome FASTA");
  for (const extension of [".fa", ".faa", ".fas", ".fasta", ".pep", ".aa", ".txt"]) {
    await expect(input).toHaveAttribute("accept", new RegExp(`${extension.replace(".", "\\.")},${extension.replace(".", "\\.")}\\.gz`));
  }
  await expect(page.getByRole("checkbox", { name: "Download files only" })).toHaveAccessibleDescription(
    "Get the result files without opening individual protein reports.");
  const file = await page.evaluateHandle((bytes) => {
    const transfer = new DataTransfer();
    transfer.items.add(new File([new Uint8Array(bytes)], "proteome.faa.gz", { type: "application/gzip" }));
    return transfer;
  }, [...archive]);
  await page.getByTestId("proteome-dropzone").dispatchEvent("drop", { dataTransfer: file });
  await expect(page.getByText("proteome.faa.gz", { exact: true })).toBeVisible();

  async function checkMobile() {
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    const report = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
    expect(report.violations.filter(({ impact }) => impact === "serious" || impact === "critical")).toEqual([]);
  }
  await checkMobile();
  await page.getByRole("button", { name: "Scan proteome" }).click();
  await expect(page.getByRole("progressbar", { name: "Proteome upload progress" })).toBeVisible();
  finishUpload();
  await expect(page).toHaveURL(IDENTIFY_E2E_URL + JOBS_HASH);
  const card = page.getByRole("article", { name: "Job proteome.faa.gz" });
  await expect(card.getByText("Proteome scan", { exact: true })).toBeVisible();
  await expect(card.getByText("Scanning proteins · 3 of 7 proteins scanned")).toBeVisible();
  placing = true;
  await expect(card.getByText("Step 2 of 5 · Placing on the reference tree")).toBeVisible();
  await expect(card.getByRole("progressbar", { name: "Proteome scan progress" })).toHaveCount(0);
  done = true;
  await card.getByRole("link", { name: "View results" }).click();
  const summary = page.getByRole("region", { name: "Proteome summary" });
  await expect(summary.getByText("Total proteins", { exact: true })).toBeVisible();
  await expect(summary.getByText("Too short", { exact: true })).toBeVisible();
  await expect(summary.getByText("Too long", { exact: true })).toBeVisible();
  await expect(summary.getByText("Nucleotide-like proteins", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Download summary JSON" })).toHaveAttribute("href", `${JOB}/summary.json`);
  await expect(page.getByRole("link", { name: "Download alignment FASTA" })).toBeVisible();
  await expect(page.getByRole("link", { name: "q_A0A0G4E9A8" })).toBeVisible();
  await expect(page.getByRole("link", { name: "q_ubiquitin" })).toHaveCount(0);
  await checkMobile();
});

test("shows when a queued sequence job is waiting for a proteome", async ({ page }) => {
  await page.route(JOB, (route) => json(route, { ...job("queued"), waiting_for_proteome: true }));
  await page.goto(JOB_HASH);
  await expect(page.getByText("Queued · position 2", { exact: true })).toBeVisible();
  await expect(page.getByText("May wait for a proteome scan in progress.", { exact: true })).toBeVisible();
});

test("a file-only scan offers downloads without loading query views", async ({ page }) => {
  await page.route(JOB, (route) => json(route, { ...job("done"), kind: "proteome", file_only: true, queries: 7 }));
  await page.route(`${JOB}/summary.json`, (route) => json(route, PROTEOME_SUMMARY));
  let reads = 0;
  await page.route(`${JOB}/verdicts.json`, (route) => { reads++; return route.abort(); });
  await page.goto(`${JOB_HASH}/query/1`);
  await expect(page.getByRole("link", { name: "Download JSON" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Download summary JSON" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Proteome summary" })).toContainText("Total proteins");
  await expect(page.getByText("File-only results")).toBeVisible();
  await expect(page.getByText(/package unavailable|nearest record settings unavailable/i)).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Result views" })).toHaveCount(0);
  expect(reads).toBe(0);
});

test("dropping a folder leaves the selected proteome in place", async ({ page }) => {
  await health(page, true, 200, "2.2.0", LIMITS, { proteome_limits: PROTEOME_LIMITS });
  await page.goto("#/identify");
  await page.getByRole("button", { name: "Proteome scan", exact: true }).click();
  await page.getByLabel("Choose proteome FASTA").setInputFiles({
    name: "original.faa", mimeType: "text/plain", buffer: Buffer.from(">protein\nMKWPLV\n"),
  });
  const folder = await page.evaluateHandle(() => {
    const transfer = new DataTransfer();
    transfer.items.add(new File(["folder"], "folder"));
    Object.defineProperty(transfer, "items", { value: [{ webkitGetAsEntry: () => ({ isDirectory: true }) }] });
    return transfer;
  });
  await page.getByTestId("proteome-dropzone").dispatchEvent("drop", { dataTransfer: folder });
  await expect(page.getByRole("alert")).toHaveText("Drop a proteome FASTA file here.");
  await expect(page.getByText("original.faa", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Scan proteome" })).toBeEnabled();
});
