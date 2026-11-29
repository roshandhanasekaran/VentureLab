import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AssumptionEditor, type Assumption } from "./assumption-editor";

afterEach(() => vi.unstubAllGlobals());

it("requests a separate GBP revision, re-enters foreign amounts and derives annual subscription recognition", async () => {
  const original: Assumption = {
    id: "old",
    definition: "Annual contract",
    version: 1,
    owner: "local-user",
    created_at: "2024-01-01",
    demo_label: null,
    customer: {
      total_energy_bill_gbp: "92000",
      addressable_share: "0.6",
      reduction_on_addressable: "0.2",
      annual_subscription_gbp: "4800",
      annual_maintenance_gbp: "1200",
      installation_gbp: "6000",
      currency: "USD",
    },
    vendor: {
      new_sites_per_month: 2,
      horizon_months: 13,
      prepaid_subscription_gbp: "12000",
      monthly_earn_gbp: "900",
      installation_fee_gbp: "100",
      installation_direct_cost_gbp: "20",
      recurring_direct_cost_gbp: "1",
      cac_per_new_site_gbp: "1",
      fixed_opex_per_month_gbp: "60",
      opening_cash_gbp: "0",
      currency: "GBP",
      term_months: 10,
      renew_expiring: true,
    },
    calculation_validation: {
      status: "correction_required",
      reason: "Only GBP is supported.",
    },
  };
  const post = vi.fn<(path: string, options: RequestInit) => Promise<Response>>(
    async () => Response.json({ ...original, id: "new" }),
  );
  const onSaved = vi.fn();
  vi.stubGlobal("fetch", post);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AssumptionEditor
        previous={original}
        latestVersion={1}
        fixture={false}
        projectId="project"
        onSaved={onSaved}
      />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByText("Correct these assumptions"));
  expect(screen.getByLabelText("Annual energy bill (£)")).toHaveValue(null);
  expect(
    screen.getByLabelText("Annual prepaid subscription per site (£)"),
  ).toHaveValue(12000);
  for (const label of [
    "Annual energy bill (£)",
    "Annual subscription (£)",
    "Annual maintenance (£)",
    "Installation (£)",
  ])
    fireEvent.change(screen.getByLabelText(label), {
      target: { value: "100" },
    });
  fireEvent.click(screen.getByRole("button", { name: "Save new version" }));
  await waitFor(() => expect(onSaved).toHaveBeenCalledWith("new"));
  const [path, options] = post.mock.calls[0];
  const entered = JSON.parse(String(options.body));
  expect([path, options.method]).toEqual([
    "/api/projects/project/assumptions",
    "POST",
  ]);
  expect(entered).toMatchObject({
    expected_version: 1,
    customer: { total_energy_bill_gbp: "100", currency: "GBP" },
    vendor: {
      prepaid_subscription_gbp: "12000",
      currency: "GBP",
      term_months: 12,
      renew_expiring: true,
    },
  });
  expect(entered.vendor).not.toHaveProperty("monthly_earn_gbp");
  expect(original.customer.currency).toBe("USD");
});
