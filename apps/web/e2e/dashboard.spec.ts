import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const WIDTHS = [1440, 1024, 390] as const;

test("main screens keep the fixture label and pass axe", async ({ page }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/projects");
  await page.getByRole("button", { name: "Load fictional case" }).click();
  await expect(page.getByRole("status", { name: "DEMO / FIXTURE" })).toBeVisible();
  await expect(page.getByRole("status", { name: "Paid API off" })).toBeVisible();
  await expect(page).toHaveURL(/\/p\//);
  const base = page.url().replace(/\/$/, "");

  const screens: [string, string][] = [
    [base, "overview"],
    [`${base}/brief`, "brief"],
    [`${base}/inputs`, "inputs"],
    [`${base}/runs`, "runs"],
    [`${base}/evidence`, "evidence"],
    [`${base}/scenarios`, "scenarios"],
    [`${base}/review`, "review"],
    [`${base}/downloads`, "downloads"],
    ["http://127.0.0.1:5173/projects", "projects"],
    ["http://127.0.0.1:5173/history", "history"],
    ["http://127.0.0.1:5173/settings", "settings"],
  ];

  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: width === 390 ? 800 : 900 });
    for (const [url, name] of screens) {
      await page.goto(url);
      await expect(page.getByRole("status", { name: "DEMO / FIXTURE" })).toBeVisible();
      const overflows = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
      );
      expect(overflows, `horizontal overflow on ${name} at ${width}px`).toBe(false);
      const results = await new AxeBuilder({ page }).analyze();
      const blocking = results.violations.filter(
        (violation) => violation.impact === "serious" || violation.impact === "critical",
      );
      expect(blocking, `${name} ${width} ${JSON.stringify(blocking, null, 2)}`).toEqual([]);
      const shotDir = process.env.UPDATE_SCREENSHOTS === "1"
        ? "../../docs/screenshots"
        : "./test-results/screenshots";
      await page.screenshot({
        path: `${shotDir}/ui-${name}-${width}.png`,
        fullPage: true,
      });
    }
  }

  for (const width of [768, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(base);
    const overflows = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
    );
    expect(overflows, `horizontal overflow on overview at ${width}px`).toBe(false);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(base);
  await page.getByRole("button", { name: "Colour theme" }).click();
  await page.getByRole("menuitem", { name: "dark" }).click();
  await expect(page.locator("html")).toHaveAttribute("class", /dark/);
  await page.evaluate(() => {
    document.documentElement.style.zoom = "2";
  });
  const zoomed = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
  );
  expect(zoomed, "horizontal overflow at 200% zoom").toBe(false);
  await page.evaluate(() => {
    document.documentElement.style.zoom = "";
  });
  await page.setViewportSize({ width: 1024, height: 900 });
  await page.goto(base);
  const rail = page.locator("aside");
  const crumb = page.getByRole("navigation", { name: "Breadcrumb" });
  await expect(rail).toBeVisible();
  await expect(crumb).toBeVisible();
  const boxes = await page.evaluate(() => {
    const railBox = document.querySelector("aside")!.getBoundingClientRect();
    const crumbBox = document.querySelector("nav[aria-label='Breadcrumb']")!.getBoundingClientRect();
    return { railRight: railBox.right, railWidth: railBox.width, crumbLeft: crumbBox.left };
  });
  expect(boxes.railRight <= boxes.crumbLeft + 1 && boxes.railWidth <= 68, JSON.stringify(boxes)).toBe(true);
  const release = page.getByRole("link", { name: /Release 2/ });
  const releaseBox = await release.boundingBox();
  expect(releaseBox && releaseBox.height < 48, "Release 2 footer wraps one word per line").toBe(true);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${base}/scenarios`);
  await expect(page.getByTestId("stored-finance")).toContainText(/0\.2/);
  await expect(page.getByTestId("stored-finance")).toContainText("8.571428571");
  await expect(page.getByText(/Cash increased while the operating result is a loss/)).toBeVisible();
  await page.goto(`${base}/runs`);
  const handoff = page.locator('a[href*="/handoff"]').first();
  if (await handoff.count()) {
    await handoff.click();
    await expect(page.getByRole("heading", { name: "Grok handoff" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Dispatch" })).toHaveCount(0);
    const shotDir = process.env.UPDATE_SCREENSHOTS === "1" ? "../../docs/screenshots" : "./test-results/screenshots";
    await page.screenshot({ path: `${shotDir}/ui-handoff-1440.png`, fullPage: true });
  }

  await page.goto("/projects");
  await page.getByRole("button", { name: "Search" }).focus();
  await page.keyboard.press("Control+k");
  await expect(page.getByRole("dialog", { name: "Command palette" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Search" })).toBeFocused();
  await page.getByRole("button", { name: "Create project" }).press("Enter");
  await page.getByLabel("Project name").fill(`Keyboard ${Date.now()}`);
  await page.getByRole("button", { name: "Create and continue to brief" }).click();
  await expect(page).toHaveURL(/\/brief$/);
});
