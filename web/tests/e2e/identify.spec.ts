import { CSP } from "../../csp.config";
import { expect, IDENTIFY_HEALTH_URL, mockIdentifyHealth, test } from "./fixtures";

test("the default build checks availability and offers local identification during an outage", async ({ page, watch }) => {
  await mockIdentifyHealth(page);
  const health = page.waitForRequest(IDENTIFY_HEALTH_URL);
  await page.goto("#/identify");
  await expect(page.getByRole("status")).toHaveText("The identification server is currently not accepting jobs.");
  expect((await health).method()).toBe("GET");
  await expect(page.getByRole("button", { name: "Run identification", exact: true })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "mrdb-identify locally" })).toBeVisible();
  await expect(page.getByRole("link", { name: "identification container image" })).toBeVisible();
  await expect(page.locator('meta[http-equiv="Content-Security-Policy"]')).toHaveAttribute("content", CSP);
  expect(new Set(watch.requests.filter((url) => new URL(url).pathname.startsWith("/api/")))).toEqual(new Set([IDENTIFY_HEALTH_URL]));
});
