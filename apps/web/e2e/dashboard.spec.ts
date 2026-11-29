import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const WIDTHS = [1440, 1024, 390] as const;

test("main screens keep the fixture label and pass axe", async ({ page }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/projects");
  const seeded = page.waitForResponse(response => response.url().endsWith("/api/demo/seed") && response.request().method() === "POST", {timeout:60000});
  await page.getByRole("button", { name: "Load fictional case" }).click();
  const seedResponse = await seeded;
  expect(seedResponse.ok(), await seedResponse.text()).toBe(true);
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
    ["/projects", "projects"],
    ["/history", "history"],
    ["/settings", "settings"],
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
  const release = rail.getByRole("link", { name: "Customer discovery", exact: true });
  const releaseBox = await release.boundingBox();
  expect(releaseBox && releaseBox.height < 48, "Compact project navigation should stay on one line").toBe(true);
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

test("a project keeps learning attempts, discovery outcomes and private source notes after reload", async ({page, baseURL, request}) => {
  const origin = new URL(baseURL!).origin;
  await request.get("/api/session");
  const creation = await request.post("/api/projects", {headers:{Origin:origin},data:{name:"Discovery acceptance"}});
  expect(creation.status()).toBe(201);
  const base="/p/"+(await creation.json()).id;
  await page.goto(base+"/learning");
  await page.getByRole("button",{name:"Add curriculum to project"}).click();
  await page.getByLabel("Your explanation").fill("The sales hypothesis requires a budget holder with purchasing authority.");
  await page.getByRole("button",{name:"Save explanation"}).click();
  await expect(page.getByRole("blockquote")).toContainText("purchasing authority");
  await page.reload();
  await expect(page.getByRole("blockquote")).toContainText("purchasing authority");
  await page.goto(base+"/discovery");
  await page.getByLabel("Customer hypothesis").fill("Energy managers will ask for a pilot.");
  await page.getByLabel("Expected observation").fill("A site manager asks for a paid pilot.");
  await page.getByLabel("Stopping criterion").fill("Stop after ten visits.");
  await page.getByLabel("Experiment owner").fill("Project analyst");
  await page.getByRole("button",{name:"Save experiment"}).click();
  await page.getByText("Record observation", {exact:true}).click();
  await page.getByLabel("Observation", {exact:true}).fill("A practice interview uncovered an untested pricing assumption.");
  await page.getByRole("button",{name:"Record outcome"}).click();
  await expect(page.getByText("Project analyst · not primary")).toBeVisible();
  await page.reload();
  await expect(page.getByText("A practice interview uncovered an untested pricing assumption.")).toBeVisible();
  await page.getByText("Save interview notes or a paid-pilot record").click();
  await page.getByLabel("Record title").fill("Pilot discussion");
  await page.getByLabel("Date recorded").fill("2026-11-29");
  await page.getByLabel("Private source notes").fill("The buyer described the last purchase; this is an acceptance fixture.");
  await page.getByRole("button",{name:"Save source"}).click();
  await expect(page.getByText(/Saved source .*version 1/)).toBeVisible();
});
