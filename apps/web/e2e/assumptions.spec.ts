import { expect, test } from "@playwright/test";

test("a price change saves a distinct version and retains the previous financial result", async ({
  page,
  baseURL,
}) => {
  test.setTimeout(120_000);
  const origin = new URL(baseURL!).origin;
  await page.request.get("/api/session");
  const seed = await page.request.post("/api/demo/seed", {
    headers: { Origin: origin },
  });
  expect(seed.ok(), await seed.text()).toBe(true);
  const contents = await seed.json();
  const detail = await page.request.get("/api/projects/" + contents.project_id);
  const fixture = (await detail.json()).assumptions[0];
  const project = await page.request.post("/api/projects", {
    headers: { Origin: origin },
    data: { name: "Assumption version test" },
  });
  expect(project.status()).toBe(201);
  const projectId = (await project.json()).id;
  const base = "/api/projects/" + projectId;
  const assumptions = await page.request.post(base + "/assumptions", {
    headers: { Origin: origin },
    data: {
      definition: fixture.definition,
      customer: fixture.customer,
      vendor: fixture.vendor,
    },
  });
  expect(assumptions.status(), await assumptions.text()).toBe(201);
  const initial = await page.request.post(base + "/finance/calculate", {
    headers: { Origin: origin },
    data: {},
  });
  expect(initial.ok(), await initial.text()).toBe(true);
  await page.goto("/p/" + projectId + "/scenarios");
  const picker = page.getByRole("combobox", {
    name: "Assumption version",
    exact: true,
  });
  const original = await picker.inputValue();
  await expect(
    page.getByText(/Fictional calculation based on the selected assumptions/),
  ).toBeVisible();
  await expect(page.getByTestId("stored-finance")).toContainText("20%");
  await page
    .getByText("Create a new assumption version", { exact: true })
    .click();
  await page.getByLabel("Assumption description").fill("Higher annual bill");
  await page.getByLabel("Annual energy bill (£)").fill("150000");
  const posting = page.waitForResponse(
    (response) =>
      response.url().endsWith("/assumptions") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Save new version" }).click();
  const saved = await posting;
  expect(saved.ok(), await saved.text()).toBe(true);
  const next = await saved.json();
  await expect(picker).toHaveValue(next.id);
  await expect(
    page.getByRole("heading", { name: "No calculation yet" }),
  ).toBeVisible();
  const recalculation = page.waitForResponse(
    (response) => response.url().endsWith("/finance/calculate"),
    { timeout: 90000 },
  );
  await page.getByRole("button", { name: "Recalculate" }).click();
  const calculated = await recalculation;
  expect(calculated.ok(), await calculated.text()).toBe(true);
  await expect(page.getByTestId("stored-finance")).toContainText("50%");
  await picker.selectOption(original);
  await expect(page.getByTestId("stored-finance")).toContainText("20%");
  await page.reload();
  await expect(page.getByTestId("stored-finance")).toContainText("20%");
});
