import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import raw from "../../../../../dashboard/public/benchmarks.json";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import Benchmarks from "./Benchmarks";
function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/benchmarks/*" element={<Benchmarks />} />
      </Routes>
    </BrowserRouter>
  );
}
import { csv, display, readDataset } from "./model";

const recorded = readDataset(raw);
function json(value: unknown, status = 200) {
  return new Response(JSON.stringify(value), { status });
}
async function go(route: string) {
  await act(async () => {
    history.pushState(null, "", "/benchmarks" + route);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
}
beforeEach(() => {
  history.replaceState(null, "", "/benchmarks");
  localStorage.clear();
  vi.stubGlobal("scrollTo", vi.fn());
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function saved() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      url === "/api/benchmarks/v1/health" ? json(null, 404) : json(recorded),
    ),
  );
}

describe("saved benchmark dashboard", () => {
  it("opens the historical benchmark library without a project session", async () => {
    saved();
    render(<App />);
    await screen.findByRole("heading", { name: "Benchmark overview" });
    expect(
      screen.getByRole("navigation", { name: "Benchmark sections" }),
    ).toBeVisible();
    expect(fetch).not.toHaveBeenCalledWith("/api/session", expect.anything());
  });
  it("opens a real product, shows raw evidence and preserves long decimals", async () => {
    saved();
    render(<App />);
    await screen.findByRole("heading", { name: "Benchmark overview" });
    screen.getByText(/21 of 21 reconstructions match/);
    screen.getByText("No arithmetic check");
    expect(screen.queryByRole("button", { name: "Run benchmarks" })).toBeNull();
    await go("/products");
    fireEvent.change(
      screen.getByRole("textbox", { name: "Search products or periods" }),
      { target: { value: "Apple iPhone" } },
    );
    expect(screen.getAllByRole("row")).toHaveLength(2);
    expect(
      screen.getByRole("link", { name: "Apple iPhone" }).getAttribute("href"),
    ).toBe("/benchmarks/products/apple-iphone");
    fireEvent.click(screen.getByRole("link", { name: "Apple iPhone" }));
    await screen.findByRole("heading", { name: "Apple iPhone" });
    screen.getByRole("heading", { name: "Forecast record" });
    const record = recorded.cases.find((c) => c.id === "apple-iphone")!;
    const row = screen
      .getByText("Year-over-year net sales change")
      .closest("summary")!;
    fireEvent.click(row);
    expect(row.parentElement?.hasAttribute("open")).toBe(true);
    const detail = within(row.parentElement!);
    expect(
      detail.getByText("Full calculated value").parentElement?.textContent,
    ).toContain(record.comparisons[0].calculated);
    expect(detail.getAllByRole("link").length).toBeGreaterThan(0);
  }, 15_000);
  it("keeps monetary measures, unknown payouts and controlled trials distinct", async () => {
    saved();
    render(<App />);
    await screen.findByRole("heading", { name: "Benchmark overview" });
    await go("/financials");
    const product = screen.getByRole("combobox", {
      name: "Product and period",
    });
    expect(
      within(product).queryByRole("option", { name: /Toyota Prius/ }),
    ).toBeNull();
    fireEvent.change(product, { target: { value: "pebble-time" } });
    const measure = screen.getByRole("combobox", { name: "Measure" });
    expect(within(measure).getAllByRole("option").length).toBe(2);
    fireEvent.change(measure, { target: { value: "1" } });
    screen.getByRole("heading", { name: "Net cash paid to creator" });
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(2);
    await go("/checks");
    screen.getByRole("heading", { name: "Controlled trials" });
    screen.getByText("Repair requested");
    fireEvent.click(screen.getByRole("button", { name: /Unknown/ }));
    expect(screen.getAllByText("Net cash paid to creator").length).toBe(4);
    fireEvent.click(screen.getAllByText("Expected and observed")[0]);
    expect(screen.getAllByText("Expected")[0]).toBeTruthy();
    await go("/evidence");
    fireEvent.change(
      screen.getByRole("textbox", { name: "Search documents or publishers" }),
      { target: { value: "missing-title-111" } },
    );
    screen.getByText("No matching source documents.");
  });
  it("reports service failure without presenting a saved snapshot as current", async () => {
    const fetcher = vi.fn(async () => json({ detail: "unavailable" }, 503));
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await screen.findByRole("alert");
    expect(screen.getByRole("alert")).toHaveTextContent("503");
    expect(
      screen.queryByRole("heading", { name: "Benchmark overview" }),
    ).toBeNull();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
  it("recovers from an invalid snapshot after retry", async () => {
    let count = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url === "/api/benchmarks/v1/health"
          ? json({})
          : json(count++ ? recorded : { schema_version: 427 }),
      ),
    );
    render(<App />);
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await screen.findByRole("heading", { name: "Benchmark overview" });
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
describe("local service", () => {
  it("allows the first run in an empty database, persists the result and selects an older run", async () => {
    const metadata: { id: string; created_at: string }[] = [];
    const calls = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/benchmarks/v1/health")
        return json({ service: "venturelab-benchmarks" });
      if (url === "/api/benchmarks/v1/runs" && init?.method === "POST") {
        const value = {
          id: "run-" + (metadata.length + 1),
          created_at: "2026-06-01",
        };
        metadata.unshift(value);
        return json(value, 201);
      }
      if (url === "/api/benchmarks/v1/runs") return json({ runs: metadata });
      if (metadata.some((r) => url === "/api/benchmarks/v1/runs/" + r.id))
        return json(recorded);
      return json(null, 404);
    });
    vi.stubGlobal("fetch", calls);
    render(<App />);
    await screen.findByRole("heading", { name: "No saved benchmark runs" });
    fireEvent.click(screen.getByRole("button", { name: "Run benchmarks" }));
    await screen.findByRole("heading", { name: "Benchmark overview" });
    expect(
      (screen.getByLabelText("Saved run") as HTMLSelectElement).value,
    ).toBe("run-1");
    fireEvent.click(screen.getByRole("button", { name: "Run benchmarks" }));
    await screen.findByRole("option", { name: /run-2/ });
    fireEvent.change(screen.getByLabelText("Saved run"), {
      target: { value: "run-1" },
    });
    await act(async () => {});
    expect(
      calls.mock.calls.filter(
        ([url]) => url === "/api/benchmarks/v1/runs/run-1",
      ).length,
    ).toBe(2);
    expect(
      calls.mock.calls.filter(([, init]) => init?.method === "POST"),
    ).toHaveLength(2);
  });
});
describe("number presentation and export", () => {
  it("rounds long decimal strings without floating-point conversion and exports original precision", () => {
    expect(display("999999999999999999999999.99999")).toBe(
      "≈ 1,000,000,000,000,000,000,000,000",
    );
    expect(display("-0.000000123456")).toBe("≈ -0.000000123");
    expect(display(null)).toBe("—");
    expect(display("0")).toBe("0");
    const result = csv(recorded.cases, ["unknown"]);
    expect(result.trim().split("\r\n")).toHaveLength(5);
    const long = recorded.cases[0].comparisons[0].calculated!;
    expect(csv(recorded.cases)).toContain(long);
  });
});
