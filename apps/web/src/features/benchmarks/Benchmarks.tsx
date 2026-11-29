import { useEffect } from "react";
import { Link, NavLink, useParams } from "react-router-dom";
import { useTheme } from "next-themes";
import {
  Activity,
  BookOpen,
  ChartNoAxesCombined,
  CircleAlert,
  Database,
  Layers3,
  LayoutDashboard,
  ListChecks,
  LoaderCircle,
  Play,
} from "lucide-react";
import { useBenchmarks } from "./data";
import {
  Checks,
  Detail,
  Evidence,
  Financials,
  Overview,
  Products,
} from "./pages";
import "./style.css";

const menu = [
  {
    page: "overview",
    label: "Overview",
    icon: LayoutDashboard,
    to: "/benchmarks",
  },
  {
    page: "products",
    label: "Products",
    icon: Layers3,
    to: "/benchmarks/products",
  },
  {
    page: "financials",
    label: "Financials",
    icon: ChartNoAxesCombined,
    to: "/benchmarks/financials",
  },
  {
    page: "evidence",
    label: "Evidence",
    icon: BookOpen,
    to: "/benchmarks/evidence",
  },
  {
    page: "checks",
    label: "Checks",
    icon: ListChecks,
    to: "/benchmarks/checks",
  },
];

export default function Benchmarks() {
  const { "*": path = "" } = useParams();
  const [page = "overview", id, ...rest] = path.split("/").filter(Boolean);
  const { resolvedTheme } = useTheme();
  const dark = resolvedTheme === "dark";
  const { dataset, live, runs, selected, busy, error, update } =
    useBenchmarks();
  const matched =
    page === "products" && Boolean(id) && !rest.length
      ? dataset?.cases.find((item) => item.id === id)
      : undefined;
  const label =
    menu.find((item) => item.page === page)?.label || "Page not found";
  useEffect(() => {
    const previous = document.title;
    document.title = (matched?.product || label) + " · VentureLab benchmarks";
    return () => {
      document.title = previous;
    };
  }, [matched?.product, label]);
  return (
    <section aria-label="Product benchmarks" className="benchmark-workbench">
      <div className="benchmark-toolbar">
        <nav aria-label="Benchmark sections">
          {menu.map(({ page: key, label, icon: Icon, to }) => (
            <NavLink key={key} to={to} end={key === "overview"}>
              <Icon size={16} aria-hidden="true" />
              {label}
            </NavLink>
          ))}
        </nav>
        {!busy && (live || dataset) && (
          <span className="benchmark-mode">
            {live ? "Local service" : "Benchmark snapshot"}
          </span>
        )}
      </div>
      {live && (
        <div className="run-tools">
          <label>
            Run
            <select
              aria-label="Saved run"
              disabled={busy}
              value={selected}
              onChange={(e) => void update("select", e.target.value)}
            >
              <option value="">Latest run</option>
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.created_at || r.id} · {r.id}
                </option>
              ))}
            </select>
          </label>
          <button
            className="button"
            disabled={busy}
            onClick={() => void update("run")}
          >
            <Play size={14} />
            Run benchmarks
          </button>
        </div>
      )}
      {busy && !dataset && (
        <div className="state-screen" role="status">
          <LoaderCircle className="spin" />
          <h2>Loading benchmarks</h2>
        </div>
      )}
      {error && (
        <div className="notice" role="alert">
          <CircleAlert size={19} />
          <div>
            <b>Could not load benchmarks</b>
            <p>{error}</p>
          </div>
          <button className="button" onClick={() => void update("load")}>
            Retry
          </button>
        </div>
      )}
      {busy && dataset && (
        <p className="running" role="status">
          <Activity size={14} />
          Updating benchmark results…
        </p>
      )}
      {live && !busy && !dataset && !error && (
        <div className="state-screen">
          <Database />
          <h2>No saved benchmark runs</h2>
          <p>Run the published benchmarks to create the first result.</p>
          {page !== "overview" && page !== "checks" && (
            <Link to="/benchmarks">Open overview</Link>
          )}
        </div>
      )}
      {dataset &&
        (page === "overview" && !id ? (
          <Overview data={dataset} dark={dark} />
        ) : page === "products" && !id ? (
          <Products data={dataset} />
        ) : page === "products" && matched ? (
          <Detail key={matched.id} c={matched} />
        ) : page === "financials" && !id ? (
          <Financials key={selected} data={dataset} />
        ) : page === "checks" && !id ? (
          <Checks data={dataset} />
        ) : page === "evidence" && !id ? (
          <Evidence data={dataset} />
        ) : (
          <div className="state-screen">
            <h2>Page not found</h2>
            <Link to="/benchmarks">Return to overview</Link>
          </div>
        ))}
    </section>
  );
}
