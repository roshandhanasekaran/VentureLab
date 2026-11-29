import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";

const FIXTURE_HELP = "Fictional test data. Not customer interviews, market statistics or a measured saving.";

export function DemoBadge({ show }: { show: boolean }) {
  if (!show) {
    return null;
  }
  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <span
            role="status"
            aria-label="DEMO / FIXTURE"
            aria-describedby="fixture-help"
            tabIndex={0}
            className="inline-flex h-[22px] items-center gap-1.5 rounded-full border border-fixture-edge bg-fixture px-2.5 font-mono text-[11px] font-medium tracking-[0.04em] text-fixture-foreground focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            <i aria-hidden className="hatch-swatch size-2.5 rounded-[2px] border border-fixture-edge" />
            DEMO / FIXTURE
          </span>
        </TooltipTrigger>
        <TooltipContent id="fixture-help">{FIXTURE_HELP}</TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}

export function PaidApiBadge({ enabled }: { enabled: boolean }) {
  const label = enabled ? "Paid API on" : "Paid API off";
  return (
    <Badge variant="outline" role="status" aria-label={label} className="border-input text-foreground">
      {label}
    </Badge>
  );
}

export function ModePill({ mode }: { mode: string }) {
  return (
    <span className="inline-flex h-6 items-center rounded-full border border-input px-2 font-mono text-[11px] tracking-[0.04em] text-muted-foreground uppercase">
      {mode || "assisted"}
    </span>
  );
}
