import { test, expect } from "@playwright/test";

test("Ctrl/Cmd+K opens exact project run and historical source revision", async ({
  page,
  baseURL,
}) => {
  const headers = { Origin: new URL(baseURL!).origin };
  await page.request.get("/api/session");
  const created = await page.request.post("/api/projects", {
    headers,
    data: { name: "Global search acceptance" },
  });
  expect(created.status()).toBe(201);
  const p = (await created.json()).id;
  const root = "/api/projects/" + p;
  const opened = await page.request.post(root + "/runs", {
    headers,
    data: {
      mode: "fixture",
      workflow: "branch-test",
      title: "Acceptance run lookup",
    },
  });
  expect(opened.status()).toBe(202);
  const run = (await opened.json()).id;
  const url = "https://example.test/search-acceptance";
  let source = "";
  for (const [i, text] of [
    "First historical passage",
    "Second revised passage",
  ].entries()) {
    const imported = await page.request.post(root + "/research/sources", {
      headers,
      data: { url, text },
    });
    expect(imported.status()).toBe(201);
    const revision = (await imported.json()).source;
    expect(revision.version).toBe(i + 1);
    source = revision.source_id;
  }
  await page.goto("/projects");
  await page.getByRole("button", { name: "Search", exact: true }).focus();
  await page.keyboard.press("Control+k");
  const input = page.getByRole("combobox", { name: "Command palette" });
  await input.fill(run);
  await expect(
    page.getByRole("option", { name: /Acceptance run lookup/ }),
  ).toBeVisible();
  await input.press("Enter");
  await expect(page).toHaveURL(new RegExp("/p/" + p + "/runs/" + run + "$"));
  await page.getByRole("button", { name: "Search", exact: true }).focus();
  await page.keyboard.press("Meta+k");
  await input.fill(source);
  const historical = page.getByRole("option", { name: /v1$/ });
  await expect(historical).toBeVisible();
  await historical.click();
  await expect(page).toHaveURL(/version=1$/);
  await expect(
    page.getByRole("heading", { name: "Source inspector" }),
  ).toBeVisible();
  await expect(
    page.getByText("First historical passage", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Second revised passage", { exact: true }),
  ).toHaveCount(0);
  await page.reload();
  await expect(
    page.getByText("First historical passage", { exact: true }),
  ).toBeVisible();
  const revoked = await page.request.put(root + "/research/grants", {
    headers,
    data: {
      source_id: source,
      version: 1,
      destinations: [],
      purpose: "Revoked source access",
    },
  });
  expect(revoked.ok()).toBe(true);
  await page.reload();
  await expect(
    page.getByText("First historical passage", { exact: true }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Search", exact: true }).focus();
  await page.keyboard.press("Control+k");
  await input.fill(source);
  await expect(page.getByRole("option", { name: /v2$/ })).toBeVisible();
  await expect(historical).toHaveCount(0);
});
