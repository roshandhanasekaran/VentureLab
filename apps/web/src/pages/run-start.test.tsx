import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { RunStart } from "./run-start";

afterEach(() => vi.unstubAllGlobals());
function setup(fixture: boolean, paid: boolean, routine = false) {
  const requests: unknown[] = [];
  let destinations = ["local", "typesafe"];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/capabilities"))
        return Response.json({
          modes: { api: { enabled: paid }, webhook: { enabled: routine } },
        });
      if (path.endsWith("/policy")) {
        if (init?.method === "PUT")
          destinations = JSON.parse(String(init.body)).destinations;
        return Response.json({ permitted_processing: destinations });
      }
      if (path.endsWith("/runs") && init?.method === "POST") {
        requests.push(JSON.parse(String(init.body)));
        return Response.json({ id: "run" });
      }
      throw new Error("Unexpected request to " + path);
    }),
  );
  render(
    <MemoryRouter>
      <QueryClientProvider
        client={
          new QueryClient({ defaultOptions: { queries: { retry: false } } })
        }
      >
        <RunStart projectId="example" fixture={fixture} />
      </QueryClientProvider>
    </MemoryRouter>,
  );
  return { requests, grants: () => destinations };
}
it("gates external execution by configured capability and explicit project consent", async () => {
  const run = setup(false, true, true);
  expect(screen.getByRole("combobox", { name: "Execution mode" })).toHaveValue(
    "assisted",
  );
  const native = await screen.findByRole("checkbox", {
    name: /Allow native Grok/,
  });
  await waitFor(() => expect(native).toBeEnabled());
  expect(screen.getByRole("button", { name: "Start run" })).toBeDisabled();
  expect(
    screen.queryByRole("option", { name: "Native Grok routine" }),
  ).toBeNull();
  expect(screen.queryByRole("option", { name: "Paid xAI API" })).toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: /Allow xAI API/ }));
  await screen.findByRole("option", { name: "Paid xAI API" });
  expect(run.grants().sort()).toEqual(["local", "typesafe", "xai_api"]);
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "api" } });
  fireEvent.click(screen.getByRole("button", { name: "Start paid API run" }));
  await waitFor(() =>
    expect(run.requests).toEqual([{ mode: "api", workflow: "example" }]),
  );
});
it("keeps the offline fixture runnable while both external capabilities are off", async () => {
  const run = setup(true, false);
  expect(screen.getByRole("combobox")).toHaveValue("fixture");
  expect(screen.queryByRole("option", { name: "Paid xAI API" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Start run" }));
  await waitFor(() =>
    expect(run.requests).toEqual([{ mode: "fixture", workflow: "example" }]),
  );
});
