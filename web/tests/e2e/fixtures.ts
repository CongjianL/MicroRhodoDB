/**
 * Shared E2E fixture: every test fails on any console error, uncaught page error, failed request
 * or HTTP >= 400 response, and records which data files were requested.
 */
import { test as base, expect, type Page } from "@playwright/test";

export interface Watch {
  errors: string[];
  requests: string[];
  /** Data files requested relative to data/v1.7.0/ (e.g. "summary.json", "records/MRDB000001.json"). */
  dataFiles: () => string[];
}

export const HEAVY = [/^records-index\.json$/, /^accessions\.json$/, /^records\//, /^sequences\//, /^publications\.json$/, /^structures-index\.json$/, /^evidence-index\.json$/, /^export_manifest\.json$/];
export const IDENTIFY_HEALTH_URL = "https://microrhododb.org/api/health";

export async function mockIdentifyHealth(page: Page): Promise<void> {
  await page.route(IDENTIFY_HEALTH_URL, (route) => route.fulfill({
    headers: { "Access-Control-Allow-Origin": "*" },
    json: { accepting_jobs: false, dataset_release: "1.7.0", release_tag: "v1.7.0", fasta_limits: {} },
  }));
}

export const test = base.extend<{ watch: Watch }>({
  watch: async ({ page }, use) => {
    const errors: string[] = [];
    const requests: string[] = [];
    page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
    page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
    page.on("requestfailed", (r) => {
      const error = r.failure()?.errorText;
      // Leaving Submit cancels its health request. Blob download cancellation is also expected.
      if (r.url().startsWith("blob:") || (r.url() === IDENTIFY_HEALTH_URL && error === "net::ERR_ABORTED")) return;
      errors.push(`requestfailed: ${r.url()} ${error}`);
    });
    page.on("response", (r) => { if (r.status() >= 400) errors.push(`HTTP ${r.status()}: ${r.url()}`); });
    page.on("request", (r) => requests.push(r.url()));
    const dataFiles = () => requests
      .map((u) => new URL(u).pathname.match(/\/data\/v\d+\.\d+\.\d+\/(.+)$/)?.[1])
      .filter((x): x is string => !!x);
    await use({ errors, requests, dataFiles });
    expect(errors, "console errors / failed requests").toEqual([]);
  },
});

export { expect };

/** Fetch a JSON data file from the served release directory (the same file the app reads). */
export async function dataJson<T>(page: Page, rel: string): Promise<T> {
  const r = await page.request.get(`data/v1.7.0/${rel}`);
  expect(r.ok()).toBe(true);
  return (await r.json()) as T;
}

export const fmt = (n: number) => n.toLocaleString("en-US");

/** No horizontal page overflow: document scroll width never exceeds the viewport. */
export async function expectNoHorizontalOverflow(page: Page) {
  const m = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }));
  expect(m.sw, `scrollWidth ${m.sw} > innerWidth ${m.iw}`).toBeLessThanOrEqual(m.iw);
}

export const visible = (page: Page, testId: string) => page.locator(`[data-testid="${testId}"]:visible`);
