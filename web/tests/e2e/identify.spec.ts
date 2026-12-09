/**
 * Seam 4 of identification on the website: #/identify shows a verdict file written by mrdb-identify --json.
 * The file is read in the browser and never sent anywhere; a file made against another release is refused with
 * the reason. The fixture is the one the Python writer test keeps current (tests/test_identify_cli.py).
 */
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { CSP } from "../../csp.config";
import { expect, IDENTIFY_HEALTH_URL, mockIdentifyHealth, test } from "./fixtures";

const FIXTURE = resolve(dirname(fileURLToPath(import.meta.url)), "../fixtures/identify/verdicts_v1.7.0.json");
const upload = (name: string, text: string) => ({ name, mimeType: "application/json", buffer: Buffer.from(text) });

test.describe("Identify page", () => {
  test("shows one verdict per query with record and clade links, the hint marked as a hypothesis", async ({ page }) => {
    await page.goto("#/identify?tab=local");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Identify");
    await page.getByTestId("identify-file").setInputFiles(FIXTURE);
    const rows = page.getByTestId("identify-row");
    await expect(rows).toHaveCount(5);
    const br = rows.filter({ hasText: "q_P02945" });
    await expect(br).toContainText("Type-I rhodopsin");
    await expect(br.getByRole("link", { name: "MR_CLD3_B01" })).toHaveAttribute("href", "#/clade/MR_CLD3_B01");
    await expect(br.getByRole("link", { name: "MRDB000001" }).first()).toHaveAttribute("href", "#/record/MRDB000001");
    await expect(br).toContainText("proton_pump");
    await expect(page.getByTestId("identify-hint-caveat")).toContainText("hypothesis");
    await expect(rows.filter({ hasText: "q_ubiquitin" })).toContainText("Not a rhodopsin");
    await expect(page.getByTestId("identify-provenance")).toContainText("1.7.1");
  });

  test("refuses a file made against another release and says why", async ({ page }) => {
    await page.goto("#/identify?tab=local");
    const doc = JSON.parse(readFileSync(FIXTURE, "utf8"));
    doc.dataset_release = "1.6.2";
    await page.getByTestId("identify-file").setInputFiles(upload("old.json", JSON.stringify(doc)));
    await expect(page.getByTestId("identify-refusal")).toContainText("v1.6.2");
    await expect(page.getByTestId("identify-refusal")).toContainText("v1.7.0");
    await expect(page.getByTestId("identify-row")).toHaveCount(0);
  });

  test("never sends the file anywhere", async ({ page, watch }) => {
    await page.goto("#/identify?tab=local");
    await page.waitForLoadState("networkidle");
    const before = watch.requests.length;
    const posts: string[] = [];
    page.on("request", (r) => { if (r.method() !== "GET" || (r.postData() ?? "").length) posts.push(`${r.method()} ${r.url()}`); });
    await page.getByTestId("identify-file").setInputFiles(FIXTURE);
    await expect(page.getByTestId("identify-row")).toHaveCount(5);
    await page.waitForLoadState("networkidle");
    expect(posts).toEqual([]);
    expect(watch.requests.filter((url) => new URL(url).pathname.startsWith("/api/"))).toEqual([]);
    expect(watch.requests.slice(before).filter((u) => /q_P02945|q_ubiquitin|verdicts/.test(u))).toEqual([]);
  });

  test("the default build offers local results and supports tab keyboard navigation and history", async ({ page, watch }) => {
    await mockIdentifyHealth(page);
    const health = page.waitForRequest(IDENTIFY_HEALTH_URL);
    await page.goto("#/identify");
    const submit = page.getByRole("tab", { name: "Submit sequences" });
    const local = page.getByRole("tab", { name: "Open local results" });
    await expect(submit).toHaveAttribute("aria-selected", "true");
    await expect(page.getByRole("status")).toHaveText("The identification server is currently not accepting jobs.");
    expect((await health).method()).toBe("GET");
    await expect(page.getByRole("button", { name: "Submit", exact: true })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "identification container image" })).toBeVisible();
    await expect(page.locator('meta[http-equiv="Content-Security-Policy"]')).toHaveAttribute("content", CSP);
    await submit.press("ArrowRight");
    await expect(local).toBeFocused();
    await expect(local).toHaveAttribute("aria-selected", "true");
    await expect(page).toHaveURL(/#\/identify\?tab=local$/);
    await expect(page.getByRole("tabpanel", { name: "Open local results" })).toBeVisible();
    await expect(page.getByTestId("identify-file")).toBeVisible();
    await local.press("Home");
    await expect(submit).toBeFocused();
    await expect(submit).toHaveAttribute("aria-selected", "true");
    await expect(page.getByRole("status")).toHaveText("The identification server is currently not accepting jobs.");
    await page.goBack();
    await expect(local).toHaveAttribute("aria-selected", "true");
    expect(new Set(watch.requests.filter((url) => new URL(url).pathname.startsWith("/api/")))).toEqual(new Set([IDENTIFY_HEALTH_URL]));
  });
});
