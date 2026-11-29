import { DemoBadge, PaidApiBadge } from "@/components/demo-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import type { Capabilities, Project } from "@/api/client";
import { api } from "@/api/client";
import { Menu, Moon, Search, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import { useState, type ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";

const NAV = [
  { to: "/", label: "Overview", group: "Workspace" },
  { to: "/projects", label: "Projects", group: "Workspace" },
  { to: "/workspace", label: "Workspace", group: "Workspace" },
  { to: "/runs", label: "Runs", group: "Workspace" },
  { to: "/history", label: "History", group: "Workspace" },
  { to: "/evidence", label: "Evidence", group: "Research" },
  { to: "/signals", label: "Signals", group: "Research", disabled: true, reason: "Release 2" },
  { to: "/organisations", label: "Organisations", group: "Research", disabled: true, reason: "Release 2" },
  { to: "/customers", label: "Customer discovery", group: "Research", disabled: true, reason: "Release 2" },
  { to: "/finance", label: "Finance", group: "Analysis" },
  { to: "/deliverables", label: "Deliverables", group: "Analysis" },
  { to: "/review", label: "Review inbox", group: "Analysis" },
  { to: "/learning", label: "Learning", group: "Analysis" },
  { to: "/settings", label: "Settings", group: "System" },
];

function NavItems({ onNavigate }: { onNavigate?: () => void }) {
  const groups = ["Workspace", "Research", "Analysis", "System"];
  return (
    <div className="space-y-5">
      {groups.map((group) => (
        <div key={group}>
          <p className="px-3 text-xs font-medium tracking-wide text-slate-300 uppercase">{group}</p>
          <div className="mt-1 space-y-1">
            {NAV.filter((item) => item.group === group).map((item) =>
              item.disabled ? (
                <div
                  key={item.label}
                  className="flex items-center justify-between rounded-md px-3 py-2 text-sm text-slate-300"
                  title={item.reason}
                >
                  <span>{item.label}</span>
                  <span className="text-[10px] uppercase">{item.reason}</span>
                </div>
              ) : (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === "/"}
                  onClick={onNavigate}
                  className={({ isActive }) =>
                    `block rounded-md px-3 py-2 text-sm ${isActive ? "bg-sidebar-accent text-white" : "text-slate-300 hover:bg-sidebar-accent"}`
                  }
                >
                  {item.label}
                </NavLink>
              ),
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

export function Shell({
  projects,
  project,
  onProject,
  capabilities,
  fixtureRun,
  children,
}: {
  projects: Project[];
  project?: Project;
  onProject: (id: string) => void;
  capabilities?: Capabilities;
  fixtureRun?: boolean;
  children: ReactNode;
}) {
  const { theme, setTheme } = useTheme();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<string[]>([]);
  const [open, setOpen] = useState(false);
  const fixture = Boolean(
    fixtureRun || project?.data_class === "fixture" || project?.fictional || capabilities?.fixture_mode,
  );

  async function search(value: string) {
    setQuery(value);
    if (value.trim().length < 2) {
      setHits([]);
      return;
    }
    const result = await api<{ projects: Project[]; claims: { assertion: string }[] }>(
      `/api/search?q=${encodeURIComponent(value)}`,
    );
    setHits([
      ...result.projects.map((item) => item.name),
      ...result.claims.map((item) => item.assertion).slice(0, 5),
    ]);
  }

  return (
    <div className="min-h-screen bg-background md:grid md:grid-cols-[248px_1fr]">
      <aside className="hidden min-h-screen flex-col bg-sidebar px-3 py-4 text-sidebar-foreground md:flex">
        <div className="px-3 pb-6">
          <p className="text-lg font-semibold text-white">VentureLab</p>
          <p className="text-xs text-slate-300">EnterpriseTECH preparation</p>
        </div>
        <NavItems />
      </aside>
      <div className="min-w-0">
        <header className="flex min-h-16 flex-wrap items-center gap-2 border-b px-3 py-2 md:flex-nowrap md:px-5">
          <Sheet open={open} onOpenChange={setOpen}>
            <SheetTrigger asChild>
              <Button variant="outline" size="icon" className="md:hidden" aria-label="Open navigation">
                <Menu />
              </Button>
            </SheetTrigger>
            <SheetContent side="left" className="bg-sidebar text-sidebar-foreground">
              <SheetHeader>
                <SheetTitle className="text-white">VentureLab</SheetTitle>
              </SheetHeader>
              <NavItems onNavigate={() => setOpen(false)} />
            </SheetContent>
          </Sheet>
          <label className="min-w-0 flex-1">
            <span className="sr-only">Project</span>
            <select
              className="h-8 w-full rounded-md border bg-card px-2 text-sm md:max-w-xs"
              value={project?.id ?? ""}
              onChange={(event) => onProject(event.target.value)}
            >
              <option value="">No project selected</option>
              {projects.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          <div className="relative hidden w-64 lg:block">
            <Search className="absolute top-2 left-2 size-4 text-muted-foreground" />
            <Input
              aria-label="Search projects and claims"
              className="pl-8"
              value={query}
              placeholder="Search"
              onChange={(event) => void search(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  navigate("/evidence");
                }
              }}
            />
            {hits.length > 0 && (
              <div className="absolute z-10 mt-1 w-full rounded-md border bg-popover p-2 text-sm shadow">
                {hits.map((hit) => (
                  <p key={hit} className="truncate py-1">
                    {hit}
                  </p>
                ))}
              </div>
            )}
          </div>
          <div className="flex basis-full items-center gap-2 md:basis-auto">
            <DemoBadge show={fixture} />
            <PaidApiBadge enabled={Boolean(capabilities?.paid_api_enabled)} />
            <Button
              variant="outline"
              size="icon"
              aria-label="Toggle colour theme"
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? <Sun /> : <Moon />}
            </Button>
          </div>
        </header>
        <main className="px-4 py-5 md:px-6">{children}</main>
      </div>
    </div>
  );
}
