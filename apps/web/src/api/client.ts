import type { paths } from "./schema";

export type HealthOperation = paths["/api/health"]["get"];

export class ApiError extends Error {
  code: string;
  retryable: boolean;
  traceId: string;

  constructor(message: string, code = "request_failed", retryable = false, traceId = "") {
    super(message);
    this.code = code;
    this.retryable = retryable;
    this.traceId = traceId;
  }
}

export type Project = {
  id: string;
  name: string;
  objective: string;
  geography: string;
  reporting_currency: string;
  data_class: string;
  demo_label: string | null;
  fictional: boolean;
  presented_as_research: boolean;
  archived: boolean;
  version: number;
  created_at: string;
  updated_at: string;
};

export type Claim = {
  id: string;
  store?: "workbench" | "research";
  version?: number;
  citations?: {source_id: string; version: number; locator: string}[];
  assertion: string;
  provenance_kind: string;
  support_status: string;
  scope: string;
  units: string;
  caveats: string;
  data_class: string;
  demo_label: string | null;
  fictional: boolean;
  presented_as_research: boolean;
  created_at: string;
};

export type Source = {
  id: string;
  canonical_store?: string;
  title: string;
  excerpt: string;
  access_status: string;
  content_hash: string;
  data_class: string;
  demo_label: string | null;
  fictional: boolean;
};

export type Artifact = {
  assumption_version_id?: string | null;
  created_at?: string;
  id: string;
  kind: string;
  filename: string;
  content_hash: string;
  review_status: string;
  freshness: string;
  validation_status: string;
  formula_inspection_status: string;
  recalculation_status: string;
  pdf_preview_status: string;
  data_class: string;
  demo_label: string | null;
  download_path: string;
  pdf_path?: string | null;
  provenance_warning?: string | null;
};

export type Task = {
  id: string;
  skill: string;
  role: string;
  status: string;
  objective: string;
  data_class: string;
  demo_label: string | null;
  presented_as_research: boolean;
  dispatch_state: string;
  stage?: string;
  round?: number;
  replaced_by?: string | null;
  can_retry?: boolean;
  can_dispatch?: boolean;
  question?: string | null;
};

export type Run = {
  id: string;
  title: string;
  mode: string;
  workflow: string;
  status: string;
  summary: string;
  data_class: string;
  demo_label: string | null;
  presented_as_research: boolean;
  created_at: string;
  event_seq: number;
  api_cost?: { known_usd: string; reserved_usd: string; uncertain_requests: number };
  available_actions?: ("pause" | "resume" | "cancel")[];
  project_id?: string;
  runtime?: string;
  tasks: Task[];
};

export type Finding = {
  id: string;
  severity: string;
  explanation: string;
  status: string;
  reproduction: string;
  data_class: string;
  demo_label: string | null;
};

export type Adapter = {
  id: string;
  title: string;
  enabled: boolean;
  fixture_available: boolean;
  missing_env: string[];
  failure_reason: string;
  notes: string;
};

export type Capabilities = {
  paid_api_enabled: boolean;
  fixture_mode: boolean;
  execution_mode: string;
  demo_label: string;
  research_live: boolean;
  research_adapters: Adapter[];
  native_usage: { meter_connected: boolean; statement: string };
  modes: Record<string, { enabled: boolean; reason: string }>;
  worker: { queue: string; langgraph_installed: boolean; api_calls: string };
};

async function readError(response: Response): Promise<ApiError> {
  const body = (await response.json().catch(() => ({}))) as {
    message?: string;
    error_code?: string;
    retryable?: boolean;
    trace_id?: string;
    detail?: unknown;
  };
  const fields = Array.isArray(body.detail) ? body.detail.flatMap((issue) => {
    if (!issue || typeof issue.msg !== "string" || !Array.isArray(issue.loc)) return [];
    const field = issue.loc.filter((part: unknown) => typeof part === "string" && part !== "body").join(".");
    return [field ? field + " — " + issue.msg : issue.msg];
  }) : [];
  return new ApiError(
    body.message || fields.join(". ") || response.statusText,
    body.error_code || "request_failed",
    Boolean(body.retryable),
    body.trace_id || "",
  );
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, { ...init, headers, credentials: "include" });
  if (!response.ok) {
    throw await readError(response);
  }
  return (await response.json()) as T;
}

export async function ensureSession(): Promise<void> {
  const response = await fetch("/api/session", { credentials: "include" });
  if (!response.ok) {
    throw await readError(response);
  }
  const session = await response.json();
  if (session?.authenticated !== true) throw new ApiError("The project service is unavailable.");
}

export function gbp(value: string | number): string {
  return new Intl.NumberFormat("en-GB", {
    style: "currency",
    currency: "GBP",
    maximumFractionDigits: 2,
  }).format(Number(value));
}
