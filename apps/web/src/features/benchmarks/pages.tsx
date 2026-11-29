import { Link } from "react-router-dom";
import { lazy, Suspense, useState, type ReactNode } from "react";
import {
  ArrowDownToLine,
  BookOpen,
  Check,
  ChevronRight,
  CircleAlert,
  CircleHelp,
  ExternalLink,
  FileText,
  Layers3,
  LibraryBig,
  ListChecks,
  Search,
  Sigma,
} from "lucide-react";
import {
  basisName,
  categories,
  colors,
  counts,
  display,
  download,
  httpUrl,
  labels,
  reportLink,
  titleCase,
  type Comparison,
  type Dataset,
  type Report,
  type Source,
  type Status,
} from "./model";

const ComparisonChart = lazy(async () => ({
  default: (await import("./chart")).ComparisonChart,
}));
const Scenario = lazy(() => import("./Scenario"));

export function Badge({ state }: { state: Status }) {
  return (
    <span className={"badge " + state}>
      <i style={{ background: colors[state] }} />
      {labels[state]}
    </span>
  );
}
function Panel({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <section className={"panel " + className}>{children}</section>;
}
function SectionHead({
  title,
  detail,
  children,
}: {
  title: string;
  detail?: string;
  children?: ReactNode;
}) {
  return (
    <div className="section-head">
      <div>
        <h2>{title}</h2>
        {detail && <p>{detail}</p>}
      </div>
      {children}
    </div>
  );
}
export function Heading({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children?: ReactNode;
}) {
  return (
    <header className="page-head">
      <div>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      {children}
    </header>
  );
}
function Export({ cases, statuses }: { cases: Report[]; statuses?: Status[] }) {
  return (
    <button
      className="button"
      onClick={() => download(cases, statuses)}
      disabled={
        !cases.some((c) =>
          c.comparisons.some((r) => !statuses || statuses.includes(r.status)),
        )
      }
    >
      <ArrowDownToLine size={16} />
      Export CSV
    </button>
  );
}
function ProductName({ c }: { c: Report }) {
  const initials = c.product
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => w[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
  const tone = [...c.product].reduce((a, b) => a + b.charCodeAt(0), 0) % 5;
  return (
    <Link className="product-name" to={reportLink(c.id)}>
      <span aria-hidden="true" className={"monogram m" + tone}>
        {initials}
      </span>
      <span>{c.product}</span>
    </Link>
  );
}
function Coverage({ rows }: { rows: Comparison[] }) {
  const arithmetic = rows.filter(
    (r) => r.basis === "reconstruction" && r.status !== "unknown",
  );
  const results = counts(arithmetic);
  if (!arithmetic.length)
    return <span className="table-note">No arithmetic check</span>;
  return (
    <div className="coverage">
      <span>
        {results.exact + results.consistent_with_rounding} / {arithmetic.length}
      </span>
      <div className="microbar">
        {categories.map(
          (c) =>
            results[c] > 0 && (
              <i key={c} style={{ flex: results[c], background: colors[c] }} />
            ),
        )}
      </div>
    </div>
  );
}
function ProductTable({ cases }: { cases: Report[] }) {
  if (!cases.length) return <p className="empty">No matching products.</p>;
  return (
    <div className="scroll-table">
      <table>
        <thead>
          <tr>
            <th>Product</th>
            <th>Period</th>
            <th>Figures</th>
            <th>Arithmetic matches</th>
            <th>
              <span className="sr-only">Open case</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {cases.map((c) => (
            <tr key={c.id}>
              <td>
                <ProductName c={c} />
              </td>
              <td>{display(c.period)}</td>
              <td className="numeric">{c.comparisons.length}</td>
              <td>
                <Coverage rows={c.comparisons} />
              </td>
              <td>
                <Link
                  to={reportLink(c.id)}
                  className="row-open"
                  aria-label={"Open " + c.product}
                >
                  <ChevronRight size={16} />
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function Overview({ data, dark }: { data: Dataset; dark: boolean }) {
  const cases = data.cases,
    rows = cases.flatMap((c) => c.comparisons),
    result = counts(rows);
  const sources = new Set(
    cases.flatMap((c) => c.sources.map((s) => s.url || s.id)),
  ).size;
  const products = new Set(cases.map((c) => c.product)).size;
  const known = rows.length - result.unknown;
  const arithmetic = rows.filter(
    (r) => r.basis === "reconstruction" && r.status !== "unknown",
  );
  const agreed = arithmetic.filter(
    (r) => r.status === "exact" || r.status === "consistent_with_rounding",
  ).length;
  const percentage = arithmetic.length
    ? Math.round((agreed * 100) / arithmetic.length)
    : null;
  const metrics = [
    {
      icon: Layers3,
      name: "Products",
      n: products,
      detail: cases.length + " benchmark cases",
    },
    {
      icon: Sigma,
      name: "Compared figures",
      n: rows.length,
      detail: known + " with published comparators",
    },
    {
      icon: LibraryBig,
      name: "Source documents",
      n: sources,
      detail: "Distinct source links",
    },
    {
      icon: ListChecks,
      name: "Controlled trials",
      n: data.blind_tests.length,
      detail:
        data.blind_tests.filter((b) => b.status === "passed").length +
        " passed",
    },
  ];
  return (
    <>
      <Heading
        title="Benchmark overview"
        description="Calculated outcomes compared with published figures."
      >
        <Export cases={cases} />
      </Heading>
      <div className="stats">
        {metrics.map(({ icon: Icon, ...m }) => (
          <div className="stat" key={m.name}>
            <div className="stat-top">
              <span>{m.name}</span>
              <Icon size={18} />
            </div>
            <strong>{m.n.toLocaleString()}</strong>
            <small>{m.detail}</small>
          </div>
        ))}
      </div>
      <div className="overview-grid">
        <Panel className="chart-card">
          <SectionHead
            title="Comparison outcomes"
            detail="Products with the most recorded comparisons."
          />
          <Suspense
            fallback={
              <p className="empty" role="status">
                Loading chart…
              </p>
            }
          >
            <ComparisonChart reports={cases} dark={dark} />
          </Suspense>
        </Panel>
        <section className="agreement-card">
          <div className="agreement-title">
            <span className="tile">
              <Check size={19} />
            </span>
            <h2>Arithmetic checks matched</h2>
          </div>
          <div className="rate">
            {percentage === null ? "—" : percentage}
            <small>{percentage === null ? "" : "%"}</small>
          </div>
          <p>
            {agreed} of {arithmetic.length} reconstructions match exactly or
            within published rounding.
          </p>
          <div className="ratebar" aria-hidden="true">
            <i style={{ width: (percentage || 0) + "%" }} />
          </div>
          <div className="rate-foot">
            <Link to="/benchmarks/checks">
              Inspect checks <ChevronRight size={15} />
            </Link>
            <span>
              {
                rows.filter(
                  (r) => r.basis !== "reconstruction" && r.status !== "unknown",
                ).length
              }{" "}
              forecast / goal comparisons · {result.unknown} unknown
            </span>
          </div>
        </section>
      </div>
      <Panel className="table-panel">
        <SectionHead
          title="Product benchmarks"
          detail="Open a case to inspect its inputs, results and evidence."
        >
          <Link className="text-btn" to="/benchmarks/products">
            View all products <ChevronRight size={15} />
          </Link>
        </SectionHead>
        <ProductTable cases={cases.slice(0, 6)} />
      </Panel>
    </>
  );
}
function SearchField({
  value,
  set,
  placeholder,
}: {
  value: string;
  set: (s: string) => void;
  placeholder: string;
}) {
  return (
    <label className="search">
      <Search size={16} />
      <input
        aria-label={placeholder}
        value={value}
        onChange={(e) => set(e.target.value)}
        placeholder={placeholder}
      />
    </label>
  );
}
export function Products({ data }: { data: Dataset }) {
  const [query, setQuery] = useState(""),
    [order, setOrder] = useState("product");
  const filtered = data.cases
    .filter((c) =>
      (c.product + " " + c.period + " " + c.id)
        .toLowerCase()
        .includes(query.toLowerCase()),
    )
    .sort((a, b) =>
      order === "figures"
        ? b.comparisons.length - a.comparisons.length
        : a.product.localeCompare(b.product),
    );
  return (
    <>
      <Heading
        title="Products"
        description="Browse benchmark cases by product and reporting period."
      >
        <Export cases={filtered} />
      </Heading>
      <Panel className="table-panel">
        <div className="table-tools">
          <SearchField
            value={query}
            set={setQuery}
            placeholder="Search products or periods"
          />
          <select
            aria-label="Sort products"
            value={order}
            onChange={(e) => setOrder(e.target.value)}
          >
            <option value="product">Product A–Z</option>
            <option value="figures">Most figures</option>
          </select>
        </div>
        <ProductTable cases={filtered} />
        <div className="table-count">
          {filtered.length} {filtered.length === 1 ? "case" : "cases"}
        </div>
      </Panel>
    </>
  );
}
function SourceList({ sources }: { sources: Source[] }) {
  if (!sources.length)
    return <p className="empty">No sources recorded for this case.</p>;
  return (
    <div className="source-list">
      {sources.map((s) => (
        <article className="source" key={s.id}>
          <span className="doc-icon">
            <FileText size={19} />
          </span>
          <div>
            <b>
              {httpUrl(s.url) ? (
                <a href={httpUrl(s.url)} target="_blank" rel="noreferrer">
                  {s.title}
                  <ExternalLink size={13} />
                </a>
              ) : (
                s.title
              )}
            </b>
            <small>
              {[s.publisher, s.published].filter(Boolean).join(" · ")}
            </small>
            {s.locator && <p>{s.locator}</p>}
          </div>
        </article>
      ))}
    </div>
  );
}
function InputValue({ value }: { value: unknown }) {
  if (Array.isArray(value))
    return (
      <ol className="input-array">
        {value.map((v, i) => (
          <li key={i}>
            <InputValue value={v} />
          </li>
        ))}
      </ol>
    );
  if (value && typeof value === "object")
    return (
      <dl className="inputs">
        {Object.entries(value).map(([k, v]) => (
          <div key={k}>
            <dt>{titleCase(k)}</dt>
            <dd>
              <InputValue value={v} />
            </dd>
          </div>
        ))}
      </dl>
    );
  const url = typeof value === "string" && httpUrl(value);
  return url ? (
    <a href={url} target="_blank" rel="noreferrer">
      {value as string}
    </a>
  ) : (
    <span title={value == null ? undefined : String(value)}>
      {display(value)}
    </span>
  );
}
function MetricValue({ row }: { row: Comparison }) {
  return <>{display(row.calculated)}</>;
}
function ComparisonRows({ c, rows }: { c: Report; rows: Comparison[] }) {
  if (!rows.length)
    return <p className="empty">No comparisons match this selection.</p>;
  return (
    <div>
      {rows.map((r, i) => (
        <details className="comparison" key={r.label + i}>
          <summary>
            <span className="measure">
              {r.label}
              <small>{r.unit}</small>
            </span>
            <span className="comp-cell">
              <small>Calculated</small>
              <MetricValue row={r} />
            </span>
            <span className="comp-cell">
              <small>Published</small>
              {display(r.published)}
            </span>
            <Badge state={r.status} />
            <ChevronRight size={15} />
          </summary>
          <div className="comparison-body">
            {r.calculated_bounds?.length === 2 && (
              <p>
                <b>Calculated range</b>{" "}
                {r.calculated_bounds.map(display).join(" to ")} {r.unit}
              </p>
            )}
            <p>
              <b>{basisName(r.basis)}</b>
            </p>
            {c.methods?.[r.label] && <p>{c.methods[r.label]}</p>}
            <p>
              <b>Difference</b> {display(r.delta)} {r.unit}
            </p>
            {r.published_quantum && (
              <p>
                <b>Effective rounding step</b> {display(r.published_quantum)}{" "}
                {r.unit}
              </p>
            )}
            {r.calculated && display(r.calculated).startsWith("≈") && (
              <p className="exact">
                <b>Full calculated value</b> {r.calculated}
              </p>
            )}
            {r.delta && display(r.delta).startsWith("≈") && (
              <p className="exact">
                <b>Full difference</b> {r.delta}
              </p>
            )}
            <SourceList
              sources={c.sources.filter((s) => r.source_ids.includes(s.id))}
            />
          </div>
        </details>
      ))}
    </div>
  );
}
function Notes({ c }: { c: Report }) {
  return (
    <>
      {c.limitations.length > 0 && (
        <section className="notes">
          <h3>
            <CircleAlert size={17} />
            Interpretation limits
          </h3>
          <ul>
            {c.limitations.map((note, i) => (
              <li key={i}>{note}</li>
            ))}
          </ul>
        </section>
      )}
      {!!c.unknowns?.length && (
        <section className="notes">
          <h3>
            <CircleHelp size={17} />
            Unresolved inputs
          </h3>
          <ul>
            {c.unknowns.map((note, i) => (
              <li key={i}>
                <b>{note.label}</b> {note.reason}
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
export function Detail({ c }: { c: Report }) {
  const [filter, setFilter] = useState<Status | "all">("all");
  return (
    <>
      <Link to="/benchmarks/products" className="back">
        Products
      </Link>
      <Heading title={c.product} description={display(c.period)}>
        <Export
          cases={[c]}
          statuses={filter === "all" ? undefined : [filter]}
        />
      </Heading>
      <Panel>
        <SectionHead title="Calculated and published figures">
          <select
            aria-label="Comparison status"
            value={filter}
            onChange={(e) => setFilter(e.target.value as Status | "all")}
          >
            <option value="all">All outcomes</option>
            {categories.map((s) => (
              <option key={s} value={s}>
                {labels[s]}
              </option>
            ))}
          </select>
        </SectionHead>
        <ComparisonRows
          c={c}
          rows={c.comparisons.filter(
            (r) => filter === "all" || r.status === filter,
          )}
        />
      </Panel>
      <div className="detail-grid">
        <Panel>
          <SectionHead title="Model inputs" />
          <InputValue value={c.inputs} />
        </Panel>
        <Panel>
          <SectionHead title="Source documents" />
          <SourceList sources={c.sources} />
        </Panel>
      </div>
      {c.forecast && (
        <Panel>
          <SectionHead
            title="Forecast record"
            detail="Input cutoff, baseline and subsequent publication."
          />
          <InputValue value={c.forecast} />
        </Panel>
      )}
      <Notes c={c} />
    </>
  );
}
export function Financials({ data }: { data: Dataset }) {
  const cases = data.cases
    .map((c) => ({
      ...c,
      comparisons: c.comparisons.filter((r) =>
        /^(USD|EUR|GBP|CAD|AUD|JPY)\b/.test(r.unit),
      ),
    }))
    .filter((c) => c.comparisons.length);
  const [id, setId] = useState(cases[0]?.id ?? ""),
    [idx, setIdx] = useState(0);
  const c = cases.find((x) => x.id === id) || cases[0],
    r = c?.comparisons[idx];
  const real = (v: unknown): v is string | number =>
    v !== null && v !== undefined && v !== "" && Number.isFinite(Number(v));
  const chartable =
    r &&
    !r.calculated_bounds?.length &&
    real(r.calculated) &&
    real(r.published);
  const max = chartable
    ? Math.max(Math.abs(Number(r.calculated)), Math.abs(Number(r.published)))
    : 0;
  const hasNegative =
    chartable && (Number(r.calculated) < 0 || Number(r.published) < 0);
  return (
    <>
      <Heading
        title="Financials"
        description="Compare monetary measures in each publication’s original currency."
      />
      {!c ? (
        <p className="empty">No monetary measures in this run.</p>
      ) : (
        <>
          <Panel>
            <div className="selectors">
              <label>
                Product and period
                <select
                  value={c.id}
                  onChange={(e) => {
                    setId(e.target.value);
                    setIdx(0);
                  }}
                >
                  {cases.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.product} · {x.period}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Measure
                <select
                  value={idx}
                  onChange={(e) => setIdx(Number(e.target.value))}
                >
                  {c.comparisons.map((v, i) => (
                    <option key={i} value={i}>
                      {v.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {r ? (
              <>
                <SectionHead title={r.label} detail={r.unit}>
                  <Badge state={r.status} />
                </SectionHead>
                <div className="pair-chart">
                  {[
                    ["Calculated", r.calculated],
                    ["Published", r.published],
                  ].map(([name, value], i) => (
                    <div key={name} className="pair-row">
                      <span>{name}</span>
                      <strong>
                        {i === 0 ? <MetricValue row={r} /> : display(value)}
                      </strong>
                      {chartable && (
                        <div
                          aria-hidden="true"
                          className={
                            "pair-track " + (hasNegative ? "signed" : "")
                          }
                        >
                          <i
                            style={{
                              background: i === 0 ? "#118677" : "#718a99",
                              width:
                                (max
                                  ? (Math.abs(Number(value)) / max) *
                                    (hasNegative ? 50 : 100)
                                  : 0) + "%",
                              left: hasNegative
                                ? (Number(value) < 0
                                    ? 50 - (Math.abs(Number(value)) / max) * 50
                                    : 50) + "%"
                                : "0",
                            }}
                          />
                        </div>
                      )}
                    </div>
                  ))}
                </div>
                <p className="basis">
                  {basisName(r.basis)} ·{" "}
                  <Link to={reportLink(c.id)}>View full calculation</Link>
                </p>
              </>
            ) : (
              <p className="empty">No reported figures for this product.</p>
            )}
          </Panel>
          {c.id === "catalyst" && (
            <Suspense fallback={<p className="empty">Loading scenario…</p>}>
              <Scenario catalyst={c} />
            </Suspense>
          )}
          <div className="detail-grid">
            <Panel>
              <SectionHead title="Inputs for this case" />
              <InputValue value={c.inputs} />
            </Panel>
            <Panel>
              <SectionHead title="Evidence for the measure" />
              <SourceList
                sources={c.sources.filter((s) => r?.source_ids.includes(s.id))}
              />
            </Panel>
          </div>
          <Notes c={c} />
        </>
      )}
    </>
  );
}
export function Evidence({ data }: { data: Dataset }) {
  const [q, set] = useState("");
  const groups = data.cases
    .map((c) => ({
      ...c,
      sources: c.sources.filter((s) =>
        [c.product, s.title, s.publisher, s.locator].some((x) =>
          String(x ?? "")
            .toLowerCase()
            .includes(q.toLowerCase()),
        ),
      ),
    }))
    .filter((c) => c.sources.length);
  return (
    <>
      <Heading
        title="Evidence library"
        description="Trace each benchmark to the original publication and source location."
      />
      <SearchField
        value={q}
        set={set}
        placeholder="Search documents or publishers"
      />
      <div className="evidence-grid">
        {groups.map((c) => (
          <Panel key={c.id}>
            <SectionHead title={c.product} detail={display(c.period)}>
              <BookOpen size={18} />
            </SectionHead>
            <SourceList sources={c.sources} />
          </Panel>
        ))}
      </div>
      {!groups.length && <p className="empty">No matching source documents.</p>}
    </>
  );
}
export function Checks({ data }: { data: Dataset }) {
  const [filter, set] = useState<Status | "all">("different"),
    results = counts(data.cases.flatMap((c) => c.comparisons));
  const selected = data.cases
    .map((c) => ({
      ...c,
      comparisons: c.comparisons.filter(
        (x) => filter === "all" || x.status === filter,
      ),
    }))
    .filter((c) => c.comparisons.length);
  return (
    <>
      <Heading
        title="Checks"
        description="Review published comparisons and independent blind checks."
      >
        <Export cases={selected} />
      </Heading>
      <Panel>
        <SectionHead
          title="Report reconciliation"
          detail="Differences from published figures can reflect inputs, scope or rounding."
        />
        <div className="filters">
          {(["all", ...categories] as const).map((s) => (
            <button
              className={filter === s ? "active" : ""}
              key={s}
              onClick={() => set(s)}
            >
              {s === "all" ? "All" : labels[s]}{" "}
              <span>
                {s === "all"
                  ? Object.values(results).reduce((a, b) => a + b, 0)
                  : results[s]}
              </span>
            </button>
          ))}
        </div>
        {selected.map((c) => (
          <div className="check-group" key={c.id}>
            <h3>
              <Link to={reportLink(c.id)}>{c.product}</Link>
            </h3>
            <ComparisonRows c={c} rows={c.comparisons} />
          </div>
        ))}
        {!selected.length && (
          <p className="empty">No comparisons with this status.</p>
        )}
      </Panel>
      <Panel>
        <SectionHead
          title="Controlled trials"
          detail="Held-out figures and deliberately altered inputs test the software’s response."
        />
        {data.blind_tests.length ? (
          <div className="blind-list">
            {data.blind_tests.map((b, i) => (
              <article key={i}>
                <div>
                  <strong>{b.label}</strong>
                  <small>
                    {data.cases.find((c) => c.id === b.case_id)?.product ||
                      b.case_id}
                  </small>
                </div>
                <div>
                  <b
                    className={
                      "blind-status " +
                      (b.status === "passed" ? "" : "attention")
                    }
                  >
                    {titleCase(b.status)}
                  </b>
                  {b.reason && <p>{b.reason}</p>}
                  <details className="trial">
                    <summary>Expected and observed</summary>
                    <h4>Expected</h4>
                    <InputValue value={b.expected} />
                    <h4>Observed</h4>
                    <InputValue value={b.observed} />
                  </details>
                </div>
              </article>
            ))}
          </div>
        ) : (
          <p className="empty">No trials were recorded in this run.</p>
        )}
      </Panel>
      <Panel>
        <SectionHead
          title="Numerical reviews"
          detail={`${data.cases.filter((c) => c.numeric_review?.decision === "accept").length} accepted by the independent reviewer skill across the recorded cases.`}
        />
        {data.cases.some((c) => c.numeric_review) ? (
          <div className="blind-list">
            {data.cases
              .filter((c) => c.numeric_review)
              .map((c) => (
                <article key={c.id}>
                  <div>
                    <Link to={reportLink(c.id)}>{c.product}</Link>
                    <small>
                      {c.numeric_review!.checks} calculation{" "}
                      {c.numeric_review!.checks === 1 ? "check" : "checks"}
                    </small>
                  </div>
                  <div>
                    <b
                      className={
                        "blind-status " +
                        (c.numeric_review!.decision === "accept"
                          ? ""
                          : "attention")
                      }
                    >
                      {c.numeric_review!.decision === "accept"
                        ? "Numbers accepted"
                        : c.numeric_review!.decision === "repair"
                          ? "Repair requested"
                          : titleCase(c.numeric_review!.decision)}
                    </b>
                    {c.numeric_review!.findings.map((f, i) => (
                      <p key={i}>
                        {f.assertion} · {f.reason}
                      </p>
                    ))}
                  </div>
                </article>
              ))}
          </div>
        ) : (
          <p className="empty">No numerical reviews were recorded.</p>
        )}
      </Panel>
    </>
  );
}
