import { api, type Run, type Task } from "@/api/client";
import { ErrorAlert } from "@/components/states";
import { Button } from "@/components/ui/button";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { RunActivity } from "./run-activity";

type Snapshot = {
  available?: boolean;
  reason?: string;
  project?: {
    name: string;
    objective: string;
    geography: string;
    reporting_currency: string;
  };
  assumption?: {
    id: string;
    version: number;
    customer: Record<string, unknown>;
    vendor: Record<string, unknown>;
  } | null;
  sources?: { source_id: string; sha256: string }[];
  source_pins?: unknown[];
  gate_pin?: string;
  gate_version?: string;
};

function useInputs(runId: string) {
  return useQuery({
    queryKey: ["run-inputs", runId],
    queryFn: () =>
      api<Snapshot>("/api/runs/" + encodeURIComponent(runId) + "/inputs"),
  });
}

function inputRows(snapshot: Snapshot) {
  const rows: Record<string, string> = {};
  const add = (group: string, value: Record<string, unknown> = {}) => {
    for (const [field, v] of Object.entries(value))
      rows[group + "." + field] = typeof v === "string" ? v : JSON.stringify(v);
  };
  if (snapshot.project) {
    const { name, objective, geography, reporting_currency } = snapshot.project;
    add("brief", { name, objective, geography, reporting_currency });
  }
  if (snapshot.assumption) {
    add("assumption", { version: snapshot.assumption.version });
    add("customer", snapshot.assumption.customer);
    add("vendor", snapshot.assumption.vendor);
  }
  for (const source of snapshot.sources || [])
    rows["source." + source.source_id] = source.sha256;
  if (snapshot.source_pins?.length)
    rows["source revisions"] = JSON.stringify(snapshot.source_pins);
  if (snapshot.gate_pin) rows["review procedure"] = snapshot.gate_pin;
  return rows;
}
function InputDetails({ runId }: { runId: string }) {
  const snapshot = useInputs(runId);
  if (snapshot.isPending) return <p>Loading original inputs…</p>;
  if (snapshot.isError) return <ErrorAlert error={snapshot.error} />;
  if (snapshot.data.available === false)
    return (
      <p>
        {snapshot.data.reason ||
          "The original input snapshot is unavailable for this run."}
      </p>
    );
  return (
    <dl className="mt-2 grid gap-2 text-sm">
      {Object.entries(inputRows(snapshot.data)).map(([k, v]) => (
        <div className="break-words" key={k}>
          <dt className="font-medium">{k}</dt>
          <dd className="break-all">{v}</dd>
        </div>
      ))}
    </dl>
  );
}
export function CompareRunInputs({
  first,
  second,
}: {
  first: Run;
  second: Run;
}) {
  const left = useInputs(first.id),
    right = useInputs(second.id);
  if (left.isError || right.isError)
    return <ErrorAlert error={left.error || right.error} />;
  if (!left.data || !right.data) return <p>Loading pinned inputs…</p>;
  if (left.data.available === false || right.data.available === false)
    return (
      <p className="mt-2">
        A complete input snapshot was not recorded for at least one of these
        runs.
      </p>
    );
  const a = inputRows(left.data),
    b = inputRows(right.data);
  const fields = [...new Set([...Object.keys(a), ...Object.keys(b)])].filter(
    (k) => a[k] !== b[k],
  );
  return fields.length ? (
    <table className="mt-3 w-full table-fixed text-left">
      <caption className="sr-only">Pinned input differences</caption>
      <thead>
        <tr>
          <th>Input</th>
          <th>First run</th>
          <th>Second run</th>
        </tr>
      </thead>
      <tbody>
        {fields.map((k) => (
          <tr key={k} className="break-all border-t">
            <td>{k}</td>
            <td>{a[k] ?? "Absent"}</td>
            <td>{b[k] ?? "Absent"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  ) : (
    <p className="mt-2">
      Both runs used the same recorded brief, assumptions, sources and review
      procedure.
    </p>
  );
}

export function TaskOutput({ task }: { task: Task }) {
  const [open, setOpen] = useState(false);
  const result = useQuery({
    queryKey: ["task-result", task.id],
    enabled: open,
    queryFn: () =>
      api<{
        result: { summary?: string; unresolved_questions?: string[] };
        output: unknown;
      }>("/api/tasks/" + encodeURIComponent(task.id) + "/result"),
  });
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer">Saved result</summary>
      {result.isError ? (
        <p>There is no accessible accepted result for this task.</p>
      ) : result.data ? (
        <>
          <p>{result.data.result?.summary}</p>
          {result.data.result?.unresolved_questions?.map((q, i) => (
            <p key={i}>{q}</p>
          ))}
          {result.data.output != null && (
            <pre className="max-h-64 max-w-md overflow-auto whitespace-pre-wrap break-all text-xs">
              {JSON.stringify(result.data.output, null, 2)}
            </pre>
          )}
        </>
      ) : (
        open && <p>Loading result…</p>
      )}
    </details>
  );
}
function HumanDecision({ run, task }: { run: Run; task: Task }) {
  const [answer, setAnswer] = useState("");
  const queries = useQueryClient();
  const review = task.stage === "independent_review";
  const save = useMutation({
    mutationFn: () =>
      api("/api/runs/" + encodeURIComponent(run.id) + "/continue", {
        method: "POST",
        body: JSON.stringify({ task_id: task.id, answer: answer.trim() }),
      }),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: ["run", run.id] });
      void queries.invalidateQueries({ queryKey: ["history"] });
    },
  });
  return (
    <form
      className="space-y-2 rounded-lg border p-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (answer.trim()) save.mutate();
      }}
    >
      <label className="block font-semibold">
        {task.question ||
          (review ? "Independent review decision" : "Information required")}
        {review ? (
          <select
            className="ml-2 rounded border bg-background p-2"
            value={answer}
            onChange={(event) => setAnswer(event.target.value)}
          >
            <option value="">Choose a decision</option>
            <option value="accept">Accept</option>
            <option value="repair">Request repair</option>
          </select>
        ) : (
          <textarea
            className="mt-2 block w-full rounded border bg-background p-2"
            maxLength={8192}
            value={answer}
            onChange={(event) => setAnswer(event.target.value)}
          />
        )}
      </label>
      <Button type="submit" disabled={!answer.trim() || save.isPending}>
        Continue API run
      </Button>
      {save.isError && <ErrorAlert error={save.error} />}
    </form>
  );
}

export function RunDetails({ run }: { run: Run }) {
  const queries = useQueryClient();
  const [inputsOpen, showInputs] = useState(false);
  const action = useMutation({
    mutationFn: (name: string) =>
      api("/api/runs/" + encodeURIComponent(run.id) + "/" + name, {
        method: "POST",
      }),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: ["run", run.id] });
      void queries.invalidateQueries({ queryKey: ["history"] });
    },
  });
  const actions = run.available_actions || [];
  return (
    <div className="mt-6 space-y-4">
      <div className="flex flex-wrap gap-2">
        {actions.map((name) => (
          <Button
            key={name}
            disabled={action.isPending}
            variant="outline"
            onClick={() => action.mutate(name)}
          >
            {name === "cancel" && run.mode !== "fixture"
              ? "Request cancellation"
              : name === "pause"
                ? "Pause scheduling"
                : name === "resume"
                  ? "Resume scheduling"
                  : "Cancel run"}
          </Button>
        ))}
      </div>
      {action.isError && <ErrorAlert error={action.error} />}
      {run.status === "pausing" && (
        <p className="text-sm">
          Scheduling is paused while previously dispatched work settles.
        </p>
      )}
      {run.status === "cancel_requested" && (
        <p className="text-sm">
          Cancellation requested. Confirmation is pending for work already
          dispatched.
        </p>
      )}
      <details
        className="rounded-lg border p-4"
        onToggle={(event) => showInputs(event.currentTarget.open)}
      >
        <summary className="cursor-pointer font-semibold">
          Inputs at admission
        </summary>
        {inputsOpen && <InputDetails runId={run.id} />}
      </details>
      {run.mode === "api" &&
        run.tasks
          .filter(
            (task) =>
              task.status === "waiting_input" ||
              (task.status === "waiting_commit" &&
                task.stage === "independent_review"),
          )
          .map((task) => <HumanDecision key={task.id} run={run} task={task} />)}
      <RunActivity
        key={run.id}
        runId={run.id}
        terminal={["succeeded", "cancelled", "failed"].includes(run.status)}
      />
    </div>
  );
}
export function RetryTask({ task, run }: { task: Task; run: Run }) {
  const queries = useQueryClient();
  const retry = useMutation({
    mutationFn: () =>
      api("/api/tasks/" + encodeURIComponent(task.id) + "/retry", {
        method: "POST",
      }),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: ["run", run.id] });
      void queries.invalidateQueries({ queryKey: ["history"] });
    },
  });
  if (!task.can_retry) return null;
  return (
    <>
      <Button
        size="sm"
        variant="outline"
        disabled={retry.isPending}
        onClick={() => retry.mutate()}
      >
        Retry branch
      </Button>
      {retry.isError && <ErrorAlert error={retry.error} />}
    </>
  );
}
