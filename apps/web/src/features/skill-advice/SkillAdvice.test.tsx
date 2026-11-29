import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import { SkillAdvice } from "./SkillAdvice";

vi.mock("@/api/client", async (load) => ({
  ...(await load<typeof import("@/api/client")>()),
  api: vi.fn(),
}));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

it("sends only on explicit review and shows the source, finding and unknown charge", async () => {
  const wording = "When did you last buy this?";
  const source = { source_id: "s", version: 2, locator: "page 3" };
  const requester = vi.mocked(api);
  requester.mockImplementation(async (url) => {
    if (url.endsWith("/sources"))
      return { items: [{ ...source, title: "Interview notes" }] };
    if (url.endsWith("/versions/2"))
      return { passages: [{ source, text: wording }] };
    return {
      skill: {
        result: { status: "succeeded" },
        output: { evidence_outcome: "gap" },
      },
      advice: {
        status: "error",
        reason: "provider_timeout",
        mode: "jev",
        model: "jev-model",
        source,
        cost: { basis: "unknown", usd: null },
        decision: { disposition: "not_run", reasons: [] },
      },
    };
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SkillAdvice projectId="p1" />
    </QueryClientProvider>,
  );
  await screen.findByRole("option", { name: "Interview notes · v2" });
  fireEvent.change(screen.getByLabelText("Source"), { target: { value: "s" } });
  await screen.findByRole("option", { name: "page 3" });
  fireEvent.change(screen.getByLabelText("Passage"), {
    target: { value: "page 3" },
  });
  const run = screen.getByRole("button", { name: "Run wording review" });
  expect(requester.mock.calls.some(([u]) => u.endsWith("/skill-advice"))).toBe(
    false,
  );
  fireEvent.change(screen.getByLabelText("Wording from passage"), {
    target: { value: "Not on this page" },
  });
  expect(run).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Wording from passage"), {
    target: { value: wording },
  });
  fireEvent.click(run);
  await screen.findByText(/Charge unknown/);
  expect(screen.getByText("Source v2 · page 3")).toBeInTheDocument();
  await waitFor(() =>
    expect(
      requester.mock.calls.filter(([u]) => u.endsWith("/skill-advice")),
    ).toHaveLength(1),
  );
  const [, init] = requester.mock.calls.find(([u]) =>
    u.endsWith("/skill-advice"),
  )!;
  expect(JSON.parse(String(init?.body))).toMatchObject({
    skill_id: "venturelab-discovery",
    passage: source,
    exercise: { questions: [wording] },
  });
});
