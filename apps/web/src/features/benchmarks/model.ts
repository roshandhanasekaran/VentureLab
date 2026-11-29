export const categories = [
  "exact",
  "consistent_with_rounding",
  "different",
  "unknown",
] as const;
export type Status = (typeof categories)[number];
export const labels: Record<Status, string> = {
  exact: "Exact match",
  consistent_with_rounding: "Within rounding",
  different: "Difference",
  unknown: "Unknown",
};
export const colors: Record<Status, string> = {
  exact: "#098779",
  consistent_with_rounding: "#8ecbb3",
  different: "#d89a48",
  unknown: "#a6b4bb",
};
export type Source = {
  id: string;
  title: string;
  publisher: string;
  published: string;
  url: string;
  locator: string;
};
export type Comparison = {
  label: string;
  calculated: string | null;
  published: string | null;
  unit: string;
  delta: string | null;
  status: Status;
  basis: string;
  source_ids: string[];
  calculated_bounds?: string[] | null;
  published_quantum?: string | null;
};
export type Report = {
  id: string;
  product: string;
  period: string;
  inputs: Record<string, unknown>;
  sources: Source[];
  comparisons: Comparison[];
  limitations: string[];
  unknowns?: { label: string; reason: string }[];
  methods?: Record<string, string>;
  category?: string;
  forecast?: Record<string, unknown>;
  numeric_review?: {
    decision: string;
    checks: number;
    findings: { severity: string; reason: string; assertion: string }[];
  };
};
export type Dataset = {
  schema_version: 1;
  cases: Report[];
  summary: Record<string, unknown>;
  blind_tests: {
    case_id: string;
    label: string;
    status: string;
    expected: unknown;
    observed?: unknown;
    reason?: string;
  }[];
};
export function readDataset(value: unknown): Dataset {
  const data = value as Dataset;
  if (
    !data ||
    data.schema_version !== 1 ||
    !Array.isArray(data.cases) ||
    !Array.isArray(data.blind_tests) ||
    data.cases.some(
      (c) =>
        !c ||
        typeof c.id !== "string" ||
        typeof c.product !== "string" ||
        !Array.isArray(c.sources) ||
        !Array.isArray(c.comparisons) ||
        !Array.isArray(c.limitations) ||
        c.comparisons.some(
          (row) =>
            !categories.includes(row.status) || !Array.isArray(row.source_ids),
        ),
    )
  ) {
    throw new Error("This benchmark file has an unsupported format.");
  }
  return data;
}
export function counts(rows: Comparison[]): Record<Status, number> {
  const result = {
    exact: 0,
    consistent_with_rounding: 0,
    different: 0,
    unknown: 0,
  };
  for (const row of rows) result[row.status] += 1;
  return result;
}
export function display(value: unknown): string {
  if (value == null || value === "") return "—";
  if (typeof value === "object") return JSON.stringify(value);
  const raw = String(value);
  if (!/^-?\d+(\.\d+)?$/.test(raw)) return raw;
  const [integer, fraction] = raw.split(".");
  const grouped = (s: string) => s.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  if (!fraction || fraction.length <= 4)
    return grouped(integer) + (fraction ? "." + fraction : "");
  const leadingZeroes = fraction.match(/^0*/)?.[0].length || 0;
  const keep = /^-?0$/.test(integer) ? Math.max(4, leadingZeroes + 3) : 4;
  if (keep >= fraction.length) return grouped(integer) + "." + fraction;
  const significant =
    BigInt(integer.replace("-", "") + fraction.slice(0, keep)) +
    (fraction[keep] >= "5" ? 1n : 0n);
  const digits = String(significant).padStart(keep + 1, "0");
  const remainder = digits.slice(-keep).replace(/0+$/, "");
  const prefix = /[1-9]/.test(fraction.slice(keep)) ? "≈ " : "";
  return (
    prefix +
    (raw.startsWith("-") ? "-" : "") +
    grouped(digits.slice(0, -keep)) +
    (remainder ? "." + remainder : "")
  );
}
export const basisName = (s: string) =>
  ({
    reconstruction: "Published figure reconstruction",
    prior_year_baseline: "Prior-year baseline forecast",
    issuer_forecast: "Issuer forecast",
    target_outcome: "Funding target versus outcome",
  })[s] ?? titleCase(s);
export const titleCase = (s: string) =>
  s.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
export function httpUrl(s: string): string | undefined {
  try {
    const u = new URL(s);
    return ["https:", "http:"].includes(u.protocol) ? u.href : undefined;
  } catch {
    return undefined;
  }
}
export const reportLink = (id: string) =>
  "/benchmarks/products/" + encodeURIComponent(id);
export function csv(
  reports: Report[],
  statuses: Status[] = [...categories],
): string {
  const cells = (values: unknown[]) =>
    values
      .map((v) => {
        let text = v == null ? "" : String(v);
        if (/^[\s]*[=+@-]/.test(text) && !/^-?\d+(\.\d+)?$/.test(text))
          text = "'" + text;
        return '"' + text.replaceAll('"', '""') + '"';
      })
      .join(",");
  return [
    cells([
      "Product",
      "Case ID",
      "Period",
      "Measure",
      "Unit",
      "Calculated",
      "Published",
      "Delta",
      "Status",
      "Basis",
      "Range lower",
      "Range upper",
      "Published quantum",
      "Source IDs",
    ]),
    ...reports.flatMap((r) =>
      r.comparisons
        .filter((x) => statuses.includes(x.status))
        .map((x) =>
          cells([
            r.product,
            r.id,
            r.period,
            x.label,
            x.unit,
            x.calculated,
            x.published,
            x.delta,
            x.status,
            x.basis,
            x.calculated_bounds?.[0],
            x.calculated_bounds?.[1],
            x.published_quantum,
            x.source_ids.join(" "),
          ]),
        ),
    ),
  ].join("\r\n");
}
export function download(reports: Report[], statuses?: Status[]) {
  const url = URL.createObjectURL(
    new Blob([csv(reports, statuses)], { type: "text/csv;charset=utf-8" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = "venturelab-benchmarks.csv";
  document.body.append(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 500);
}
