import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api, ApiError, ensureSession, type Project } from "@/api/client";
import type { components } from "@/api/schema";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";

type SearchData = components["schemas"]["GlobalSearchResults"];
export type SearchOption = {
  id: string;
  label: string;
  to: string;
  context?: string;
};

function recordOptions(data: SearchData): SearchOption[] {
  const segment = encodeURIComponent;
  const root = (project: string) => "/p/" + segment(project);
  const options = data.projects.map((hit) => ({
    label: hit.name,
    to: root(hit.id),
    context: "Project",
  }));
  options.push(
    ...data.runs.map((hit) => ({
      label: hit.title || hit.id,
      to: root(hit.project_id) + "/runs/" + segment(hit.id),
      context: "Run · " + hit.project_name,
    })),
  );
  options.push(
    ...data.claims.map((hit) => ({
      label: hit.assertion,
      context: "Claim · " + hit.project_name + " · v" + hit.version,
      to:
        root(hit.project_id) +
        "/evidence?" +
        new URLSearchParams({
          claim: hit.id,
          store: hit.store,
          version: String(hit.version),
        }),
    })),
  );
  options.push(
    ...data.sources.map((hit) => ({
      label: hit.title,
      context: "Source · " + hit.project_name + " · v" + hit.version,
      to:
        root(hit.project_id) +
        "/evidence?" +
        new URLSearchParams({
          source: hit.id,
          store: hit.store,
          version: String(hit.version),
        }),
    })),
  );
  return options.map((item) => ({ ...item, id: item.to }));
}

export function GlobalSearch({
  actions,
  recentProjects,
  snapshotOnly,
  onClose,
}: {
  actions: SearchOption[];
  recentProjects: Project[];
  snapshotOnly: boolean;
  onClose: () => void;
}) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [index, setIndex] = useState(0);
  const listRef = useRef<HTMLUListElement>(null);
  const term = query.trim();
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(term), 150);
    return () => window.clearTimeout(timer);
  }, [term]);
  const search = useQuery({
    queryKey: ["global-search", debounced],
    enabled: !snapshotOnly && !!debounced && debounced === term,
    retry: false,
    gcTime: 0,
    queryFn: async ({ signal }) => {
      const path = "/api/search?" + new URLSearchParams({ q: debounced });
      try {
        return await api<SearchData>(path, { signal });
      } catch (error) {
        // A full workbench can open at the public benchmark dashboard without a session.
        if (
          !(error instanceof ApiError) ||
          error.code !== "unauthorized" ||
          signal.aborted
        )
          throw error;
        await ensureSession();
        return api<SearchData>(path, { signal });
      }
    },
  });
  const fetching =
    !snapshotOnly && !!term && (term !== debounced || search.isFetching);
  const matches = actions.filter((option) =>
    option.label.toLowerCase().includes(term.toLowerCase()),
  );
  if (!term && !snapshotOnly) {
    matches.push(
      ...recentProjects.slice(0, 8).map((p) => ({
        id: "project-" + p.id,
        label: p.name,
        context: "Project",
        to: "/p/" + encodeURIComponent(p.id),
      })),
    );
  } else if (
    !fetching &&
    !search.isError &&
    search.data?.query === term &&
    !snapshotOnly
  ) {
    matches.push(...recordOptions(search.data));
  }
  const selected = Math.min(index, matches.length - 1);
  useEffect(() => {
    listRef.current?.children[selected]?.scrollIntoView?.({ block: "nearest" });
  }, [selected]);
  function choose(option: SearchOption) {
    navigate(option.to);
    onClose();
  }
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent className="top-24 translate-y-0">
        <DialogHeader>
          <DialogTitle>Command palette</DialogTitle>
          <DialogDescription>
            {snapshotOnly
              ? "Search benchmark pages."
              : "Search projects, runs, claims, sources and pages."}
          </DialogDescription>
        </DialogHeader>
        <Input
          autoFocus
          role="combobox"
          aria-label="Command palette"
          aria-autocomplete="list"
          aria-expanded
          aria-controls="command-options"
          aria-activedescendant={
            selected >= 0 ? "command-option-" + selected : undefined
          }
          value={query}
          maxLength={200}
          placeholder={
            snapshotOnly ? "Find a benchmark page" : "Search the workbench"
          }
          onChange={(event) => {
            setQuery(event.target.value);
            setIndex(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
              event.preventDefault();
              setIndex(
                Math.max(
                  0,
                  Math.min(
                    matches.length - 1,
                    selected + (event.key === "ArrowDown" ? 1 : -1),
                  ),
                ),
              );
            } else if (event.key === "Enter" && matches[selected]) {
              event.preventDefault();
              choose(matches[selected]);
            }
          }}
        />
        <ul
          ref={listRef}
          id="command-options"
          role="listbox"
          aria-label="Commands"
          className="max-h-64 space-y-1 overflow-y-auto text-sm"
        >
          {matches.map((item, n) => (
            <li
              key={item.id}
              id={"command-option-" + n}
              role="option"
              aria-selected={n === selected}
              className={`cursor-pointer rounded-md px-2 py-1 ${n === selected ? "bg-accent" : "hover:bg-accent"}`}
              onClick={() => choose(item)}
            >
              <span className="block">{item.label}</span>
              {item.context && (
                <span className="block text-xs text-muted-foreground">
                  {item.context}
                </span>
              )}
            </li>
          ))}
        </ul>
        {fetching && <p role="status">Searching records…</p>}
        {!fetching && !snapshotOnly && term && search.isError && (
          <p role="alert">
            Record search is unavailable.{" "}
            <button
              type="button"
              className="underline"
              onClick={() => void search.refetch()}
            >
              Retry
            </button>
          </p>
        )}
        {!fetching && !search.isError && matches.length === 0 && (
          <p role="status">No matches.</p>
        )}
      </DialogContent>
    </Dialog>
  );
}
