import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type Amounts = Record<string, string | number | boolean>;
export type Assumption = {
  id: string;
  version: number;
  definition: string;
  owner: string;
  customer: Amounts;
  vendor: Amounts;
  created_at: string;
  demo_label: string | null;
  revision_ref?: { record_id: string; version: number };
  calculation_validation?: {
    status: "ready" | "correction_required";
    reason: string | null;
  };
  evidence?: { source_id: string; version: number; locator: string }[];
};

const customerFields = [
  ["total_energy_bill_gbp", "Annual energy bill (£)"],
  ["addressable_share", "Addressable share (0–1)"],
  ["reduction_on_addressable", "Reduction on the addressable share (0–1)"],
  ["annual_subscription_gbp", "Annual subscription (£)"],
  ["annual_maintenance_gbp", "Annual maintenance (£)"],
  ["installation_gbp", "Installation (£)"],
] as const;
const vendorFields = [
  ["new_sites_per_month", "New sites per month"],
  ["horizon_months", "Forecast months"],
  ["prepaid_subscription_gbp", "Annual prepaid subscription per site (£)"],
  ["installation_fee_gbp", "Installation fee per site (£)"],
  ["installation_direct_cost_gbp", "Installation cost per site (£)"],
  ["recurring_direct_cost_gbp", "Recurring monthly cost per site (£)"],
  ["cac_per_new_site_gbp", "Acquisition cost per site (£)"],
  ["fixed_opex_per_month_gbp", "Fixed monthly operating costs (£)"],
  ["opening_cash_gbp", "Opening cash (£)"],
] as const;

export function AssumptionEditor({
  projectId,
  previous,
  latestVersion,
  fixture,
  onSaved,
}: {
  projectId: string;
  previous?: Assumption;
  latestVersion: number;
  fixture: boolean;
  onSaved: (id: string) => void;
}) {
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: (data: FormData) => {
      const fictional = fixture || data.has("fictional");
      const customer = Object.fromEntries(
        customerFields.map(([key]) => [key, String(data.get(key))]),
      );
      const vendor = Object.fromEntries(
        vendorFields.map(([key]) => [
          key,
          key === "horizon_months" || key === "new_sites_per_month"
            ? Number(data.get(key))
            : String(data.get(key)),
        ]),
      );
      return api<Assumption>("/api/projects/" + projectId + "/assumptions", {
        method: "POST",
        body: JSON.stringify({
          definition: String(data.get("definition")),
          owner: previous?.owner || "local-user",
          expected_version: latestVersion,
          customer: {
            ...customer,
            currency: "GBP",
            fictional: fictional || previous?.customer.fictional === true,
          },
          vendor: {
            ...vendor,
            currency: "GBP",
            term_months: 12,
            renew_expiring: data.has("renew"),
            fictional: fictional || previous?.vendor.fictional === true,
          },
          ...(data.has("clear-evidence")
            ? { evidence: [] }
            : previous &&
                (previous.revision_ref?.version ?? previous.version) !==
                  latestVersion
              ? { evidence: previous.evidence || [] }
              : {}),
        }),
      });
    },
    onSuccess: async (saved) => {
      await client.invalidateQueries({ queryKey: ["project", projectId] });
      onSaved(saved.id);
    },
  });
  const correction =
    previous?.calculation_validation?.status === "correction_required";
  function fields(
    items: readonly (readonly [string, string])[],
    recorded?: Amounts,
  ) {
    return items.map(([key, label]) => {
      const integer = key === "horizon_months" || key === "new_sites_per_month";
      const share =
        key === "addressable_share" || key === "reduction_on_addressable";
      const foreignAmount =
        key.endsWith("_gbp") &&
        recorded?.currency &&
        recorded.currency !== "GBP";
      return (
        <label key={key} className="grid gap-1 text-sm">
          {label}
          <Input
            name={key}
            type="number"
            required
            min={key === "horizon_months" ? 1 : 0}
            max={share ? 1 : key === "horizon_months" ? 120 : undefined}
            step={integer ? 1 : share ? "any" : "0.01"}
            defaultValue={
              foreignAmount
                ? ""
                : String(
                    recorded?.[key] ?? (key === "horizon_months" ? 12 : ""),
                  )
            }
          />
        </label>
      );
    });
  }
  return (
    <details className="my-4 rounded-lg border border-border p-3">
      <summary className="cursor-pointer font-medium">
        {correction
          ? "Correct these assumptions"
          : previous
            ? "Create a new assumption version"
            : "Add finance assumptions"}
      </summary>
      <form
        className="mt-4 grid gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate(new FormData(event.currentTarget));
        }}
      >
        <p className="text-sm">
          Enter amounts in GBP. The model recognises each annual prepaid
          subscription over 12 months. Saving creates a new version and keeps
          earlier results available.
        </p>
        {previous &&
          [previous.customer, previous.vendor].some(
            (record) => record.currency && record.currency !== "GBP",
          ) && (
            <p className="text-sm">
              The previous version used another currency. Supply the GBP amounts
              for those fields.
            </p>
          )}
        <label className="grid gap-1 text-sm">
          Assumption description
          <Input
            name="definition"
            required
            defaultValue={previous?.definition || ""}
          />
        </label>
        {!fixture && !previous && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" name="fictional" />
            These inputs are fictional
          </label>
        )}
        <fieldset>
          <legend className="font-medium">Customer assumptions</legend>
          <div className="mt-2 grid gap-3 sm:grid-cols-2">
            {fields(customerFields, previous?.customer)}
          </div>
        </fieldset>
        <fieldset>
          <legend className="font-medium">Venture assumptions</legend>
          <div className="mt-2 grid gap-3 sm:grid-cols-2">
            {fields(vendorFields, previous?.vendor)}
          </div>
        </fieldset>
        <label className="flex items-center gap-2 text-sm">
          <input
            name="renew"
            type="checkbox"
            defaultChecked={previous?.vendor.renew_expiring === true}
          />
          Renew expiring subscriptions
        </label>
        {Boolean(previous?.evidence?.length) && (
          <label className="flex items-center gap-2 text-sm">
            <input name="clear-evidence" type="checkbox" />
            Remove the previous evidence links from this new version
          </label>
        )}
        {save.isError && <p role="alert">{save.error.message}</p>}
        <div>
          <Button disabled={save.isPending} type="submit">
            {save.isPending ? "Saving version…" : "Save new version"}
          </Button>
        </div>
      </form>
    </details>
  );
}
