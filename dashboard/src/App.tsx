import { useEffect, useRef, useState } from "react";
import {
  Activity,
  BookOpen,
  ChartNoAxesCombined,
  ChevronRight,
  CircleAlert,
  CircleDot,
  Database,
  FlaskConical,
  LayoutDashboard,
  Layers3,
  ListChecks,
  LoaderCircle,
  Menu,
  Moon,
  Play,
  SquareStack,
  Sun,
  X,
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

const menu = [
  { id: "overview", name: "Overview", icon: LayoutDashboard },
  { id: "products", name: "Products", icon: Layers3 },
  { id: "financials", name: "Financials", icon: ChartNoAxesCombined },
  { id: "evidence", name: "Evidence", icon: BookOpen },
  { id: "checks", name: "Checks", icon: ListChecks },
];
function route() {
  const [page, slug] = location.hash.replace(/^#\/?/, "").split("/");
  let id = slug;
  try {
    id = decodeURIComponent(slug || "");
  } catch {
    id = "";
  }
  return { page: page || "overview", id };
}
function Brand() {
  return (
    <a className="brand" href="#/overview" aria-label="VentureLab overview">
      <svg width="34" height="34" viewBox="0 0 36 36" aria-hidden="true">
        <path fill="#70d5b4" d="M1 8h9l7 13-5 8z" />
        <path fill="#f1faf6" d="m12 8 6 11-4 10h10L35 8h-9l-7 14 4-14z" />
      </svg>
      <span>
        Venture<span>Lab</span>
      </span>
    </a>
  );
}
export default function App() {
  const [{ page, id }, setRoute] = useState(route),
    [open, setOpen] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);
  const drawer = useRef<HTMLElement>(null);
  const [dark, setDark] = useState(() => {
    try {
      return localStorage.getItem("venturelab-theme") === "dark";
    } catch {
      return false;
    }
  });
  const { dataset, live, runs, selected, busy, error, update } =
    useBenchmarks();
  useEffect(() => {
    function change() {
      setRoute(route());
      setOpen(false);
      window.scrollTo(0, 0);
    }
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    try {
      localStorage.setItem("venturelab-theme", dark ? "dark" : "light");
    } catch {}
  }, [dark]);
  useEffect(() => {
    const name = menu.find((x) => x.id === page)?.name || "Page not found";
    document.title =
      (page === "products" && id
        ? dataset?.cases.find((c) => c.id === id)?.product || name
        : name) + " · VentureLab";
  }, [page, id, dataset]);
  useEffect(() => {
    if (!open) return;
    const links =
      drawer.current?.querySelectorAll<HTMLElement>("a[href],button");
    const first = links?.[0],
      last = links?.[links.length - 1];
    first?.focus();
    const stop = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
      if (e.key === "Tab" && e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last?.focus();
      }
      if (e.key === "Tab" && !e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first?.focus();
      }
    };
    window.addEventListener("keydown", stop);
    return () => {
      window.removeEventListener("keydown", stop);
      opener.current?.focus();
    };
  }, [open]);
  const label = menu.find((x) => x.id === page)?.name || "Page not found";
  const matched = dataset?.cases.find((c) => c.id === id);
  return (
    <div className="shell">
      <a
        className="skip"
        href="#content"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById("content")?.focus();
        }}
      >
        Skip to content
      </a>
      {open && (
        <button
          className="scrim"
          aria-label="Close navigation"
          onClick={() => setOpen(false)}
        />
      )}
      <aside
        ref={drawer}
        id="workspace-navigation"
        className={"sidebar " + (open ? "open" : "")}
      >
        <Brand />
        <button
          className="nav-close icon-btn"
          aria-label="Close navigation"
          onClick={() => setOpen(false)}
        >
          <X />
        </button>
        <div className="space">
          <span className="space-icon">
            <FlaskConical size={19} />
          </span>
          <div>
            <b>Benchmark lab</b>
            <small>Research workspace</small>
          </div>
        </div>
        <div className="nav-caption">WORKSPACE</div>
        <nav aria-label="Primary">
          {menu.map(({ id: link, name, icon: Icon }) => (
            <a
              key={link}
              href={"#/" + link}
              onClick={() => setOpen(false)}
              aria-current={page === link ? "page" : undefined}
              className={page === link ? "current" : ""}
            >
              <Icon size={19} />
              {name}
            </a>
          ))}
        </nav>
        <div className="side-bottom">
          <button
            className="theme-btn"
            aria-pressed={dark}
            onClick={() => setDark((v) => !v)}
          >
            {dark ? <Sun size={17} /> : <Moon size={17} />}{" "}
            {dark ? "Light appearance" : "Dark appearance"}
          </button>
          <div className="dataset-mode">
            <Database size={15} />
            <span>
              {busy && !dataset
                ? "Loading data"
                : live
                  ? "Local service"
                  : "Saved run"}
            </span>
          </div>
        </div>
      </aside>
      <div className="workspace">
        <div className="topbar">
          <div className="crumb">
            <button
              className="nav-toggle icon-btn"
              ref={opener}
              aria-expanded={open}
              aria-controls="workspace-navigation"
              aria-label="Open navigation"
              onClick={() => setOpen(true)}
            >
              <Menu size={21} />
            </button>
            <SquareStack size={16} />
            <span>Workspace</span>
            <ChevronRight size={13} />
            <b>{label}</b>
          </div>
          <span className="top-status">
            <CircleDot size={14} />
            {live ? "Local service" : "Benchmark snapshot"}
          </span>
        </div>
        <main id="content" tabIndex={-1}>
          {live && (page === "overview" || page === "checks") && (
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
                <a href="#/overview">Open overview</a>
              )}
            </div>
          )}
          {dataset &&
            (page === "overview" ? (
              <Overview data={dataset} dark={dark} />
            ) : page === "products" && !id ? (
              <Products data={dataset} />
            ) : page === "products" && matched ? (
              <Detail key={matched.id} c={matched} />
            ) : page === "financials" ? (
              <Financials key={selected} data={dataset} />
            ) : page === "checks" ? (
              <Checks data={dataset} />
            ) : page === "evidence" ? (
              <Evidence data={dataset} />
            ) : (
              <div className="state-screen">
                <h2>Page not found</h2>
                <a href="#/overview">Return to overview</a>
              </div>
            ))}
        </main>
      </div>
    </div>
  );
}
