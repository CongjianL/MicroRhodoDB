import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { buildCsp } from "../../csp.config";
import { IDENTIFY_E2E_URL, MOCK_IDENTIFY_ORIGIN } from "../identifyE2eConfig";

const API = `${MOCK_IDENTIFY_ORIGIN}/api`;
const ID = "aB_01-XYZ".padEnd(32, "x");
const JOB = `${API}/job`;
const JOB_HASH = "#/identify/job";
const SUBMITTED = "2026-12-07T10:00:00Z";
const EXPIRES = "2026-12-14T10:00:00Z";
const VERDICTS = readFileSync(new URL("../fixtures/identify/verdicts_v1.7.0.json", import.meta.url), "utf8");
const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Expose-Headers": "Retry-After",
  "Access-Control-Allow-Headers": "Authorization", "Access-Control-Allow-Methods": "GET, POST" };
const LIMITS = { max_sequences: 500, max_bytes: 1_000_000, min_length: 30, max_length: 5000 };

test.use({ baseURL: IDENTIFY_E2E_URL });

function json(route: Route, body: unknown, status = 200, headers: Record<string, string> = {}) {
  return route.fulfill({ status, json: body, headers: { ...CORS, ...headers } });
}

function health(page: Page, accepting = true, status = 200, datasetRelease = "1.7.0", limits = LIMITS) {
  return page.route(`${API}/health`, (route) => json(route, {
    status: status === 200 ? "ok" : "unavailable", accepting_jobs: accepting,
    dataset_release: status === 200 ? datasetRelease : null,
    release_tag: status === 200 ? `v${datasetRelease}` : null,
    fasta_limits: limits,
  }, status));
}

function job(status: "queued" | "running" | "done" | "failed", error: string | null = null) {
  return { id: ID, status, submitted: SUBMITTED, expires: EXPIRES, position: status === "queued" ? 2 : null, error };
}

async function openJob(page: Page) {
  await page.goto(JOB_HASH);
  await page.getByLabel("Identification job ID").fill(ID);
  await page.getByRole("button", { name: "Open job" }).click();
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
  await expect(page.getByRole("tab", { name: "Submit sequences" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByText(/confidential or unpublished sequences/)).toBeVisible();
  const fasta = page.getByLabel("Protein FASTA");
  await expect(fasta).toHaveValue(`>query\n${sequence}`);

  await page.reload();
  await expect(fasta).toHaveValue("");
  expect(submissions).toBe(0);
});

test("submits the example and shows queued, running and downloadable verdicts", async ({ page }) => {
  await page.clock.install();
  await health(page);
  let polls = 0;
  const states = ["queued", "running", "done"] as const;
  await page.route(`${API}/jobs`, (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().headers()["content-type"]).toMatch(/^text\/plain/);
    expect(route.request().postData()).toMatch(/^>P02945 [^\n]+\n[A-Z]+\n>ubiquitin\n[A-Z]+\n$/);
    return json(route, job("queued"), 202);
  });
  await page.route(JOB, (route) => json(route, job(states[Math.min(polls++, states.length - 1)])));
  await page.route(`${JOB}/verdicts.json`, (route) =>
    route.fulfill({ headers: CORS, contentType: "application/json", body: VERDICTS }));
  await page.route(`${JOB}/verdicts.tsv`, (route) => route.fulfill({
    contentType: "text/tab-separated-values", body: "query\tdetection\n",
    headers: { ...CORS, "Content-Disposition": 'attachment; filename="verdicts.tsv"' },
  }));
  const pageErrors: string[] = [];
  const consoleMessages: string[] = [];
  const requests: { url: string; headers: Record<string, string>; body: string | null }[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  page.on("console", (message) => consoleMessages.push(`${message.text()} ${message.location().url}`));
  page.on("request", (request) => requests.push({ url: request.url(), headers: request.headers(), body: request.postData() }));

  await page.goto("#/identify");
  await expect(page.locator('meta[http-equiv="Content-Security-Policy"]')).toHaveAttribute("content", buildCsp(MOCK_IDENTIFY_ORIGIN));
  await expect(page.getByText(/confidential or unpublished sequences/)).toBeVisible();
  await expect(page.getByText(/deleted 7 days after submission/)).toBeVisible();
  await page.getByRole("button", { name: "Load example" }).click();
  await page.getByRole("button", { name: "Submit", exact: true }).click();
  await expect(page).toHaveURL(IDENTIFY_E2E_URL + JOB_HASH);
  await expect(page).toHaveTitle("Identification results - MicroRhodoDB");
  await expect(page.getByRole("status")).toHaveText("Queued · Position 2");
  await page.clock.fastForward(2200);
  await expect(page.getByRole("status")).toHaveText("Running");
  await page.clock.fastForward(4200);
  await expect(page.getByTestId("identify-row")).toHaveCount(5);
  await expect(page.getByTestId("identify-row").filter({ hasText: "q_P02945" })).toContainText("Type-I rhodopsin");
  await expect(page.getByTestId("identify-hint-caveat")).toContainText("hypothesis");
  await expect(page.locator("time").first()).toHaveAttribute("datetime", SUBMITTED);
  await expect(page.locator("time").last()).toHaveAttribute("datetime", EXPIRES);
  await expect(page.getByText(/Save this job ID to reopen the verdicts/)).toBeVisible();

  for (const format of ["json", "tsv"]) {
    const button = page.getByRole("button", { name: `Download verdicts.${format}` });
    const download = page.waitForEvent("download");
    await button.click();
    expect((await download).suggestedFilename()).toBe(`verdicts.${format}`);
  }
  await page.clock.fastForward(12_000);
  expect(polls).toBe(3);
  expect(pageErrors).toEqual([]);
  expect(consoleMessages.join("\n")).not.toMatch(new RegExp(`${ID}|MLELLPTAVEGVSQAQ`));
  for (const request of requests) {
    expect(`${request.url} ${request.headers.referer ?? ""}`).not.toMatch(new RegExp(`${ID}|MLELLPTAVEGVSQAQ`));
    if (request.url.startsWith(JOB) && request.url !== `${API}/jobs`) {
      expect(request.headers.authorization).toBe(`Bearer ${ID}`);
      expect(request.headers.referer).toBeUndefined();
    } else {
      expect(request.headers.authorization).toBeUndefined();
    }
    if (request.url !== `${API}/jobs`) expect(request.body ?? "").not.toContain("MLELLPTAVEGVSQAQ");
  }
  expect(await page.evaluate(() => JSON.stringify(history.state))).not.toContain(ID);
  await page.goBack();
  await expect(page).toHaveURL(`${IDENTIFY_E2E_URL}#/identify`);
  await page.goForward();
  await expect(page).toHaveURL(`${IDENTIFY_E2E_URL}${JOB_HASH}`);
  await page.reload();
  await expect(page.getByRole("status").filter({ hasText: "Identification complete" })).toBeVisible();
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
  await openJob(page);
  await expect(page.getByRole("status")).toHaveText("Identification failed");
  await expect(page.getByRole("alert")).toHaveText("Identification timed out after 900 seconds.");
  await page.clock.fastForward(12_000);
  expect(polls).toBe(1);
  expect(verdictRequests).toBe(0);
});

test("says when a job has expired or is unknown", async ({ page }) => {
  const messages: string[] = [];
  page.on("console", (message) => messages.push(`${message.text()} ${message.location().url}`));
  await page.route(JOB, (route) => json(route, { error: "not_found", detail: "no such identification job" }, 404));
  await openJob(page);
  await expect(page.getByRole("alert")).toHaveText("This identification job has expired or its ID is unknown.");
  await expect(page.getByTestId("identify-table")).toHaveCount(0);
  expect(messages.join("\n")).not.toContain(ID);
});

test("refuses an online verdict file made against another release", async ({ page }) => {
  const old = JSON.parse(VERDICTS);
  old.dataset_release = "1.6.2";
  await page.route(JOB, (route) => json(route, job("done")));
  await page.route(`${JOB}/verdicts.json`, (route) => json(route, old));
  await openJob(page);
  await expect(page.getByTestId("identify-refusal")).toContainText("was made against MicroRhodoDB v1.6.2");
  await expect(page.getByTestId("identify-refusal")).toContainText("this site serves v1.7.0");
  await expect(page.getByTestId("identify-table")).toHaveCount(0);
});

test("refuses invalid IDs without calling the API or echoing IDs from unexpected URLs", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", (request) => { if (request.url().startsWith(API)) requests.push(request.url()); });
  await page.goto(JOB_HASH);
  await page.getByLabel("Identification job ID").fill("../invalid");
  await page.getByRole("button", { name: "Open job" }).click();
  await expect(page.getByLabel("Identification job ID")).toHaveAttribute("aria-invalid", "true");
  await page.goto(`${JOB_HASH}/${ID}`);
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
  test(`hides submission when the server is ${name} and links to local results`, async ({ page }) => {
    await mock(page);
    await page.goto("#/identify");
    await expect(page.getByRole("status")).toHaveText(message);
    await expect(page.getByRole("button", { name: "Submit", exact: true })).toHaveCount(0);
    await expect(page.getByText("mrdb-identify my_proteins.faa --release v1.7.0 -o verdicts.tsv --json verdicts.json", { exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "installation instructions" })).toHaveAttribute(
      "href", "https://github.com/CongjianL/MicroRhodoDB#identify-your-own-sequences",
    );
    await expect(page.getByRole("link", { name: "identification container image" })).toHaveAttribute(
      "href", "https://github.com/CongjianL/MicroRhodoDB/blob/main/server/README.md#local-identification-with-the-image",
    );
    await page.getByRole("link", { name: "Open local results", exact: true }).click();
    await expect(page).toHaveURL(/#\/identify\?tab=local$/);
    await expect(page.getByRole("tab", { name: "Open local results" })).toBeFocused();
    await expect(page.getByTestId("identify-file")).toBeVisible();
  });
}

test("offers local identification when the server serves a different release", async ({ page }) => {
  await health(page, true, 200, "1.6.2");
  await page.goto("#/identify");
  await expect(page.getByRole("status")).toHaveText(
    "The identification server uses MicroRhodoDB v1.6.2. This website serves v1.7.0.",
  );
  await expect(page.getByLabel("Protein FASTA")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Submit", exact: true })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Open local results", exact: true })).toBeVisible();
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
    await page.getByRole("button", { name: "Submit", exact: true }).click();
    await expect(page.getByRole("alert")).toHaveText(message);
    await expect(page.getByLabel("Protein FASTA")).toHaveValue(/^>P02945/);
    await expect(page).toHaveURL(/#\/identify$/);
  });
}

test("refuses invalid FASTA inline, then accepts a FASTA file", async ({ page }) => {
  await health(page);
  const submissions: (string | null)[] = [];
  await page.route(`${API}/jobs`, (route) => {
    submissions.push(route.request().postData());
    return json(route, job("queued"), 202);
  });
  await page.route(JOB, (route) => json(route, job("queued")));
  await page.goto("#/identify");
  const fasta = page.getByLabel("Protein FASTA");
  await fasta.fill(">short\nMM");
  await expect(fasta).toHaveAttribute("aria-invalid", "true");
  await expect(page.locator("#identify-fasta-error")).toHaveText(/at least 30 residues/);
  await page.getByRole("button", { name: "Submit", exact: true }).click();
  expect(submissions).toEqual([]);

  const uploaded = `>uploaded\r\n${"M".repeat(30)}\r\n`;
  await page.getByLabel("Upload a FASTA file").setInputFiles({
    name: "queries.faa", mimeType: "text/plain", buffer: Buffer.from(uploaded),
  });
  await expect(fasta).toHaveValue(/^>uploaded\nM+/);
  await expect(fasta).toHaveAttribute("aria-invalid", "false");
  await page.getByRole("button", { name: "Submit", exact: true }).click();
  await expect(page).toHaveURL(IDENTIFY_E2E_URL + JOB_HASH);
  expect(submissions).toEqual([uploaded]);
});

test("pauses job polling while the page is hidden", async ({ page }) => {
  await page.clock.install();
  await page.addInitScript(() => {
    Object.defineProperty(document, "hidden", { configurable: true, value: true });
  });
  let polls = 0;
  await page.route(JOB, (route) => {
    polls++;
    return json(route, job("queued"));
  });
  await openJob(page);
  await expect(page.getByText("Checking identification status…", { exact: true })).toBeVisible();
  await page.clock.fastForward(12_000);
  expect(polls).toBe(0);
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect(page.getByText("Queued · Position 2", { exact: true })).toBeVisible();
  expect(polls).toBe(1);
});

test("stops polling after repeated outages and lets the user resume when the server recovers", async ({ page }) => {
  await page.clock.install();
  let polls = 0;
  await page.route(JOB, (route) => ++polls <= 4
    ? json(route, { error: "unavailable" }, 503, { "Retry-After": "20" })
    : json(route, job("running")));
  await openJob(page);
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
  await expect(page.getByRole("status")).toHaveText("Running");
  expect(polls).toBe(5);
});

test("accepts an uploaded FASTA at the server's configured minimum", async ({ page }) => {
  await health(page, true, 200, "1.7.0", { ...LIMITS, min_length: 29 });
  const fasta = `>short\n${"M".repeat(29)}\n`;
  await page.route(`${API}/jobs`, (route) => {
    expect(route.request().postData()).toBe(fasta);
    return json(route, job("queued"), 202);
  });
  await page.route(JOB, (route) => json(route, job("queued")));
  await page.goto("#/identify");
  await page.getByLabel("Upload a FASTA file").setInputFiles({
    name: "queries.faa", mimeType: "text/plain", buffer: Buffer.from(fasta),
  });
  await expect(page.getByLabel("Protein FASTA")).toHaveAttribute("aria-invalid", "false");
  await page.getByRole("button", { name: "Submit", exact: true }).click();
  await expect(page).toHaveURL(IDENTIFY_E2E_URL + JOB_HASH);
});

test("the online submission form fits a phone viewport and has no serious accessibility violations", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await health(page);
  await page.goto("#/identify");
  await expect(page.getByLabel("Protein FASTA")).toBeVisible();
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.filter((violation) => violation.impact === "serious" || violation.impact === "critical")).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1);
});
