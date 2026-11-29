import { api, type Capabilities, type Project } from "@/api/client";
import { DemoBadge, ModePill, PaidApiBadge } from "@/components/demo-badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { useQuery } from "@tanstack/react-query";
import {
  Download,
  FileText,
  FolderKanban,
  BookOpen,
  Building2,
  Users,
  Radio,
  History,
  Inbox,
  LayoutDashboard,
  LineChart,
  ListChecks,
  Menu,
  Moon,
  Play,
  Scale,
  Search,
  Settings,
  Sun,
} from "lucide-react";
import { useTheme } from "next-themes";
import { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate, useParams } from "react-router-dom";

const benchmarkDistribution = import.meta.env.VITE_BENCHMARK_HOME === "true" || import.meta.env.VITE_BENCHMARK_SNAPSHOT_ONLY === "true";
const GLOBAL = [
  { to: "/projects", label: "Projects", icon: FolderKanban },
  { to: "/skills", label: "Skill library", icon: BookOpen },
  { to: "/benchmarks", label: "Product benchmarks", icon: LineChart },
  { to: "/history", label: "History", icon: History },
  { to: "/settings", label: "Settings", icon: Settings },
].filter(item => !benchmarkDistribution || item.to === "/benchmarks");

function projectLinks(id: string) {
  return [
    { to: `/p/${id}`, label: "Overview", icon: LayoutDashboard, end: true },
    { to: `/p/${id}/brief`, label: "Brief", icon: FileText, end: false },
    { to: `/p/${id}/inputs`, label: "Sources and assumptions", icon: ListChecks, end: false },
    { to: `/p/${id}/runs`, label: "Runs", icon: Play, end: false },
    { to: `/p/${id}/evidence`, label: "Evidence", icon: Scale, end: false },
    { to: `/p/${id}/scenarios`, label: "Scenarios", icon: LineChart, end: false },
    { to: `/p/${id}/review`, label: "Review", icon: Inbox, end: false },
    { to: `/p/${id}/discovery`, label: "Customer discovery", icon: Users, end: false },
    { to: `/p/${id}/signals`, label: "Industry signals", icon: Radio, end: false },
    { to: `/p/${id}/organisations`, label: "Organisations", icon: Building2, end: false },
    { to: `/p/${id}/learning`, label: "Learning", icon: BookOpen, end: false },
    { to: `/p/${id}/downloads`, label: "Downloads", icon: Download, end: false },
  ];
}

function Item({
  to,
  label,
  icon: Icon,
  end,
  compact,
  onNavigate,
}: {
  to: string;
  label: string;
  icon: typeof FolderKanban;
  end?: boolean;
  compact?: boolean;
  onNavigate?: () => void;
}) {
  return (
    <NavLink
      to={to}
      end={end}
      title={label}
      onClick={onNavigate}
      className={({ isActive }) =>
        `flex h-8 items-center gap-2 rounded-md px-2 text-sm ${
          isActive
            ? "border border-sidebar-border bg-sidebar-accent font-medium text-sidebar-accent-foreground shadow-[inset_2px_0_0_var(--primary)]"
            : "text-sidebar-foreground hover:bg-muted"
        }`
      }
    >
      <Icon aria-hidden className="size-4 shrink-0" />
      <span className={compact ? "sr-only xl:not-sr-only xl:truncate" : "truncate"}>{label}</span>
    </NavLink>
  );
}

export function Shell() {
  const { projectId } = useParams();
  const storedId = localStorage.getItem("venturelab-project");
  const activeId = projectId || storedId || undefined;
  const location = useLocation();
  const benchmark = location.pathname.startsWith("/benchmarks");
  const navigate = useNavigate();
  const { theme, setTheme } = useTheme();
  const [open, setOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const searchButton = useRef<HTMLButtonElement>(null);
  const [query, setQuery] = useState("");
  const [commandIndex, setCommandIndex] = useState(0);
  const projects = useQuery({
    queryKey: ["projects"],
    enabled: !benchmark,
    queryFn: () => api<{ projects: Project[] }>("/api/projects"),
  });
  const capabilities = useQuery({
    queryKey: ["capabilities"],
    enabled: !benchmark,
    queryFn: () => api<Capabilities>("/api/capabilities"),
  });
  const list = useMemo(() => projects.data?.projects ?? [], [projects.data]);
  const project = list.find((item) => item.id === activeId);
  const fixture = !benchmark && Boolean(project?.data_class === "fixture" || project?.fictional || capabilities.data?.fixture_mode);
  const onProjectRoute = location.pathname.startsWith("/p/");
  const page = location.pathname.split("/").filter(Boolean).slice(onProjectRoute ? 2 : 0)[0] || "Overview";

  useEffect(() => {
    if (projectId) {
      localStorage.setItem("venturelab-project", projectId);
    }
  }, [projectId]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearchOpen(true);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const commands = useMemo(() => {
    const pages = benchmarkDistribution ? [
      { id: "overview", label: "Benchmark overview", to: "/benchmarks" },
      ...["Products", "Financials", "Evidence", "Checks"].map(label => ({ id: label, label, to: "/benchmarks/" + label.toLowerCase() })),
    ] : [
      { id: "benchmarks", label: "Go to product benchmarks", to: "/benchmarks" },
      { id: "projects", label: "Go to Projects", to: "/projects" },
      { id: "history", label: "Go to History", to: "/history" },
      { id: "settings", label: "Go to Settings", to: "/settings" },
      { id: "learning", label: "Go to Learning", to: "/learning" },
      ...(project ? projectLinks(project.id).map((item) => ({ id: item.to, label: item.label, to: item.to })) : []),
    ];
    const needle = query.trim().toLowerCase();
    const pagesMatched = needle ? pages.filter((item) => item.label.toLowerCase().includes(needle)) : pages;
    const projectsMatched = (needle ? list.filter((item) => item.name.toLowerCase().includes(needle)) : list)
      .slice(0, 8)
      .map((item) => ({ id: item.id, label: item.name, to: `/p/${item.id}` }));
    return [...pagesMatched, ...projectsMatched];
  }, [list, project, query]);

  function closePalette() {
    setSearchOpen(false);
    setQuery("");
    setCommandIndex(0);
    searchButton.current?.focus();
  }

  function runCommand(to: string) {
    navigate(to);
    closePalette();
  }

  function chooseTheme(next: string) {
    setTheme(next);
    if (!benchmark) void api("/api/preferences", { method: "PATCH", body: JSON.stringify({ theme: next }) });
  }

  function nav(compact: boolean) {
    return (
      <div className="flex min-h-0 flex-1 flex-col gap-5">
        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto">
          <div>
            <p className="micro px-2 max-xl:sr-only">Workspace</p>
            <div className="mt-1 space-y-1">
              {GLOBAL.map((item) => (
                <Item key={item.to} {...item} compact={compact} onNavigate={() => setOpen(false)} />
              ))}
            </div>
          </div>
          {project && (
            <div className="min-w-0">
              <p className={`micro px-2 ${compact ? "sr-only xl:not-sr-only xl:truncate" : "truncate"}`} title={project.name}>
                {project.name}
              </p>
              <div className="mt-1 space-y-1">
                {projectLinks(project.id).map((item) => (
                  <Item key={item.to} {...item} compact={compact} onNavigate={() => setOpen(false)} />
                ))}
              </div>
            </div>
          )}
        </div>

      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background md:grid md:grid-cols-[4rem_minmax(0,1fr)] xl:grid-cols-[248px_minmax(0,1fr)]">
      <a href="#content" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-card focus:p-2">
        Skip to content
      </a>
      <aside className="hidden h-screen min-w-0 flex-col overflow-hidden border-r border-sidebar-border bg-sidebar px-2 py-4 text-sidebar-foreground md:sticky md:top-0 md:flex">
        <p className="truncate px-2 pb-4 text-sm font-semibold text-sidebar-foreground">
          <span className="xl:hidden">VL</span>
          <span className="hidden xl:inline">VentureLab</span>
        </p>
        {nav(true)}
      </aside>
      <div className="min-w-0">
        <header className="flex min-h-14 flex-wrap items-center gap-2 border-b border-border px-3 py-2 md:px-5">
          <Sheet open={open} onOpenChange={setOpen}>
            <SheetTrigger asChild>
              <Button variant="outline" size="icon" className="md:hidden" aria-label="Open navigation">
                <Menu />
              </Button>
            </SheetTrigger>
            <SheetContent side="left" className="bg-sidebar text-sidebar-foreground">
              <SheetHeader>
                <SheetTitle className="text-sidebar-foreground">VentureLab</SheetTitle>
              </SheetHeader>
              <div className="px-4">{nav(false)}</div>
            </SheetContent>
          </Sheet>
          {benchmark && <span className="text-sm font-semibold md:hidden">VentureLab</span>}
          {list.length > 0 && (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="outline" className="max-w-40 truncate md:hidden">
                  <span className="sr-only">Switch project </span>
                  {project?.name || "Projects"}
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent>
                {list.map((item) => (
                  <DropdownMenuItem key={item.id} onClick={() => navigate(`/p/${item.id}`)}>
                    {item.name}
                    {item.data_class === "fixture" ? " · DEMO / FIXTURE" : ""}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
          )}
          <nav aria-label="Breadcrumb" className="hidden min-w-0 items-center gap-2 text-sm md:flex">
            <span className="text-muted-foreground">{benchmark ? "Workspace" : "Projects"}</span>
            {onProjectRoute && project ? (
              <>
                <span aria-hidden className="text-muted-foreground">/</span>
                <DropdownMenu>
                  <DropdownMenuTrigger className="max-w-48 truncate font-medium">{project.name}</DropdownMenuTrigger>
                  <DropdownMenuContent>
                    {list.map((item) => (
                      <DropdownMenuItem key={item.id} onClick={() => navigate(`/p/${item.id}`)}>
                        {item.name}
                        {item.data_class === "fixture" ? " · DEMO / FIXTURE" : ""}
                      </DropdownMenuItem>
                    ))}
                  </DropdownMenuContent>
                </DropdownMenu>
                <span aria-hidden className="text-muted-foreground">/</span>
                <span className="capitalize">{page}</span>
              </>
            ) : page !== "projects" ? (
              <>
                <span aria-hidden className="text-muted-foreground">/</span>
                <span className="capitalize">{page.replace("-", " ")}</span>
              </>
            ) : null}
          </nav>
          <div className={`ml-auto flex flex-wrap items-center justify-end gap-2 ${benchmark ? "" : "basis-full sm:basis-auto"}`}>
            <Button ref={searchButton} variant="outline" aria-label="Search" onClick={() => setSearchOpen(true)}>
              <Search className="size-4" />
              <span className="hidden lg:inline">Search</span>
            </Button>
            {!benchmark && <span className="hidden sm:inline-flex">
              <ModePill mode={capabilities.data?.execution_mode || "assisted"} />
            </span>}
            <DemoBadge show={fixture} />
            {!benchmark && <PaidApiBadge enabled={Boolean(capabilities.data?.paid_api_enabled)} />}
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="outline" size="icon" aria-label="Colour theme">
                  {theme === "dark" ? <Sun /> : <Moon />}
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent>
                {["system", "light", "dark"].map((item) => (
                  <DropdownMenuItem key={item} onClick={() => chooseTheme(item)}>
                    {item}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>
        {fixture && <div aria-hidden className="hatch h-[3px]" />}
        <Dialog
          open={searchOpen}
          onOpenChange={(next) => {
            if (!next) {
              closePalette();
            }
          }}
        >
          <DialogContent className="top-24 translate-y-0">
            <DialogHeader>
              <DialogTitle>Command palette</DialogTitle>
              <DialogDescription>Jump to a page or a project. Escape closes the palette.</DialogDescription>
            </DialogHeader>
            <Input
              autoFocus
              aria-label="Command palette"
              value={query}
              placeholder="Pages and projects"
              onChange={(event) => {
                setQuery(event.target.value);
                setCommandIndex(0);
              }}
              onKeyDown={(event) => {
                if (event.key === "ArrowDown") {
                  event.preventDefault();
                  setCommandIndex((index) => Math.min(index + 1, Math.max(commands.length - 1, 0)));
                }
                if (event.key === "ArrowUp") {
                  event.preventDefault();
                  setCommandIndex((index) => Math.max(index - 1, 0));
                }
                if (event.key === "Enter" && commands[commandIndex]) {
                  event.preventDefault();
                  runCommand(commands[commandIndex].to);
                }
              }}
            />
            <ul className="max-h-64 space-y-1 overflow-y-auto text-sm" role="listbox" aria-label="Commands">
              {commands.map((item, index) => (
                <li key={item.id}>
                  <button
                    type="button"
                    role="option"
                    aria-selected={index === commandIndex}
                    className={`w-full rounded-md px-2 py-1 text-left ${index === commandIndex ? "bg-accent" : "hover:bg-accent"}`}
                    onClick={() => runCommand(item.to)}
                  >
                    {item.label}
                  </button>
                </li>
              ))}
            </ul>
          </DialogContent>
        </Dialog>
        <main id="content" className="min-w-0 overflow-x-auto px-4 py-6 md:px-6 xl:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
