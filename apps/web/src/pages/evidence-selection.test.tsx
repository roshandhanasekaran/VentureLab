import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { EvidencePage } from "./app-pages";

afterEach(() => vi.unstubAllGlobals());

function showClaim(search: string) {
  const claims = ["Old claim version", "Selected research assertion"].map(
    (assertion, i) => ({
      id: "shared-claim",
      project_id: "p",
      assertion,
      version: i + 1,
      store: "research",
      citations: [],
      provenance_kind: "observed",
      support_status: "unreviewed",
      fictional: false,
      caveats: "",
      scope: "",
      units: "",
    }),
  );
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) => {
      if (path.endsWith("/claims")) return Response.json({ claims });
      if (path.endsWith("/research/sources"))
        return Response.json({ items: [] });
      return Response.json({});
    }),
  );
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <MemoryRouter initialEntries={["/p/p/evidence?" + search]}>
        <Routes>
          <Route path="/p/:projectId/evidence" element={<EvidencePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
it("opens the selected claim version in the inspector", async () => {
  showClaim("claim=shared-claim&store=research&version=2");
  const inspector = await screen.findByRole("complementary", {
    name: "Claim inspector",
  });
  expect(
    within(inspector).getByText("Selected research assertion"),
  ).toBeVisible();
  expect(
    within(inspector).queryByText("Old claim version"),
  ).not.toBeInTheDocument();
});
it("keeps an inaccessible claim from being replaced by another claim", async () => {
  showClaim("claim=missing&store=research&version=1");
  expect(
    await screen.findByText("The selected claim is unavailable."),
  ).toBeVisible();
  const inspector = screen.getByRole("complementary", {
    name: "Claim inspector",
  });
  expect(inspector).not.toHaveTextContent("Old claim version");
});
