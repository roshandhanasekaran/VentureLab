import { useCallback, useEffect, useRef, useState } from "react";
import { readDataset, type Dataset } from "./model";

import snapshotUrl from "../../../../../dashboard/public/benchmarks.json?url";

export type Run = { id: string; created_at: string };
async function json(url: string, init?: RequestInit) {
  const response = await fetch(url, { cache: "no-store", ...init });
  if (!response.ok)
    throw new Error("The server returned HTTP " + response.status + ".");
  return response.json();
}

async function discover() {
  if (import.meta.env.VITE_BENCHMARK_SNAPSHOT_ONLY === "true") return null;
  const response = await fetch("/api/benchmarks/v1/health", {
    cache: "no-store",
    signal: AbortSignal.timeout(2500),
  });
  // Static hosts can return either 404 or their HTML entry point for an unknown path.
  if (
    response.status === 404 ||
    response.status === 405 ||
    response.headers.get("content-type")?.includes("text/html")
  )
    return null;
  if (!response.ok)
    throw new Error("Benchmark service returned HTTP " + response.status + ".");
  const capability = await response.json();
  return capability?.service === "venturelab-benchmarks" ? capability : null;
}

export function useBenchmarks() {
  const [dataset, set] = useState<Dataset | null>(null),
    [live, setLive] = useState(false);
  const [runs, setRuns] = useState<Run[]>([]),
    [selected, select] = useState(""),
    [busy, setBusy] = useState(true);
  const [error, setError] = useState(""),
    generation = useRef(0);
  const connection = useRef<{ session_required?: boolean } | null>(null);
  const update = useCallback(
    async (mode: "load" | "run" | "select", id = "") => {
      const ticket = ++generation.current;
      const current = () => generation.current === ticket;
      setBusy(true);
      setError("");
      try {
        if (mode === "load") {
          const capability = await discover();
          if (!current()) return;
          connection.current = capability;
          setLive(Boolean(capability));
        }
        const local = Boolean(connection.current);
        if (!local && mode !== "load")
          throw new Error("This action needs the local benchmark service.");
        if (mode === "run") {
          if (connection.current?.session_required)
            await json("/api/session", { credentials: "same-origin" });
          const created = await json("/api/benchmarks/v1/runs", {
            method: "POST",
          });
          id = created.id;
          if (!id) throw new Error("The service did not return a run ID.");
        }
        const metadata = local
          ? await json("/api/benchmarks/v1/runs")
          : { runs: [] };
        if (!Array.isArray(metadata?.runs))
          throw new Error("The service returned an invalid run list.");
        if (local && !metadata.runs.length && !id) {
          if (current()) {
            set(null);
            setRuns([]);
            select("");
          }
          return;
        }
        const data = await json(
          local
            ? id
              ? "/api/benchmarks/v1/runs/" + encodeURIComponent(id)
              : "/api/benchmarks/v1/latest"
            : snapshotUrl,
        );
        const checked = readDataset(data);
        if (current()) {
          set(checked);
          setLive(local);
          setRuns(metadata.runs ?? []);
          select(id);
        }
      } catch (e) {
        if (current())
          setError(
            e instanceof Error
              ? e.message
              : "Benchmark data could not be loaded.",
          );
      } finally {
        if (current()) setBusy(false);
      }
    },
    [],
  );
  const invalidate = useCallback(() => {
    generation.current++;
  }, []);
  useEffect(() => {
    void update("load");
    return invalidate;
  }, [update, invalidate]);
  return { dataset, live, runs, selected, busy, error, update };
}
