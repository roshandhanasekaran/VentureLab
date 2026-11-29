import { expect, test } from "@playwright/test";

test("published products and saved evaluations share the project portal", async ({
  page,
}) => {
  await page.goto("/benchmarks");
  const create = page.getByRole("button", { name: "Run benchmarks" });
  await expect(create).toBeEnabled();
  const first = await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url().endsWith("/api/benchmarks/v1/runs") &&
        response.request().method() === "POST",
    ),
    create.click(),
  ]).then(async ([response]) => {
    expect(response.status()).toBe(201);
    return (await response.json()).id as string;
  });
  await expect(
    page.getByRole("heading", { name: "Benchmark overview" }),
  ).toBeVisible();
  await expect(page.getByLabel("Saved run")).toHaveValue(first);
  await create.click();
  await expect(page.getByLabel("Saved run")).not.toHaveValue(first);
  await page.getByLabel("Saved run").selectOption(first);
  await expect(page.getByLabel("Saved run")).toHaveValue(first);
  await page
    .getByRole("navigation", { name: "Benchmark sections" })
    .getByRole("link", { name: "Products" })
    .click();
  await page
    .getByRole("textbox", { name: "Search products or periods" })
    .fill("Apple iPhone");
  await page.getByRole("link", { name: "Apple iPhone", exact: true }).click();
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Apple iPhone" }),
  ).toBeVisible();
  await page.getByText("Year-over-year net sales change").first().click();
  await expect(page.getByText("Full calculated value")).toBeVisible();
  await page
    .getByRole("navigation", { name: "Benchmark sections" })
    .getByRole("link", { name: "Financials" })
    .click();
  await page
    .getByRole("combobox", { name: "Product and period" })
    .selectOption("catalyst");
  await expect(
    page.getByRole("heading", { name: "CATALYST payback scenario" }),
  ).toBeVisible();
  await page
    .getByRole("navigation", { name: "Benchmark sections" })
    .getByRole("link", { name: "Checks" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Controlled trials" }),
  ).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export CSV" }).click();
  expect((await download).suggestedFilename()).toMatch(/\.csv$/);
  await page.goto("/projects");
  await expect(
    page.getByRole("button", { name: "Create project" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Product benchmarks" }).click();
  await expect(
    page.getByRole("heading", { name: "Benchmark overview" }),
  ).toBeVisible();
  await expect(
    page.getByRole("status", { name: "DEMO / FIXTURE" }),
  ).toHaveCount(0);
});

test("a saved benchmark opens from a legacy bookmark and a direct mobile URL without a project session", async ({
  page,
}) => {
  const projectRequests: string[] = [];
  await page.route(
    (url) => url.pathname.startsWith("/api/"),
    async (route) => {
      const path = new URL(route.request().url()).pathname;
      if (path !== "/api/benchmarks/v1/health") projectRequests.push(path);
      await route.fulfill({ status: 404, body: "" });
    },
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#/products/apple-iphone");
  await expect(page).toHaveURL(/\/benchmarks\/products\/apple-iphone$/);
  await expect(
    page.getByRole("heading", { name: "Apple iPhone" }),
  ).toBeVisible();
  await page.goto("/benchmarks/evidence");
  await expect(
    page.getByRole("textbox", { name: "Search documents or publishers" }),
  ).toBeVisible();
  await expect(
    page.getByText("Benchmark snapshot", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Run benchmarks" }),
  ).toHaveCount(0);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth + 1,
    ),
  ).toBe(true);
  expect(projectRequests).toEqual([]);
});
