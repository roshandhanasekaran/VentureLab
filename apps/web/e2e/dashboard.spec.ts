import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("fictional case shows DEMO / FIXTURE and has no serious accessibility violations", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/projects");
  await page.getByRole("button", { name: "Load fictional case" }).click();
  await expect(page.getByRole("status", { name: "DEMO / FIXTURE" })).toBeVisible();
  await expect(page.getByRole("status", { name: "Paid API off" })).toBeVisible();
  await expect(page.locator("option", { hasText: "Predictive Building Controls" })).toHaveCount(1);
  await page.screenshot({
    path: "../../docs/screenshots/dashboard-fixture-1440.png",
    fullPage: true,
  });
  for (const width of [1024, 390]) {
    await page.setViewportSize({ width, height: 800 });
    const overflows = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
    );
    expect(overflows, `horizontal overflow at ${width}px`).toBe(false);
    await page.screenshot({
      path: `../../docs/screenshots/dashboard-fixture-${width}.png`,
      fullPage: true,
    });
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  const results = await new AxeBuilder({ page }).analyze();
  const blocking = results.violations.filter(
    (violation) => violation.impact === "serious" || violation.impact === "critical",
  );
  expect(blocking, JSON.stringify(blocking, null, 2)).toEqual([]);
});
