import type { Run } from "@/api/client";

function dollars(value: string) {
  return "USD " + value.replace(/(\.\d{2,}?)0+$/, "$1");
}

export function RunCost({
  run,
}: {
  run: Pick<Run, "mode" | "workflow" | "api_cost">;
}) {
  if (run.mode === "fixture" || run.workflow === "finance-calculate")
    return <>Local execution · no provider charge.</>;
  if (run.mode !== "api") return <>Native subscription usage is unmetered.</>;
  const cost = run.api_cost;
  if (!cost) return <>Historical API cost unavailable.</>;
  return (
    <div className="space-y-1 tabular">
      <p>Known charges {dollars(cost.known_usd)}</p>
      <p>Reserved {dollars(cost.reserved_usd)}</p>
      {cost.uncertain_requests > 0 && (
        <p>
          {cost.uncertain_requests}{" "}
          {cost.uncertain_requests === 1 ? "request has" : "requests have"} an
          unconfirmed charge.
        </p>
      )}
    </div>
  );
}
