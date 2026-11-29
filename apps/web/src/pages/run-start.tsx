import { api, type Capabilities, type Run } from "@/api/client";
import { ErrorAlert } from "@/components/states";
import { Button } from "@/components/ui/button";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useState } from "react";

type Policy = { permitted_processing: string[] };
type Mode = "fixture" | "assisted" | "native_webhook" | "api";
export function RunStart({
  projectId,
  fixture,
}: {
  projectId: string;
  fixture: boolean;
}) {
  const navigate = useNavigate(),
    queries = useQueryClient();
  const path = "/api/projects/" + encodeURIComponent(projectId);
  const [attempt, setAttempt] = useState(() => crypto.randomUUID());
  const [choice, choose] = useState<Mode>(fixture ? "fixture" : "assisted");
  const [pendingGrant, setPendingGrant] = useState<{
    target: string;
    allow: boolean;
  } | null>(null);
  const key = ["project-policy", projectId];
  const policy = useQuery({
    queryKey: key,
    queryFn: () => api<Policy>(path + "/research/policy"),
  });
  const capabilities = useQuery({
    queryKey: ["capabilities"],
    queryFn: () => api<Capabilities>("/api/capabilities"),
  });
  const destinations = policy.data?.permitted_processing || [];
  const native = destinations.includes("native_grok"),
    xai = destinations.includes("xai_api");
  const paidAvailable = Boolean(capabilities.data?.modes.api?.enabled);
  const routineAvailable = Boolean(capabilities.data?.modes.webhook?.enabled);
  const choices: { value: Mode; label: string }[] = [
    { value: "assisted", label: "Assisted · manual Grok handoff" },
    { value: "fixture", label: "Offline fictional fixture" },
  ];
  if (native && routineAvailable)
    choices.push({ value: "native_webhook", label: "Native Grok routine" });
  if (xai && paidAvailable)
    choices.push({ value: "api", label: "Paid xAI API" });
  // A revoked connection requires a fresh mode selection before an external run.
  const eligible =
    choices.some((item) => item.value === choice) &&
    (choice === "fixture" || (choice === "api" ? xai : native));
  const change = useMutation({
    mutationFn: ({ target, allow }: { target: string; allow: boolean }) => {
      const revised = new Set(policy.data!.permitted_processing);
      if (allow) revised.add(target);
      else revised.delete(target);
      return api<Policy>(path + "/research/policy", {
        method: "PUT",
        body: JSON.stringify({ destinations: [...revised] }),
      });
    },
    onSettled: () => setPendingGrant(null),
    onSuccess: (updated) => {
      queries.setQueryData(key, updated);
      void queries.invalidateQueries({ queryKey: ["project", projectId] });
    },
  });
  const start = useMutation({
    mutationFn: () =>
      api<Run>(path + "/runs", {
        method: "POST",
        headers: { "Idempotency-Key": attempt },
        body: JSON.stringify({ mode: choice, workflow: "example" }),
      }),
    onSuccess: (run) => {
      setAttempt(crypto.randomUUID());
      void queries.invalidateQueries({ queryKey: ["history"] });
      navigate(
        "/p/" +
          encodeURIComponent(projectId) +
          "/runs/" +
          encodeURIComponent(run.id),
      );
    },
  });
  const grants = [
    {
      target: "native_grok",
      allowed: native,
      label: "Allow native Grok processing for this project",
    },
  ];
  if (paidAvailable || xai)
    grants.push({
      target: "xai_api",
      allowed: xai,
      label: "Allow xAI API processing for this project",
    });
  return (
    <div className="mt-3 space-y-3 rounded-lg border p-4">
      {grants.map((grant) => (
        <label
          key={grant.target}
          className="flex items-center gap-2 text-sm font-medium"
        >
          <input
            type="checkbox"
            checked={
              pendingGrant?.target === grant.target
                ? pendingGrant.allow
                : grant.allowed
            }
            disabled={
              !policy.data ||
              policy.isError ||
              change.isPending ||
              start.isPending
            }
            onChange={(event) => {
              const request = {
                target: grant.target,
                allow: event.currentTarget.checked,
              };
              setPendingGrant(request);
              change.mutate(request);
            }}
          />
          {grant.label}
        </label>
      ))}
      <p className="text-sm text-muted-foreground">
        Sharing also requires permission for each source version.
      </p>
      <label className="flex flex-wrap items-center gap-2 text-sm">
        Execution mode
        <select
          className="rounded border bg-background p-2"
          value={choice}
          disabled={start.isPending}
          onChange={(event) => {
            choose(event.target.value as Mode);
            setAttempt(crypto.randomUUID());
          }}
        >
          {choices.map((item) => (
            <option key={item.value} value={item.value}>
              {item.label}
            </option>
          ))}
          {!choices.some((item) => item.value === choice) && (
            <option value={choice} disabled>
              Selected mode unavailable
            </option>
          )}
        </select>
      </label>
      {policy.isError && (
        <ErrorAlert error={policy.error} onRetry={() => policy.refetch()} />
      )}
      {change.isError && <ErrorAlert error={change.error} />}
      <Button
        disabled={!eligible || start.isPending || change.isPending}
        onClick={() => start.mutate()}
      >
        {choice === "api" ? "Start paid API run" : "Start run"}
      </Button>
      {start.isError && <ErrorAlert error={start.error} />}
    </div>
  );
}
