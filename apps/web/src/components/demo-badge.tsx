import { Badge } from "@/components/ui/badge";

export function DemoBadge({ show }: { show: boolean }) {
  if (!show) {
    return null;
  }
  return (
    <Badge role="status" aria-label="DEMO / FIXTURE" className="bg-amber-400 text-slate-950 hover:bg-amber-400">
      DEMO / FIXTURE
    </Badge>
  );
}

export function PaidApiBadge({ enabled }: { enabled: boolean }) {
  const label = enabled ? "Paid API on" : "Paid API off";
  return (
    <Badge variant="outline" role="status" aria-label={label}>
      {label}
    </Badge>
  );
}
