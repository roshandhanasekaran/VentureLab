import { expect, test } from "@playwright/test";

test("a new project can permit assisted work, recover its event stream and compare frozen briefs", async ({
  page,
  baseURL,
}) => {
  const origin = new URL(baseURL!).origin;
  await page.request.get("/api/session", { headers: { Origin: origin } });
  const projects = await page.request.post("/api/projects", {
    headers: { Origin: origin },
    data: { name: "History " + Date.now(), objective: "First project brief" },
  });
  expect(projects.status()).toBe(201);
  const project = await projects.json();
  const id = project.id;
  await page.goto("/p/" + id + "/inputs");
  await expect(page.getByRole("button", { name: "Start run" })).toBeDisabled();
  const permit = page.getByRole("checkbox", {
    name: "Allow native Grok processing for this project",
  });
  const policyResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/research/policy") &&
      response.request().method() === "PUT",
  );
  await permit.click();
  const policy = await policyResponse;
  expect(policy.ok(), await policy.text()).toBe(true);
  await expect(permit).toBeChecked();
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page).toHaveURL(/\/runs\/[^/]+$/);
  const original = page.url().split("/").pop()!;
  await expect(
    page.getByRole("button", { name: "Pause scheduling" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Pause scheduling" }).click();
  await expect(
    page.getByRole("button", { name: "Resume scheduling" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Resume scheduling" }).click();
  await expect(
    page.getByRole("button", { name: "Pause scheduling" }),
  ).toBeVisible();
  await page.getByText("Inputs at admission").click();
  await expect(
    page.getByText("First project brief", { exact: true }),
  ).toBeVisible();

  // A broken SSE connection must catch up from durable events even while a native bot is outstanding.
  await page.route("**/events?live=true*", (route) => route.abort());
  await page.reload();
  await expect(
    page.getByText("Reconnecting from saved history", { exact: true }),
  ).toBeVisible();
  const requestCancel = await page.request.post(
    "/api/runs/" + original + "/cancel",
    { headers: { Origin: origin } },
  );
  expect(requestCancel.ok()).toBe(true);
  await expect(
    page.getByText(
      "Cancellation requested. Confirmation is pending for work already dispatched.",
    ),
  ).toBeVisible();
  expect(
    await page
      .getByRole("region", { name: "Run activity" })
      .getByText("cancel requested")
      .count(),
  ).toBe(1);

  const latestProject = await (
    await page.request.get("/api/projects/" + id)
  ).json();
  const projectEdit = await page.request.patch("/api/projects/" + id, {
    headers: {
      Origin: origin,
      "If-Match": String(latestProject.project.version),
    },
    data: { objective: "Second project brief" },
  });
  expect(projectEdit.ok(), await projectEdit.text()).toBe(true);
  const second = await page.request.post("/api/projects/" + id + "/runs", {
    headers: { Origin: origin },
    data: {
      mode: "assisted",
      workflow: "example",
      title: "Revised review " + id,
    },
  });
  expect(second.status()).toBe(202);
  const next = await second.json();
  await page.goto("/history");
  const firstRow = page
    .locator("tr")
    .filter({ has: page.locator('a[href$="/runs/' + original + '"]') });
  await firstRow.getByRole("checkbox").check();
  const nextRow = page
    .locator("tr")
    .filter({ has: page.locator('a[href$="/runs/' + next.id + '"]') });
  await nextRow.getByRole("checkbox").check();
  const differences = page.getByRole("table", {
    name: "Pinned input differences",
  });
  await expect(differences.getByText("First project brief")).toBeVisible();
  await expect(differences.getByText("Second project brief")).toBeVisible();
});
