import { AlertCircle, Check, CircleDashed, Clock, X } from "lucide-react";

const TONES = {
  success: "text-success-foreground",
  warning: "text-warning-foreground",
  danger: "text-danger-foreground",
  info: "text-info-foreground",
  muted: "text-muted-foreground",
} as const;

const ICONS = {
  success: Check,
  warning: Clock,
  danger: AlertCircle,
  info: AlertCircle,
  muted: CircleDashed,
  rejected: X,
} as const;

export function statusTone(value: string): keyof typeof TONES {
  if (["succeeded", "passed", "accepted", "fresh", "supported", "achieved"].includes(value)) {
    return "success";
  }
  if (["failed", "rejected", "error"].includes(value)) {
    return "danger";
  }
  if (["stale", "waiting_native", "waiting_input", "dispatch_unknown", "partial", "disputed", "paused"].includes(value)) {
    return "warning";
  }
  if (["no_payback"].includes(value)) {
    return "info";
  }
  return "muted";
}

export function StatusText({ value }: { value: string }) {
  const tone = statusTone(value);
  const Icon = value === "rejected" ? ICONS.rejected : ICONS[tone];
  const label = value.split("_").join(" ");
  return (
    <span className={`inline-flex items-center gap-1 text-[13px] ${TONES[tone]}`}>
      <Icon aria-hidden className="size-3.5" />
      {label}
    </span>
  );
}
