import { AssumptionEditor, type Assumption } from "./assumption-editor";
import { RunCost } from "./run-cost";
import { RunStart } from "./run-start";
import { SourceReader } from "@/pages/source-reader";
import { SkillAdvice } from "@/features/skill-advice/SkillAdvice";
import { CompareRunInputs, RetryTask, RunDetails, TaskOutput } from "./run-detail";
import { api, ApiError, gbp, type Artifact, type Capabilities, type Claim, type Finding, type Project, type Run, type Source } from "@/api/client";
import { StatusText } from "@/components/status-text";
import { EmptyState, ErrorAlert, LoadingRows } from "@/components/states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { london, shortHash } from "@/lib/format";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import ReactECharts from "echarts-for-react";

type Detail = {
  project: Project;
  sources: Source[];
  claims: Claim[];
  assumptions: Assumption[];
  findings: Finding[];
  artifacts: Artifact[];
};

function useDetail(projectId?: string) {
  return useQuery({
    queryKey: ["project", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<Detail>(`/api/projects/${projectId}`),
  });
}

function useRuns(projectId?: string) {
  return useQuery({
    queryKey: ["history", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<{ runs: Run[] }>(`/api/history?project_id=${projectId}`),
  });
}

function Region({ query, label, children }: { query: { isLoading: boolean; isError: boolean; error: unknown; refetch: () => void }; label: string; children: ReactNode }) {
  if (query.isLoading) {
    return <LoadingRows label={label} />;
  }
  if (query.isError) {
    return <ErrorAlert error={query.error} onRetry={() => query.refetch()} />;
  }
  return children;
}

export function ProjectsPage({ creating = false }: { creating?: boolean }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => api<{ projects: Project[] }>("/api/projects") });
  const [name, setName] = useState("");
  const [objective, setObjective] = useState("");
  const [geography, setGeography] = useState("United Kingdom");
  const [currency, setCurrency] = useState("GBP");
  const duplicate = (projects.data?.projects ?? []).some((item) => item.name.trim() === name.trim() && name.trim());
  const create = useMutation({
    mutationFn: () =>
      api<Project>("/api/projects", {
        method: "POST",
        body: JSON.stringify({ name, objective, geography, reporting_currency: currency }),
      }),
    onSuccess: (project) => {
      toast.success("Project created");
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      navigate(`/p/${project.id}/brief`);
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const seed = useMutation({
    mutationFn: () => api<{ project_id: string }>("/api/demo/seed", { method: "POST" }),
    onSuccess: (result) => {
      toast.success("Fictional case loaded");
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      navigate(`/p/${result.project_id}`);
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const rows = projects.data?.projects ?? [];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1>Projects</h1>
        <div className="flex gap-2">
          <Button variant="outline" disabled={seed.isPending} onClick={() => seed.mutate()}>
            Load fictional case
          </Button>
          <Button onClick={() => navigate("/projects/new")}>Create project</Button>
        </div>
      </div>
      <Region query={projects} label="projects">
        {rows.length === 0 ? (
          <EmptyState
            title="No projects yet"
            body="Create one, or load the fictional case. It is labelled DEMO / FIXTURE."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="as-list w-full text-sm">
              <caption className="sr-only">Projects</caption>
              <thead>
                <tr className="micro text-left">
                  <th className="py-2">Name</th>
                  <th className="hidden py-2 md:table-cell">Objective</th>
                  <th className="hidden py-2 lg:table-cell">Geography</th>
                  <th className="py-2">Currency</th>
                  <th className="py-2">Updated</th>
                  <th className="py-2">Data</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((project) => (
                  <tr key={project.id} className="h-11 border-t border-border">
                    <td className="pr-3 font-medium" data-label="Name">
                      <Link to={`/p/${project.id}`}>{project.name}</Link>
                    </td>
                    <td className="hidden max-w-xs truncate pr-3 text-muted-foreground md:table-cell" data-label="Objective">{project.objective}</td>
                    <td className="hidden pr-3 lg:table-cell" data-label="Geography">{project.geography || "Unknown"}</td>
                    <td className="pr-3" data-label="Currency">{project.reporting_currency}</td>
                    <td className="pr-3 text-muted-foreground" data-label="Updated">{london(project.updated_at)}</td>
                    <td data-label="Data">{project.data_class === "fixture" ? "DEMO / FIXTURE" : "User"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Region>
      <Dialog open={creating} onOpenChange={(open) => !open && navigate("/projects")}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Create project</DialogTitle>
          </DialogHeader>
          <div className="space-y-3">
            <Input aria-label="Project name" value={name} onChange={(event) => setName(event.target.value)} placeholder="Name" />
            <Textarea aria-label="Objective" value={objective} onChange={(event) => setObjective(event.target.value)} placeholder="Objective" />
            <Input aria-label="Geography" value={geography} onChange={(event) => setGeography(event.target.value)} />
            <div role="radiogroup" aria-label="Reporting currency" className="flex flex-wrap gap-2">
              {["GBP", "EUR", "USD"].map((code) => (
                <Button
                  key={code}
                  type="button"
                  variant={currency === code ? "default" : "outline"}
                  aria-pressed={currency === code}
                  onClick={() => setCurrency(code)}
                >
                  {code}
                </Button>
              ))}
            </div>
            <p className="text-[13px] text-muted-foreground">Source policy is read-only for release 1: remote processing local-only.</p>
            {duplicate && <p className="text-[13px] text-warning-foreground">A project called {name} already exists. You can still create this one.</p>}
          </div>
          <DialogFooter>
            <Button disabled={!name.trim() || create.isPending} onClick={() => create.mutate()}>
              Create and continue to brief
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export function OverviewPage() {
  const { projectId = "" } = useParams();
  const detail = useDetail(projectId);
  const runs = useRuns(projectId);
  const project = detail.data?.project;
  const latest = runs.data?.runs[0];
  const capabilities = useQuery({
    queryKey: ["capabilities"],
    queryFn: () => api<Capabilities>("/api/capabilities"),
  });
  const next = !detail.data?.sources.length
    ? { label: "Import the brief", to: `/p/${projectId}/brief` }
    : !detail.data?.assumptions.length
      ? { label: "Add assumptions", to: `/p/${projectId}/inputs` }
      : latest?.tasks?.some((task) => task.status === "waiting_native")
        ? { label: "Open handoff", to: `/p/${projectId}/runs/${latest.id}` }
        : { label: "Open runs", to: `/p/${projectId}/runs` };
  return (
    <Region query={detail} label="project">
      <h1>{project?.name}</h1>
      <p className="mt-1 max-w-[72ch] text-sm text-muted-foreground">{project?.objective}</p>
      {project?.fictional && (
        <p className="mt-3 max-w-[72ch] text-sm">These figures are fictional test inputs. They are not observed savings.</p>
      )}
      <dl className="mt-6 grid gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-4">
        {[
          ["Stage", latest?.status || "No run"],
          ["Run mode", latest?.mode || capabilities.data?.execution_mode || "assisted"],
          ["Open findings", String(detail.data?.findings.filter((item) => item.status !== "resolved").length ?? 0)],
          ["Latest artifact", detail.data?.artifacts[0]?.freshness || "Unavailable"],
        ].map(([key, value]) => (
          <div key={key} className="bg-muted px-3 py-3">
            <dt className="micro">{key}</dt>
            <dd className="mt-1 text-sm">{value}</dd>
          </div>
        ))}
      </dl>
      <div className="mt-6 flex items-center justify-between gap-3 max-md:sticky max-md:bottom-0 max-md:z-10 max-md:-mx-4 max-md:border-t max-md:border-border max-md:bg-background max-md:px-4 max-md:py-3">
        <p className="text-sm">Next step: {next.label}.</p>
        <Button asChild>
          <Link to={next.to}>{next.label}</Link>
        </Button>
      </div>
    </Region>
  );
}

export function BriefPage() {
  const { projectId = "" } = useParams();
  const detail = useDetail(projectId);
  const queryClient = useQueryClient();
  const [text, setText] = useState("");
  const paste = useMutation({
    mutationFn: () =>
      api(`/api/projects/${projectId}/documents/text`, {
        method: "POST",
        body: JSON.stringify({ text, filename: "brief.md" }),
      }),
    onSuccess: () => {
      toast.success("Brief stored as a source");
      setText("");
      void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const upload = useMutation({
    mutationFn: async (file: File) => {
      const body = new FormData();
      body.set("upload", file);
      const response = await fetch(`/api/projects/${projectId}/documents`, { method: "POST", body, credentials: "include" });
      if (!response.ok) {
        throw new ApiError("The file was rejected.", "upload_rejected");
      }
    },
    onSuccess: () => {
      toast.success("File stored as a source");
      void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const sources = detail.data?.sources ?? [];
  return (
    <Region query={detail} label="brief">
      <h1>Brief</h1>
      <p className="mt-1 max-w-[72ch] text-sm text-muted-foreground">A brief is stored as a source. It is not proof.</p>
      <Textarea className="mt-4 max-w-[72ch]" aria-label="Brief text" value={text} onChange={(event) => setText(event.target.value)} placeholder="Paste a brief" />
      <div className="mt-3 flex flex-wrap gap-2">
        <Button disabled={!text.trim() || paste.isPending} onClick={() => paste.mutate()}>
          Import brief
        </Button>
        <label className="inline-flex h-8 cursor-pointer items-center rounded-md border border-dashed border-input px-3 text-sm">
          Drop or choose a file
          <input
            className="sr-only"
            type="file"
            accept=".md,.txt,.docx,.pdf"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) {
                upload.mutate(file);
              }
            }}
          />
        </label>
        <Button variant="outline" asChild>
          <Link to={`/p/${projectId}/inputs`}>Review sources and assumptions</Link>
        </Button>
      </div>
      {sources.length === 0 ? (
        <div className="mt-6">
          <EmptyState title="No brief yet" body="Paste one or drop a file. It is stored as a source, not as proof." />
        </div>
      ) : (
        <div className="mt-6 max-w-[72ch] space-y-4">
          {sources.map((source) => (
            <article key={source.id}>
              <h2 className="text-section font-semibold">{source.title}</h2>
              <p className="font-mono text-xs text-muted-foreground">{shortHash(source.content_hash)} · {source.access_status}</p>
              <p className="mt-2 text-sm whitespace-pre-wrap">{source.excerpt}</p>
            </article>
          ))}
        </div>
      )}
    </Region>
  );
}

export function InputsPage() {
  const { projectId = "" } = useParams();
  const detail = useDetail(projectId);
  const assumptions = detail.data?.assumptions ?? [];
  const sources = detail.data?.sources ?? [];
  return (
    <Region query={detail} label="inputs">
      <h1>Sources and assumptions</h1>
      {detail.data && <RunStart key={projectId} projectId={projectId} fixture={detail.data.project.fictional}/>}
      <h2 className="mt-6 text-section font-semibold">Sources</h2>
      {sources.length === 0 ? (
        <EmptyState title="No sources" body="Import the brief or add a document." />
      ) : (
        <table className="mt-2 w-full text-sm">
          <caption className="sr-only">Sources</caption>
          <thead>
            <tr className="micro text-left">
              <th>Title</th>
              <th>Access</th>
              <th>Retrieved</th>
              <th>Hash</th>
            </tr>
          </thead>
          <tbody>
            {sources.map((source) => (
              <tr key={source.id} className="h-11 border-t border-border">
                <td>{source.title}</td>
                <td>{source.access_status}</td>
                <td>Unknown</td>
                <td className="font-mono text-xs">{shortHash(source.content_hash)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <h2 className="mt-6 text-section font-semibold">Assumptions</h2>
      {assumptions.length === 0 ? (
        <EmptyState title="No assumptions" body="Add the first set to calculate project scenarios." />
      ) : (
        <table className="mt-2 w-full text-sm">
          <caption className="sr-only">Assumptions</caption>
          <thead>
            <tr className="micro text-left">
              <th>Version</th>
              <th>Definition</th>
              <th>Owner</th>
              <th>Bill</th>
              <th>Calculation</th>
              <th>Data</th>
            </tr>
          </thead>
          <tbody>
            {assumptions.map((item) => (
              <tr key={item.id} className="h-11 border-t border-border">
                <td>{item.version}</td>
                <td>{item.definition}</td>
                <td>{item.owner}</td>
                <td className="tabular">{String(item.customer.total_energy_bill_gbp ?? "Unknown")}</td>
                <td>{item.calculation_validation?.status === "correction_required" ? <><p>{item.calculation_validation.reason}</p><Link className="underline" to={`/p/${projectId}/scenarios?assumption=${encodeURIComponent(item.id)}`}>Correct version {item.version}</Link></> : "Ready"}</td>
                <td>{item.demo_label || "User"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <Link className="mt-3 inline-block text-sm underline" to={`/p/${projectId}/scenarios`}>{assumptions.length ? "Manage assumption versions" : "Enter finance assumptions"}</Link>
    </Region>
  );
}

export function RunsPage() {
  const { projectId = "", runId } = useParams();
  const runs = useRuns(projectId);
  const requestedId = runId || runs.data?.runs[0]?.id;
  const details = useQuery({
    queryKey: ["run", requestedId], enabled: Boolean(requestedId),
    queryFn: () => api<Run>("/api/runs/" + encodeURIComponent(requestedId!)),
  });
  const selected = details.data?.project_id === projectId ? details.data : undefined;
  return (
    <Region query={runs} label="runs">
      <h1>Runs</h1>
      {(runs.data?.runs.length ?? 0) === 0 ? (
        <div className="mt-4">
          <EmptyState title="No run yet" body="A fixture run uses local calculations only. It does not call a model." />
        </div>
      ) : (
        <div className="mt-4 grid min-w-0 gap-6 xl:grid-cols-[minmax(0,1fr)_280px]">
          <div className="min-w-0 overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="sr-only">Runs and tasks</caption>
              <thead>
                <tr className="micro text-left">
                  <th>Run or task</th>
                  <th>Mode</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {runs.data?.runs.map((run) => (
                  <tr key={run.id} className="h-11 border-t border-border">
                    <td>
                      <Link to={`/p/${projectId}/runs/${run.id}`}>{run.title || run.id}</Link>
                    </td>
                    <td>{run.mode}</td>
                    <td>
                      <StatusText value={run.status} />
                    </td>
                  </tr>
                ))}
                {selected?.tasks.map((task) => (
                  <tr key={task.id} className="h-11 border-t border-border">
                    <td className="pl-6">
                      {(["waiting_native", "dispatch_unknown"].includes(task.status) && ["assisted","native_webhook"].includes(selected.mode)) ? (
                        <Link to={`/p/${projectId}/runs/${selected.id}/tasks/${task.id}/handoff`}>{task.skill}</Link>
                      ) : (
                        task.skill
                      )}
                    </td>
                    <td>{task.role}</td>
                    <td>
                      <StatusText value={task.status} />
                      {["succeeded", "partial", "failed"].includes(task.status) && <TaskOutput task={task} />}
                      <RetryTask task={task} run={selected}/>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {selected && (
            <dl className="space-y-2 text-sm">
              <div>
                <dt className="micro">Run mode</dt>
                <dd>{selected.mode}</dd>
              </div>
              <div>
                <dt className="micro">Created</dt>
                <dd>{london(selected.created_at)}</dd>
              </div>
              <div>
                <dt className="micro">Cost</dt>
                <dd><RunCost run={selected}/></dd>
              </div>
            </dl>
          )}
        </div>
      )}
      {details.isError && <ErrorAlert error={details.error}/>}
      {details.data && !selected && <p role="alert">This run belongs to a different project.</p>}
      {selected && <RunDetails key={selected.id} run={selected} />}
    </Region>
  );
}

export function HandoffPage() {
  const { projectId = "", runId = "", taskId = "" } = useParams();
  const [outcome, setOutcome] = useState<string>("");
  const [fileName, setFileName] = useState("");
  const [decision, setDecision] = useState("");
  const queries = useQueryClient();
  const detail = useQuery({queryKey:["run",runId],queryFn:()=>api<Run>("/api/runs/"+encodeURIComponent(runId))});
  const capabilities = useQuery({queryKey:["capabilities"], queryFn:()=>api<Capabilities>("/api/capabilities")});
  const current = detail.data?.project_id === projectId ? detail.data.tasks.find(t=>t.id===taskId) : undefined;
  const routine = detail.data?.mode === "native_webhook";
  const canDispatch = Boolean(current?.can_dispatch && routine && capabilities.data?.modes.webhook?.enabled);
  const submit = useMutation({
    mutationFn:()=>api<{dispatch_state:string}>("/api/tasks/"+encodeURIComponent(taskId)+"/dispatch",{method:"POST"}),
    onSuccess:result=>{ setOutcome(result.dispatch_state==="started" ? "The routine acknowledged the task. Import its result when available." : "Dispatch state: " + result.dispatch_state); },
    onSettled:()=>{void queries.invalidateQueries({queryKey:["run",runId]});},
  });
  async function download() {
    const response = await fetch(`/api/tasks/${taskId}/export`, { credentials: "include" });
    if (!response.ok) {
      toast.error("The bundle was not exported.");
      return;
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${taskId}.zip`;
    link.click();
    URL.revokeObjectURL(url);
  }
  async function importFile(file: File) {
    setFileName(file.name);
    const bytes = await file.arrayBuffer();
    if (file.name.endsWith(".json")) {
      const text = new TextDecoder().decode(bytes);
      const parsed = JSON.parse(text) as Record<string, string>;
      for (const key of ["schema_version", "task_id", "project_id", "run_id"]) {
        if (!(key in parsed)) {
          setOutcome(`Rejected before upload: missing ${key}.`);
          return;
        }
      }
    }
    const suffix = current?.stage === "independent_review" && decision ? "?review_decision=" + encodeURIComponent(decision) : "";
    const response = await fetch(`/api/tasks/${taskId}/results` + suffix, {
      method: "POST",
      credentials: "include",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: bytes,
    });
    const body = (await response.json().catch(() => ({}))) as { status?: string; message?: string; error_code?: string };
    if (!response.ok) {
      setOutcome(`${body.error_code || "error"}: ${body.message || "Import failed."}`);
      return;
    }
    void queries.invalidateQueries({queryKey:["run",runId]});
    void queries.invalidateQueries({queryKey:["history"]});
    setOutcome(body.status === "duplicate" ? "Already imported. Nothing changed." : body.status || "accepted");
  }
  if (detail.isPending) return <LoadingRows label="handoff" />;
  if (detail.isError) return <ErrorAlert error={detail.error} />;
  if (!current) return <p role="alert">This task is unavailable in this project and run.</p>;
  return (
    <div className="max-w-[72ch] space-y-6">
      <h1>Grok handoff</h1>
      <p className="text-sm text-muted-foreground">{routine ? "Native routine dispatch and result receipt are recorded separately." : "Export the task to Grok and return the completed result to this project."}</p>
      {routine && <section className="space-y-2"><h2 className="text-section font-semibold">Routine dispatch</h2><p>Current state: {current.dispatch_state.replaceAll("_"," ")}</p>{canDispatch && <Button disabled={submit.isPending} onClick={()=>submit.mutate()}>Dispatch to Grok routine</Button>}{submit.isError && <ErrorAlert error={submit.error}/>}</section>}
      <section>
        <h2 className="text-section font-semibold">1. Export the task bundle</h2>
        <p className="mt-1 font-mono text-xs">Task {taskId}</p>
        <Button className="mt-3" disabled={routine || current.status !== "waiting_native"} onClick={() => void download()}>
          Download bundle (.zip)
        </Button>
      </section>
      <section>
        <h2 className="text-section font-semibold">2. Run it in Grok</h2>
        <p className="mt-1 text-sm">Waiting for a result. VentureLab cannot see remote progress in manual mode.</p>
      </section>
      <section>
        <h2 className="text-section font-semibold">3. Import the result</h2>
        {current.stage === "independent_review" && <label className="block text-sm">Your review decision<select className="ml-2 rounded border bg-background p-1" value={decision} onChange={e=>setDecision(e.target.value)}><option value="">Select a decision</option><option value="accept">Accept</option><option value="repair">Request repair</option></select></label>}
        <label className="mt-3 inline-flex h-10 cursor-pointer items-center rounded-md border border-dashed border-input px-3 text-sm">
          Choose result JSON or ZIP
          <input
            className="sr-only"
            aria-label="Import Grok result"
            type="file"
            accept=".json,.zip"
            disabled={current.stage === "independent_review" && !decision || routine && !["started","dispatch_unknown"].includes(current.dispatch_state)}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) {
                void importFile(file).catch(() => setOutcome("Could not read or import this result."));
              }
            }}
          />
        </label>
        {fileName && <p className="mt-2 text-sm">{fileName}</p>}
        {outcome && (
          <Alert className="mt-3">
            <AlertTitle>Import</AlertTitle>
            <AlertDescription>{outcome}</AlertDescription>
          </Alert>
        )}
        <p className="mt-3 text-sm">
          <Link to={`/p/${projectId}/runs/${runId}`}>Back to the run</Link>
        </p>
      </section>
    </div>
  );
}

export function EvidencePage() {
  const { projectId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const claimId = params.get("claim");
  const sourceId = params.get("source");
  const store = params.get("store");
  const version = params.has("version")
    ? Number(params.get("version"))
    : undefined;
  const validVersion =
    version === undefined || (Number.isSafeInteger(version) && version > 0);
  const base = "/api/projects/" + encodeURIComponent(projectId);
  const claimRecords = useQuery({
    queryKey: ["project", projectId, "claims", claimId, store, version],
    enabled: !sourceId,
    gcTime: 0,
    refetchOnMount: "always",
    queryFn: () => api<{ claims: Claim[] }>(base + "/claims"),
  });
  const legacySources = useQuery({
    queryKey: ["project", projectId, "legacy-sources", sourceId],
    enabled: !!sourceId && store === "legacy",
    gcTime: 0,
    refetchOnMount: "always",
    queryFn: () => api<{ sources: Source[] }>(base + "/sources"),
  });
  const claims = !claimRecords.isFetching
    ? (claimRecords.data?.claims ?? [])
    : [];
  const selected = claimId
    ? claims.find(
        (item) =>
          item.id === claimId &&
          (!store || (item.store ?? "workbench") === store) &&
          (version === undefined || (item.version ?? 1) === version),
      )
    : claims[0];
  const openSource = (id: string, revision: number) =>
    setParams({
      source: id,
      store: "canonical",
      version: String(revision),
    });
  if (sourceId) {
    const legacy =
      !legacySources.isFetching &&
      legacySources.data?.sources.find(
        (item) =>
          item.id === sourceId && item.canonical_store !== "project_evidence",
      );
    return (
      <section>
        <Link
          className="text-sm underline"
          to={`/p/${encodeURIComponent(projectId)}/evidence`}
        >
          Evidence library
        </Link>
        <h1>Source inspector</h1>
        {!validVersion ? (
          <p role="status">The selected source revision is unavailable.</p>
        ) : store === "legacy" ? (
          <Region query={legacySources} label="source">
            {legacy && (version === undefined || version === 1) ? (
              <section className="mt-4 space-y-2">
                <h2>{legacy.title}</h2>
                <p>Legacy source · v1</p>
                <p>{legacy.excerpt || "No excerpt is available."}</p>
              </section>
            ) : (
              <p role="status">The selected source is unavailable.</p>
            )}
          </Region>
        ) : (
          <SourceReader
            key={params.toString()}
            projectId={projectId}
            initialSource={sourceId}
            initialVersion={version}
            initialLocator={params.get("locator") ?? ""}
            onSelect={openSource}
          />
        )}
      </section>
    );
  }
  const inspector = selected && (
    <div className="space-y-3 text-sm">
      <p className="text-[15px] leading-6 font-medium">{selected.assertion}</p>
      <p className="micro">PROVENANCE</p>
      <p>{selected.provenance_kind}</p>
      <p className="micro">SUPPORT</p>
      <p>
        <StatusText value={selected.support_status} />
      </p>
      {selected.fictional && (
        <p>This cannot be marked as supported research.</p>
      )}
      <p>
        Scope: {selected.scope || "Unknown"}. Units:{" "}
        {selected.units || "Unknown"}.
      </p>
      <p>{selected.caveats || "No caveats stored."}</p>
      {selected.citations?.map((ref) => (
        <Link
          key={JSON.stringify(ref)}
          className="block underline"
          to={{
            search: new URLSearchParams({
              source: ref.source_id,
              version: String(ref.version),
              store: "canonical",
              locator: ref.locator,
            }).toString(),
          }}
        >
          {ref.source_id} · v{ref.version} · {ref.locator}
        </Link>
      ))}
      <p className="text-muted-foreground">
        Published Unknown. Retrieved Unknown.
      </p>
    </div>
  );
  return (
    <Region query={claimRecords} label="evidence">
      <h1>Evidence</h1>
      {claimId && !selected && !claimRecords.isFetching && (
        <p role="status">The selected claim is unavailable.</p>
      )}
      {claims.length === 0 ? (
        <div className="mt-4">
          <EmptyState
            title="No claims"
            body="They appear after a run or an imported result. Support stays unreviewed until a source is checked."
          />
        </div>
      ) : (
        <div className="mt-4 grid min-w-0 gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
          <div className="min-w-0 overflow-x-auto">
            <table className="as-list w-full text-sm">
              <caption className="sr-only">Claims</caption>
              <thead>
                <tr className="text-left">
                  <th>Claim</th>
                  <th className="micro">PROVENANCE</th>
                  <th className="micro">SUPPORT</th>
                </tr>
              </thead>
              <tbody>
                {claims.map((claim) => (
                  <tr
                    key={JSON.stringify([claim.store, claim.id, claim.version])}
                    className={`h-11 border-t border-border ${claim === selected ? "bg-accent" : ""}`}
                  >
                    <td data-label="Claim">
                      <button
                        className="text-left"
                        onClick={() =>
                          setParams({
                            claim: claim.id,
                            store: claim.store ?? "workbench",
                            version: String(claim.version ?? 1),
                          })
                        }
                      >
                        {claim.assertion}
                      </button>
                    </td>
                    <td data-label="Provenance">{claim.provenance_kind}</td>
                    <td data-label="Support">
                      <StatusText value={claim.support_status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <aside
            aria-label="Claim inspector"
            className="order-first min-w-0 border-b border-border pb-4 xl:order-none xl:border-b-0 xl:border-l xl:pl-6"
          >
            {inspector}
          </aside>
        </div>
      )}
      <SourceReader
        key={projectId}
        projectId={projectId}
        claimId={selected?.store === "research" ? undefined : selected?.id}
      />
      <SkillAdvice projectId={projectId} />
    </Region>
  );
}

type StoredModel = {
  customer: {
    first_year_roi: string | null;
    simple_payback_months: string | null;
    payback_status: string;
    gross_annual_saving_gbp: string;
  };
  vendor: {
    operating_result_gbp: string;
    operating_cash_movement_gbp: string;
    closing_cash_gbp: string;
    earned_subscription_revenue_gbp: string;
    subscription_receipts_gbp: string;
  };
  cash_increased_while_loss: boolean;
  scenarios: { name: string; gross_annual_saving_gbp: string; payback_status: string; simple_payback_months: string | null }[];
};

export function ScenariosPage() {
  const { projectId = "" } = useParams();
  const detail = useDetail(projectId);
  const queryClient = useQueryClient();
  const [filters, setFilters] = useSearchParams();
  const versions = detail.data?.assumptions ?? [];
  const latest = versions[versions.length - 1];
  const selected = versions.find(item => item.id === filters.get("assumption")) ?? latest;
  const correction = selected?.calculation_validation?.status === "correction_required";
  const selectVersion = (id: string) => setFilters({assumption:id}, {replace:true});
  const storedArtifact = detail.data?.artifacts.filter(item => item.kind === "model_results" && item.assumption_version_id === selected?.id).sort((a,b) => (b.created_at || "").localeCompare(a.created_at || ""))[0];
  const stored = useQuery({
    queryKey: ["model", storedArtifact?.id],
    enabled: Boolean(storedArtifact),
    queryFn: () => api<StoredModel>(storedArtifact!.download_path),
  });
  const calculate = useMutation({
    mutationFn: (id: string) => api<{ model: StoredModel }>(`/api/projects/${projectId}/finance/calculate`, { method: "POST", body: JSON.stringify({assumption_version_id:id}) }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["project", projectId] }),
    onError: (error: Error) => toast.error(error.message),
  });
  const model = (calculate.variables === selected?.id ? calculate.data?.model : undefined) ?? stored.data;
  return (
    <Region query={detail} label="scenarios">
      <div className="flex items-center justify-between gap-3">
        <h1>Scenarios</h1>
        <Button onClick={() => selected && calculate.mutate(selected.id)} disabled={!selected || correction || calculate.isPending}>
          Recalculate
        </Button>
      </div>
      {versions.length > 0 && <label className="mt-3 flex flex-wrap items-center gap-2 text-sm">Assumption version<select className="rounded border border-input bg-background p-1.5" value={selected?.id} onChange={event=>selectVersion(event.target.value)}>{versions.map(item=><option key={item.id} value={item.id}>Version {item.version} · {item.definition}</option>)}</select></label>}
      {storedArtifact?.freshness === "stale" && <p className="mt-2 text-sm">Historical result. Its inputs have been superseded.</p>}
      {correction && <p role="alert" className="mt-2"><strong>Correction required for version {selected.version}. </strong>{selected.calculation_validation?.reason}</p>}
      {detail.data && <AssumptionEditor key={selected?.id ?? projectId} previous={selected} latestVersion={latest?.revision_ref?.version ?? latest?.version ?? 0} fixture={detail.data.project.fictional} projectId={projectId} onSaved={selectVersion}/>}
      {(detail.data?.project.fictional || selected?.customer.fictional === true || selected?.vendor.fictional === true) && (
        <p className="mt-2 text-sm">Fictional calculation based on the selected assumptions. Savings are conditional estimates.</p>
      )}
      {!model ? (
        <div className="mt-4">
          {stored.isLoading ? (
            <LoadingRows label="Loading the stored model" />
          ) : (
            <EmptyState title="No calculation yet" body="Choose a scenario. The server recalculates and stores the result." />
          )}
        </div>
      ) : (
        <div className="mt-4 space-y-4">
          <dl className="grid gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-2" data-testid="stored-finance">
            <div className="bg-card px-3 py-3">
              <dt className="micro">First-year ROI</dt>
              <dd className="tabular">{model.customer.first_year_roi == null ? "Unavailable" : new Intl.NumberFormat("en-GB", {style:"percent",maximumFractionDigits:2}).format(Number(model.customer.first_year_roi))}</dd>
            </div>
            <div className="bg-card px-3 py-3">
              <dt className="micro">Payback months</dt>
              <dd className="tabular">{model.customer.simple_payback_months == null ? model.customer.payback_status : new Intl.NumberFormat("en-GB", {maximumFractionDigits:2}).format(Number(model.customer.simple_payback_months))}</dd>
            </div>
            <div className="bg-card px-3 py-3">
              <dt className="micro">Operating result</dt>
              <dd className="tabular">{gbp(model.vendor.operating_result_gbp)}</dd>
            </div>
            <div className="bg-card px-3 py-3">
              <dt className="micro">Operating cash movement</dt>
              <dd className="tabular">{gbp(model.vendor.operating_cash_movement_gbp)}</dd>
            </div>
          </dl>
          {model.cash_increased_while_loss && (
            <p>
              Cash increased while the operating result is a loss. Earned subscription {gbp(model.vendor.earned_subscription_revenue_gbp)} is not the same as receipts {gbp(model.vendor.subscription_receipts_gbp)}.
            </p>
          )}
          <ReactECharts
            option={{
              animation: false,
              aria: { enabled: true },
              xAxis: { type: "category", data: model.scenarios.map((row) => row.name) },
              yAxis: { type: "value", name: "GBP" },
              series: [{ type: "bar", data: model.scenarios.map((row) => Number(row.gross_annual_saving_gbp)) }],
            }}
            style={{ height: 220 }}
          />
          <table className="w-full text-sm">
            <caption className="sr-only">Scenario figures</caption>
            <thead>
              <tr className="micro text-left">
                <th>Scenario</th>
                <th>Gross saving</th>
                <th>Payback</th>
              </tr>
            </thead>
            <tbody>
              {model.scenarios.map((row) => (
                <tr key={row.name} className="h-11 border-t border-border">
                  <td>{row.name}</td>
                  <td className="tabular">{gbp(row.gross_annual_saving_gbp)}</td>
                  <td>
                    <StatusText value={row.payback_status} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Region>
  );
}

export function ReviewPage() {
  const { projectId = "" } = useParams();
  const detail = useDetail(projectId);
  const findings = detail.data?.findings ?? [];
  return (
    <Region query={detail} label="review">
      <h1>Review</h1>
      {findings.length === 0 ? (
        <div className="mt-4">
          <EmptyState title="No findings" body="A fixture calculation is not a commercial recommendation." />
        </div>
      ) : (
        <table className="mt-4 w-full text-sm">
          <caption className="sr-only">Findings</caption>
          <thead>
            <tr className="micro text-left">
              <th>Severity</th>
              <th>Status</th>
              <th>Explanation</th>
            </tr>
          </thead>
          <tbody>
            {findings.map((finding) => (
              <tr key={finding.id} className="h-11 border-t border-border">
                <td>{finding.severity}</td>
                <td>
                  <StatusText value={finding.status} />
                </td>
                <td>{finding.explanation}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Region>
  );
}

export function DownloadsPage() {
  const { projectId = "" } = useParams();
  const detail = useDetail(projectId);
  const artifacts = detail.data?.artifacts ?? [];
  return (
    <Region query={detail} label="downloads">
      <h1>Downloads</h1>
      {artifacts.length === 0 ? (
        <div className="mt-4">
          <EmptyState title="Nothing to download yet" body="Generate deliverables from Scenarios." />
        </div>
      ) : (
        <table className="as-list mt-4 w-full text-sm">
          <caption className="sr-only">Downloads</caption>
          <thead>
            <tr className="micro text-left">
              <th>File</th>
              <th>Freshness</th>
              <th>Formula</th>
              <th>Recalculation</th>
              <th>Checksum</th>
            </tr>
          </thead>
          <tbody>
            {artifacts.map((artifact) => (
              <tr key={artifact.id} className="h-11 border-t border-border">
                <td data-label="File">
                  <a href={artifact.download_path}>{artifact.filename}</a>
                  {artifact.provenance_warning && <p className="my-1 text-sm"><strong>Historical file. </strong>{artifact.provenance_warning}</p>}
                  {artifact.pdf_path && <a className="block text-xs underline" href={artifact.pdf_path} target="_blank" rel="noreferrer" aria-label={"Open PDF preview of " + artifact.filename}>Open PDF preview</a>}
                </td>
                <td data-label="Freshness">
                  <StatusText value={artifact.freshness} />
                </td>
                <td data-label="Formula">
                  <StatusText value={artifact.formula_inspection_status} />
                </td>
                <td data-label="Recalculation">
                  <StatusText value={artifact.recalculation_status} />
                </td>
                <td className="font-mono text-xs" data-label="Checksum">{shortHash(artifact.content_hash)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Region>
  );
}

type HistoryRun = Run & { project_id?: string; assumption_version_id?: string | null };

function differingFields(left: Record<string, unknown> = {}, right: Record<string, unknown> = {}) {
  const keys = new Set([...Object.keys(left), ...Object.keys(right)]);
  return [...keys]
    .filter((key) => String(left[key] ?? "") !== String(right[key] ?? ""))
    .map((key) => ({ key, left: String(left[key] ?? "Unknown"), right: String(right[key] ?? "Unknown") }));
}

export function HistoryPage() {
  const history = useQuery({
    queryKey: ["history"],
    queryFn: () => api<{ runs: HistoryRun[] }>("/api/history"),
  });
  const [picked, setPicked] = useState<string[]>([]);
  const runs = history.data?.runs ?? [];
  const chosen = picked.map(id => runs.find(run => run.id === id)).filter((run): run is HistoryRun => Boolean(run));
  const sameProject = chosen.length === 2 && chosen[0].project_id && chosen[0].project_id === chosen[1].project_id;
  const compared = useQuery({
    queryKey: ["project", chosen[0]?.project_id, "compare"],
    enabled: Boolean(sameProject),
    queryFn: () => api<Detail>(`/api/projects/${chosen[0].project_id}`),
  });
  const leftAssumption = compared.data?.assumptions.find((item) => item.id === chosen[0]?.assumption_version_id);
  const rightAssumption = compared.data?.assumptions.find((item) => item.id === chosen[1]?.assumption_version_id);
  const assumptionDiffs = [
    ...differingFields(leftAssumption?.customer, rightAssumption?.customer).map((row) => ({ ...row, group: "customer" })),
    ...differingFields(leftAssumption?.vendor, rightAssumption?.vendor).map((row) => ({ ...row, group: "vendor" })),
  ];
  return (
    <Region query={history} label="history">
      <h1>History</h1>
      {runs.length === 0 ? (
        <div className="mt-4">
          <EmptyState title="No history" body="Runs and decisions are stored locally and survive a restart." />
        </div>
      ) : (
        <table className="mt-4 w-full text-sm">
          <caption className="sr-only">History</caption>
          <thead>
            <tr className="micro text-left">
              <th>Compare</th>
              <th>Run</th>
              <th>Mode</th>
              <th>Status</th>
              <th>When</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => (
              <tr key={run.id} className="h-11 border-t border-border">
                <td>
                  <input
                    aria-label={`Compare ${run.title || run.id}`}
                    type="checkbox"
                    checked={picked.includes(run.id)}
                    onChange={() =>
                      setPicked((current) =>
                        current.includes(run.id) ? current.filter((id) => id !== run.id) : [...current, run.id].slice(-2),
                      )
                    }
                  />
                </td>
                <td>{run.project_id ? <Link to={`/p/${run.project_id}/runs/${run.id}`}>{run.title || run.id}</Link> : run.title || run.id}</td>
                <td>{run.mode}</td>
                <td>
                  <StatusText value={run.status} />
                </td>
                <td>{london(run.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {chosen.length === 2 && (
        <div className="mt-4 rounded-lg border border-border p-4 text-sm">
          <h2 className="text-section font-semibold">Compare</h2>
          <p className="mt-2">
            {chosen[0].title || chosen[0].id} ({chosen[0].mode}, {chosen[0].status}) and {chosen[1].title || chosen[1].id} ({chosen[1].mode}, {chosen[1].status}).
          </p>
          <CompareRunInputs first={chosen[0]} second={chosen[1]} />
          {sameProject && (chosen[0].runtime !== "workflow-v1" || chosen[1].runtime !== "workflow-v1") && compared.isSuccess && leftAssumption && rightAssumption && (assumptionDiffs.length === 0 ? (
            <p className="mt-2 text-muted-foreground">No differing assumption fields were stored for this pair.</p>
          ) : (
            <table className="mt-3 w-full">
              <caption className="sr-only">Assumption differences</caption>
              <thead>
                <tr className="micro text-left">
                  <th>Field</th>
                  <th>First</th>
                  <th>Second</th>
                </tr>
              </thead>
              <tbody>
                {assumptionDiffs.map((row) => (
                  <tr key={`${row.group}-${row.key}`} className="border-t border-border">
                    <td>{row.group}.{row.key}</td>
                    <td className="tabular">{row.left}</td>
                    <td className="tabular">{row.right}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ))}
        </div>
      )}
    </Region>
  );
}

export function SettingsPage() {
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: () => api<import("@/api/client").Capabilities>("/api/capabilities") });
  return (
    <Region query={capabilities} label="settings">
      <h1>Settings</h1>
      <p className="mt-2 max-w-[72ch] text-sm text-muted-foreground">Secrets stay on the server. This page shows names and whether a connection is enabled.</p>
      <h2 className="mt-6 text-section font-semibold">Execution</h2>
      <p className="text-sm">Header mode is the install default: {capabilities.data?.execution_mode}.</p>
      <table className="mt-2 w-full text-sm">
        <caption className="sr-only">Modes</caption>
        <tbody>
          {Object.entries(capabilities.data?.modes ?? {}).map(([name, mode]) => (
            <tr key={name} className="h-11 border-t border-border">
              <td>{name}</td>
              <td>{mode.enabled ? "Enabled" : "Disabled"}</td>
              <td className="text-muted-foreground">{mode.reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h2 className="mt-6 text-section font-semibold">Connections</h2>
      <p className="text-sm">{capabilities.data?.native_usage.statement}</p>
      <table className="mt-2 w-full text-sm">
        <caption className="sr-only">Research adapters</caption>
        <tbody>
          {(capabilities.data?.research_adapters ?? []).map((adapter) => (
            <tr key={adapter.id} className="h-11 border-t border-border">
              <td>{adapter.title}</td>
              <td>{adapter.enabled ? "Enabled" : "Release 2 · off"}</td>
              <td className="text-muted-foreground">{adapter.failure_reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Region>
  );
}
