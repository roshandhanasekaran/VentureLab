import { api, type Capabilities, type Project } from "@/api/client";
import { DemoBadge, ModePill, PaidApiBadge } from "@/components/demo-badge";
import { Button } from "@/components/ui/button";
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

const GLOBAL = [
  { to: "/projects", label: "Projects", icon: FolderKanban },
  { to: "/history", label: "History", icon: History },
  { to: "/settings", label: "Settings", icon: Settings },
];

function projectLinks(id: string) {
  return [
    { to: `/p/${id}`, label: "Overview", icon: LayoutDashboard, end: true },
    { to: `/p/${id}/brief`, label: "Brief", icon: FileText, end: false },
    { to: `/p/${id}/inputs`, label: "Sources and assumptions", icon: ListChecks, end: false },
    { to: `/p/${id}/runs`, label: "Runs", icon: Play, end: false },
    { to: `/p/${id}/evidence`, label: "Evidence", icon: Scale, end: false },
    { to: `/p/${id}/scenarios`, label: "Scenarios", icon: LineChart, end: false },
    { to: `/p/${id}/review`, label: "Review", icon: Inbox, end: false },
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
  const navigate = useNavigate();
  const { theme, setTheme } = useTheme();
  const [open, setOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const searchButton = useRef<HTMLButtonElement>(null);
  const [query, setQuery] = useState("");
  const projects = useQuery({
    queryKey: ["projects"],
    queryFn: () => api<{ projects: Project[] }>("/api/projects"),
  });
  const capabilities = useQuery({
    queryKey: ["capabilities"],
    queryFn: () => api<Capabilities>("/api/capabilities"),
  });
  const list = useMemo(() => projects.data?.projects ?? [], [projects.data]);
  const project = list.find((item) => item.id === activeId);
  const fixture = Boolean(project?.data_class === "fixture" || project?.fictional || capabilities.data?.fixture_mode);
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

  const hits = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (needle.length < 1) {
      return list.slice(0, 8);
    }
    return list.filter((item) => item.name.toLowerCase().includes(needle)).slice(0, 8);
  }, [list, query]);

  function chooseTheme(next: string) {
    setTheme(next);
    void api("/api/preferences", { method: "PATCH", body: JSON.stringify({ theme: next }) });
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
        <NavLink to="/release-2" className="shrink-0 px-2 text-xs text-muted-foreground" onClick={() => setOpen(false)}>
          <span className={compact ? "sr-only xl:not-sr-only" : undefined}>
            Release 2: Signals, Organisations, Customer discovery, Learning
          </span>
          {compact && <span className="xl:hidden">R2</span>}
        </NavLink>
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
            <span className="text-muted-foreground">Projects</span>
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
          <div className="ml-auto flex basis-full flex-wrap items-center justify-end gap-2 sm:basis-auto">
            <Button ref={searchButton} variant="outline" aria-label="Search" onClick={() => setSearchOpen(true)}>
              <Search className="size-4" />
              <span className="hidden lg:inline">Search</span>
            </Button>
            <span className="hidden sm:inline-flex">
              <ModePill mode={capabilities.data?.execution_mode || "assisted"} />
            </span>
            <DemoBadge show={fixture} />
            <PaidApiBadge enabled={Boolean(capabilities.data?.paid_api_enabled)} />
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
        {searchOpen && (
          <div className="border-b border-border bg-card px-4 py-3" role="dialog" aria-label="Search">
            <Input
              autoFocus
              aria-label="Search projects"
              value={query}
              placeholder="Projects, or press Escape"
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Escape") {
                  setSearchOpen(false);
                  searchButton.current?.focus();
                }
                if (event.key === "Enter" && hits[0]) {
                  navigate(`/p/${hits[0].id}`);
                  setSearchOpen(false);
                }
              }}
            />
            <ul className="mt-2 text-sm">
              {hits.map((item) => (
                <li key={item.id}>
                  <button
                    className="w-full rounded-md px-2 py-1 text-left hover:bg-accent"
                    onClick={() => {
                      navigate(`/p/${item.id}`);
                      setSearchOpen(false);
                    }}
                  >
                    {item.name}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        <main id="content" className="min-w-0 overflow-x-auto px-4 py-6 md:px-6 xl:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
