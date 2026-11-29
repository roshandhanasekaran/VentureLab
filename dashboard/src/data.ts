import { useCallback, useEffect, useRef, useState } from "react";
import { readDataset, type Dataset } from "./model";

export type Run = { id: string; created_at: string };
async function json(url: string, init?: RequestInit) {
  const response = await fetch(url, { cache: "no-store", ...init });
  if (!response.ok)
    throw new Error("The server returned HTTP " + response.status + ".");
  return response.json();
}

export function useBenchmarks() {
  const [dataset, set] = useState<Dataset | null>(null),
    [live, setLive] = useState(false);
  const [runs, setRuns] = useState<Run[]>([]),
    [selected, select] = useState(""),
    [busy, setBusy] = useState(true);
  const [error, setError] = useState(""),
    generation = useRef(0);
  const update = useCallback(
    async (mode: "load" | "run" | "select", id = "") => {
      const ticket = ++generation.current;
      const current = () => generation.current === ticket;
      setBusy(true);
      setError("");
      try {
        let local = live;
        if (mode === "load") {
          try {
            const r = await json("/api/benchmarks/v1/health", {
              signal: AbortSignal.timeout(2500),
            });
            local = r?.service === "venturelab-benchmarks";
          } catch {
            local = false;
          }
          if (current()) setLive(local);
        }
        if (!local && mode !== "load")
          throw new Error("This action needs the local benchmark service.");
        if (mode === "run") {
          const created = await json("/api/benchmarks/v1/runs", { method: "POST" });
          id = created.id;
          if (!id) throw new Error("The service did not return a run ID.");
        }
        const metadata = local ? await json("/api/benchmarks/v1/runs") : { runs: [] };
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
            : "./benchmarks.json",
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
    [live],
  );
  useEffect(() => {
    void update("load");
    return () => {
      generation.current++;
    };
  }, []); // Probe only on initial load.
  return { dataset, live, runs, selected, busy, error, update };
}
