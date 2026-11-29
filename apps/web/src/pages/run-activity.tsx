import { api } from "@/api/client";
import { london } from "@/lib/format";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

type Entry = {
  seq: number;
  event_type: string;
  created_at: string;
  actor: string;
};
type Batch = { run_id: string; current_seq: number; events: Entry[] };

export function RunActivity({
  runId,
  terminal,
}: {
  runId: string;
  terminal: boolean;
}) {
  const queries = useQueryClient();
  const [entries, setEntries] = useState<Entry[]>([]);
  const [connection, setConnection] = useState("Reading history");
  useEffect(() => {
    let stopped = false;
    let cursor = 0;
    let stream: EventSource | undefined;
    let timer: ReturnType<typeof setTimeout>;
    const controller = new AbortController();
    const url = "/api/runs/" + encodeURIComponent(runId) + "/events";
    function append(batch: Entry[]) {
      const next = batch
        .filter((entry) => entry.seq > cursor)
        .sort((a, b) => a.seq - b.seq);
      if (!next.length || stopped) return;
      cursor = next[next.length - 1].seq;
      setEntries((previous) => [...previous, ...next]);
    }
    function refreshRun() {
      void queries.invalidateQueries({ queryKey: ["run", runId] });
      void queries.invalidateQueries({ queryKey: ["history"] });
    }
    async function readHistory() {
      let batch: Batch;
      do {
        batch = await api<Batch>(url + "/history?after_seq=" + cursor, {
          signal: controller.signal,
        });
        if (stopped) return;
        if (
          batch.run_id !== runId ||
          (batch.current_seq > cursor && !batch.events.length)
        ) {
          throw new Error("Run history returned an inconsistent cursor.");
        }
        append(batch.events);
      } while (batch.current_seq > cursor);
    }
    async function connect() {
      try {
        const before = cursor;
        await readHistory();
        if (stopped) return;
        if (before !== cursor) refreshRun();
        if (terminal) {
          setConnection("Saved activity");
          return;
        }
        if (typeof EventSource === "undefined") {
          setConnection("Polling for updates");
          timer = setTimeout(connect, 3000);
          return;
        }
        stream = new EventSource(url + "?live=true&after_seq=" + cursor);
        stream.onopen = () => {
          if (!stopped) setConnection("Live updates");
        };
        stream.onmessage = (message) => {
          if (stopped) return;
          const event: Entry = JSON.parse(message.data);
          if (event.seq > cursor) {
            append([event]);
            refreshRun();
          }
        };
        stream.onerror = () => {
          stream?.close();
          if (!stopped) {
            setConnection("Reconnecting from saved history");
            timer = setTimeout(connect, 2000);
          }
        };
      } catch {
        if (!stopped) {
          setConnection("Activity unavailable · retrying");
          timer = setTimeout(connect, 3000);
        }
      }
    }
    setEntries([]);
    setConnection("Reading history");
    void connect();
    return () => {
      stopped = true;
      controller.abort();
      stream?.close();
      clearTimeout(timer);
    };
  }, [queries, runId, terminal]);
  return (
    <section
      className="space-y-2 rounded-lg border p-4"
      aria-label="Run activity"
    >
      <div className="flex items-center justify-between gap-3">
        <h2 className="font-semibold">Activity</h2>
        <span className="text-xs text-muted-foreground" role="status">
          {connection}
        </span>
      </div>
      {entries.length > 0 ? (
        <ol
          tabIndex={0}
          aria-label="Ordered run events"
          className="max-h-72 space-y-1 overflow-y-auto text-sm"
        >
          {entries.map((event) => (
            <li key={event.seq} className="flex flex-wrap gap-x-3">
              <span className="font-mono text-xs">#{event.seq}</span>
              <span>{event.event_type.replaceAll("_", " ")}</span>
              <span className="text-muted-foreground">
                {event.actor} · {london(event.created_at)}
              </span>
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-sm text-muted-foreground">
          No recorded events to show.
        </p>
      )}
    </section>
  );
}
