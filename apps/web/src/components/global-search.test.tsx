import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { GlobalSearch } from "./global-search";

afterEach(() => vi.unstubAllGlobals());
function Location() {
  const { pathname, search } = useLocation();
  return <output>{pathname + search}</output>;
}
function open(staticBuild = false) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/home"]}>
        <Routes>
          <Route
            path="/home"
            element={
              <GlobalSearch
                actions={[
                  {
                    id: "products",
                    label: "Products",
                    to: "/benchmarks/products",
                  },
                ]}
                recentProjects={[]}
                snapshotOnly={staticBuild}
                onClose={() => {}}
              />
            }
          />
          <Route path="*" element={<Location />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
it("navigates by keyboard to an exact versioned source from another project", async () => {
  const fetcher = vi.fn(async () =>
    Response.json({
      query: "needle",
      projects: [],
      runs: [
        {
          id: "run2",
          title: "Needle run",
          project_name: "Elsewhere",
          project_id: "other",
        },
      ],
      claims: [],
      sources: [
        {
          id: "source:7",
          title: "Needle document",
          version: 2,
          store: "canonical",
          project_id: "other",
          project_name: "Elsewhere",
        },
      ],
    }),
  );
  vi.stubGlobal("fetch", fetcher);
  open();
  const input = screen.getByRole("combobox");
  fireEvent.change(input, { target: { value: "needle" } });
  expect(
    await screen.findByRole("option", { name: /Needle document/ }),
  ).toHaveTextContent("v2");
  fireEvent.keyDown(input, { key: "ArrowDown" });
  expect(input).toHaveAttribute("aria-activedescendant", "command-option-1");
  fireEvent.keyDown(input, { key: "Enter" });
  expect(screen.getByRole("status")).toHaveTextContent(
    "/p/other/evidence?source=source%3A7&store=canonical&version=2",
  );
  expect(fetcher).toHaveBeenCalledTimes(1);
});
it("keeps benchmark navigation functional without a workbench connection", async () => {
  const fetcher = vi.fn(() => {
    throw Error("Unexpected project call");
  });
  vi.stubGlobal("fetch", fetcher);
  open(true);
  const input = screen.getByRole("combobox");
  fireEvent.change(input, { target: { value: "Prod" } });
  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent(
      "/benchmarks/products",
    ),
  );
  expect(fetcher).not.toHaveBeenCalled();
});
it("keeps local actions usable when record search fails", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json({ message: "Unavailable" }, { status: 503 }),
    ),
  );
  open();
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "prod" } });
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Record search is unavailable",
  );
  expect(screen.getByRole("option", { name: "Products" })).toBeVisible();
});
