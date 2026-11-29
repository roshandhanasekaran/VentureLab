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

export function PaidApiBadge() {
  return (
    <Badge variant="outline" role="status" aria-label="Paid API off">
      Paid API off
    </Badge>
  );
}
