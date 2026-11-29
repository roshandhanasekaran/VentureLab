import {
  api,
  gbp,
  type Artifact,
  type Capabilities,
  type Claim,
  type Finding,
  type Project,
  type Run,
  type Source,
} from "@/api/client";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import * as echarts from "echarts";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";

type Detail = {
  project: Project;
  sources: Source[];
  claims: Claim[];
  assumptions: {
    id: string;
    version: number;
    definition: string;
    customer: Record<string, string>;
    vendor: Record<string, string | number | boolean>;
    data_class: string;
    demo_label: string | null;
  }[];
  findings: Finding[];
  artifacts: Artifact[];
};

export function useDetail(projectId?: string) {
  return useQuery({
    queryKey: ["project", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<Detail>(`/api/projects/${projectId}`),
  });
}

function Empty({ title, body }: { title: string; body: string }) {
  return (
    <Alert>
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>{body}</AlertDescription>
    </Alert>
  );
}

export function Overview({ projectId }: { projectId?: string }) {
  const detail = useDetail(projectId);
  if (!projectId) {
    return (
      <Empty
        title="No project yet"
        body="Create a project or load the fictional Predictive Building Controls case. Nothing on that case is observed research."
      />
    );
  }
  if (!detail.data) {
    return <p>Loading project…</p>;
  }
  const { project, claims, findings, artifacts } = detail.data;
  const openFindings = findings.filter((item) => item.status !== "resolved").length;
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">{project.name}</h1>
        <p className="text-muted-foreground">{project.objective || "No objective recorded."}</p>
      </div>
      {project.data_class === "fixture" && (
        <Alert>
          <AlertTitle>DEMO / FIXTURE</AlertTitle>
          <AlertDescription>
            These figures are fictional test inputs. They are not customer interviews, market statistics, or a measured energy saving.
          </AlertDescription>
        </Alert>
      )}
      <div className="grid gap-3 sm:grid-cols-3">
        <Tile label="Claims" value={String(claims.length)} to="/evidence" />
        <Tile label="Open findings" value={String(openFindings)} to="/review" />
        <Tile label="Artifacts" value={String(artifacts.length)} to="/deliverables" />
      </div>
    </div>
  );
}

function Tile({ label, value, to }: { label: string; value: string; to: string }) {
  return (
    <Link to={to}>
      <Card>
        <CardHeader>
          <CardTitle className="text-sm text-muted-foreground">{label}</CardTitle>
        </CardHeader>
        <CardContent className="tabular text-3xl">{value}</CardContent>
      </Card>
    </Link>
  );
}

export function ProjectsPage({ onProject }: { onProject: (id: string) => void }) {
  const queryClient = useQueryClient();
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => api<{ projects: Project[] }>("/api/projects") });
  const [name, setName] = useState("");
  const [objective, setObjective] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const create = useMutation({
    mutationFn: () =>
      api<Project>("/api/projects", {
        method: "POST",
        body: JSON.stringify({ name, objective, geography: "United Kingdom" }),
      }),
    onSuccess: (project) => {
      toast.success("Project created");
      setName("");
      setObjective("");
      setCreateOpen(false);
      onProject(project.id);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const seed = useMutation({
    mutationFn: () => api<{ project_id: string }>("/api/demo/seed", { method: "POST" }),
    onSuccess: (result) => {
      toast.success("Fictional case loaded");
      onProject(result.project_id);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
  });
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-semibold">Projects</h1>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => seed.mutate()}>
            Load fictional case
          </Button>
          <Dialog open={createOpen} onOpenChange={setCreateOpen}>
            <DialogTrigger asChild>
              <Button>Create project</Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Create project</DialogTitle>
              </DialogHeader>
              <div className="space-y-3">
                <Input aria-label="Project name" value={name} onChange={(event) => setName(event.target.value)} placeholder="Name" />
                <Textarea aria-label="Objective" value={objective} onChange={(event) => setObjective(event.target.value)} placeholder="Objective" />
              </div>
              <DialogFooter>
                <Button disabled={!name.trim() || create.isPending} onClick={() => create.mutate()}>
                  Save
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
        </div>
      </div>
      <div className="grid gap-3">
        {(projects.data?.projects ?? []).map((project) => (
          <button key={project.id} className="rounded-lg border bg-card p-4 text-left" onClick={() => onProject(project.id)}>
            <p className="font-medium">{project.name}</p>
            <p className="text-sm text-muted-foreground">
              {project.geography || "Geography not set"} · {project.data_class === "fixture" ? "DEMO / FIXTURE" : "Local project"}
            </p>
          </button>
        ))}
        {projects.data && projects.data.projects.length === 0 && (
          <Empty title="No projects" body="Create one, or load the labelled fictional demonstration." />
        )}
      </div>
    </div>
  );
}

export function Workspace({ projectId }: { projectId?: string }) {
  const detail = useDetail(projectId);
  const queryClient = useQueryClient();
  const [text, setText] = useState("");
  const save = useMutation({
    mutationFn: () =>
      api(`/api/projects/${projectId}/documents/text`, {
        method: "POST",
        body: JSON.stringify({ filename: "brief.md", text }),
      }),
    onSuccess: () => {
      toast.success("Brief imported");
      setText("");
      void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  if (!detail.data) {
    return <Empty title="Select a project" body="The brief, documents and requirements for the selected project appear here." />;
  }
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Project workspace</h1>
      <Card>
        <CardHeader>
          <CardTitle>Import a brief</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <Textarea aria-label="Brief text" value={text} onChange={(event) => setText(event.target.value)} placeholder="Paste a brief. It is stored as a source, not as proof." />
          <Button disabled={!text.trim()} onClick={() => save.mutate()}>
            Import brief
          </Button>
        </CardContent>
      </Card>
      {detail.data.sources.map((source) => (
        <Card key={source.id}>
          <CardHeader>
            <CardTitle className="text-base">{source.title}</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-sm whitespace-pre-wrap text-muted-foreground">{source.excerpt}</p>
            <p className="mt-2 text-xs">Access: {source.access_status}. Hash {source.content_hash.slice(0, 12)}.</p>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

export function Runs({ projectId }: { projectId?: string }) {
  const queryClient = useQueryClient();
  const history = useQuery({
    queryKey: ["history", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<{ runs: Run[] }>(`/api/history?project_id=${projectId}`),
  });
  const run = useMutation({
    mutationFn: () =>
      api<Run>(`/api/projects/${projectId}/runs`, {
        method: "POST",
        body: JSON.stringify({ mode: "fixture", workflow: "example", title: "Deterministic example" }),
      }),
    onSuccess: async () => {
      await api("/api/worker/tick", { method: "POST" });
      toast.success("Fixture run admitted. Market evidence is still waiting for a handoff.");
      void queryClient.invalidateQueries({ queryKey: ["history", projectId] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const latest = history.data?.runs[0];
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Run workspace</h1>
        <Button disabled={!projectId || run.isPending} onClick={() => run.mutate()}>
          Run deterministic example
        </Button>
      </div>
      {!latest && <Empty title="No run yet" body="A fixture run uses local calculations only. It does not call a model." />}
      {latest && (
        <Card>
          <CardHeader>
            <CardTitle>
              {latest.title} · {latest.status}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm text-muted-foreground">{latest.summary || latest.mode}</p>
            {latest.data_class === "fixture" && <p className="text-sm">DEMO / FIXTURE. This run is not supported research.</p>}
            <ul className="space-y-2">
              {latest.tasks.map((task) => (
                <li key={task.id} className="flex flex-wrap items-center justify-between gap-2 rounded-md border p-3">
                  <div>
                    <p className="font-medium">{task.skill}</p>
                    <p className="text-sm text-muted-foreground">{task.status}</p>
                  </div>
                  {task.status === "waiting_native" && (
                    <a className="text-sm text-primary underline" href={`/api/tasks/${task.id}/export`}>
                      Export task bundle
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

export function HistoryPage() {
  const history = useQuery({ queryKey: ["history"], queryFn: () => api<{ runs: Run[]; decisions: { id: string; title: string; chosen_path: string; data_class: string }[] }>("/api/history") });
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">History</h1>
      {(history.data?.runs ?? []).map((run) => (
        <Card key={run.id}>
          <CardHeader>
            <CardTitle className="text-base">
              {run.title || run.workflow} · {run.status}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-sm text-muted-foreground">
            {run.created_at} · {run.mode}
            {run.data_class === "fixture" ? " · DEMO / FIXTURE" : ""}
          </CardContent>
        </Card>
      ))}
      {(history.data?.decisions ?? []).map((decision) => (
        <Card key={decision.id}>
          <CardHeader>
            <CardTitle className="text-base">{decision.title}</CardTitle>
          </CardHeader>
          <CardContent className="text-sm">{decision.chosen_path}</CardContent>
        </Card>
      ))}
      {history.data && history.data.runs.length === 0 && <Empty title="No history" body="Runs and decisions are stored in SQLite and survive a restart." />}
    </div>
  );
}

export function Evidence({ projectId }: { projectId?: string }) {
  const detail = useDetail(projectId);
  const [claim, setClaim] = useState<Claim | null>(null);
  const claims = detail.data?.claims ?? [];
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Evidence</h1>
      {claims.length === 0 && <Empty title="No claims" body="Claims appear after a fixture run or an imported result. Support stays unreviewed until a real source is checked." />}
      <div className="overflow-x-auto rounded-lg border">
        <table className="w-full text-sm">
          <thead className="bg-muted text-left">
            <tr>
              <th className="p-3">Claim</th>
              <th className="p-3">Provenance</th>
              <th className="p-3">Support</th>
              <th className="p-3">Label</th>
            </tr>
          </thead>
          <tbody>
            {claims.map((item) => (
              <tr key={item.id} className="border-t">
                <td className="p-3">
                  <button className="text-left underline" onClick={() => setClaim(item)}>
                    {item.assertion}
                  </button>
                </td>
                <td className="p-3">{item.provenance_kind}</td>
                <td className="p-3">{item.support_status}</td>
                <td className="p-3">{item.demo_label || item.data_class}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Sheet open={Boolean(claim)} onOpenChange={(open) => !open && setClaim(null)}>
        <SheetContent>
          <SheetHeader>
            <SheetTitle>Source inspector</SheetTitle>
          </SheetHeader>
          {claim && (
            <div className="space-y-3 px-4 text-sm">
              <p>{claim.assertion}</p>
              <p>Provenance: {claim.provenance_kind}</p>
              <p>Support: {claim.support_status}. Correct arithmetic does not make an assumption observed.</p>
              <p>Scope: {claim.scope || "not recorded"}</p>
              <p>Units: {claim.units || "not recorded"}</p>
              <p>Recorded: {claim.created_at}</p>
              <p>Label: {claim.demo_label || claim.data_class}</p>
              <p>{claim.caveats || "No caveat recorded."}</p>
              <p>Sources stored on this project:</p>
              <ul>
                {(detail.data?.sources ?? []).map((source) => (
                  <li key={source.id}>
                    {source.title} · {source.access_status}. {source.excerpt.slice(0, 240)}
                  </li>
                ))}
              </ul>
              {(detail.data?.sources.length ?? 0) === 0 && <p>No stored source. This claim cannot be marked supported.</p>}
              {claim.data_class === "fixture" && <p>DEMO / FIXTURE. This cannot be marked as supported research.</p>}
            </div>
          )}
        </SheetContent>
      </Sheet>
    </div>
  );
}

export function Finance({ projectId }: { projectId?: string }) {
  const detail = useDetail(projectId);
  const queryClient = useQueryClient();
  const assumptions = detail.data?.assumptions ?? [];
  const assumption = assumptions[assumptions.length - 1];
  const modelArtifact = detail.data?.artifacts.find((item) => item.kind === "model_results");
  const model = useQuery({
    queryKey: ["model", modelArtifact?.id],
    enabled: Boolean(modelArtifact),
    queryFn: async () => {
      const response = await fetch(modelArtifact!.download_path, { credentials: "include" });
      return (await response.json()) as {
        customer: Record<string, string>;
        vendor: Record<string, string | boolean>;
        fictional: boolean;
        presented_as_research: boolean;
      };
    },
  });
  const scenario = useMutation({
    mutationFn: async (reduction: string) => {
      if (!assumption) {
        throw new Error("Add assumptions first.");
      }
      await api(`/api/projects/${projectId}/assumptions`, {
        method: "POST",
        body: JSON.stringify({
          definition: `Fictional reduction ${reduction}`,
          customer: { ...assumption.customer, reduction_on_addressable: reduction },
          vendor: assumption.vendor,
        }),
      });
      return api(`/api/projects/${projectId}/finance/calculate`, { method: "POST", body: "{}" });
    },
    onSuccess: () => {
      toast.success("Scenario recalculated");
      void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const customer = model.data?.customer;
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Finance</h1>
      <div className="flex gap-2">
        {["0.10", "0.20", "0.25"].map((reduction) => (
          <Button key={reduction} variant="outline" disabled={!projectId} onClick={() => scenario.mutate(reduction)}>
            {Number(reduction) * 100}% reduction
          </Button>
        ))}
      </div>
      {!customer && <Empty title="No calculation yet" body="Choose a reduction. The server recalculates and stores a new assumption version." />}
      {customer && (
        <>
          {model.data?.fictional && (
            <Alert>
              <AlertTitle>Fictional calculation</AlertTitle>
              <AlertDescription>Conditional on the stored assumptions. Not an observed saving.</AlertDescription>
            </Alert>
          )}
          <MoneyChart
            gross={customer.gross_annual_saving_gbp}
            net={customer.recurring_annual_net_saving_gbp}
            benefit={customer.first_year_net_benefit_gbp}
          />
          <table className="w-full text-sm">
            <caption className="sr-only">Customer economics from the server model</caption>
            <tbody>
              <Row label="Gross annual saving" value={gbp(customer.gross_annual_saving_gbp)} />
              <Row label="Recurring net saving" value={gbp(customer.recurring_annual_net_saving_gbp)} />
              <Row label="First-year net benefit" value={gbp(customer.first_year_net_benefit_gbp)} />
              <Row label="Payback status" value={String(customer.payback_status)} />
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <tr className="border-t">
      <th className="p-2 text-left font-medium">{label}</th>
      <td className="tabular p-2 text-right">{value}</td>
    </tr>
  );
}

function MoneyChart({ gross, net, benefit }: { gross: string; net: string; benefit: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) {
      return;
    }
    const chart = echarts.init(ref.current);
    chart.setOption({
      aria: { enabled: true },
      tooltip: { trigger: "axis" },
      xAxis: { type: "category", data: ["Gross saving", "Recurring net", "First-year benefit"] },
      yAxis: { type: "value", name: "GBP" },
      series: [{ type: "bar", data: [Number(gross), Number(net), Number(benefit)], itemStyle: { color: "#0f766e" } }],
    });
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(ref.current);
    return () => {
      observer.disconnect();
      chart.dispose();
    };
  }, [gross, net, benefit]);
  return <div ref={ref} className="h-64 rounded-lg border bg-card" role="img" aria-label="Customer economics chart. A table of the same figures follows." />;
}

export function Deliverables({ projectId }: { projectId?: string }) {
  const detail = useDetail(projectId);
  const [preview, setPreview] = useState<string>("");
  async function openPreview(artifact: Artifact) {
    const body = await api<{ text: string; recalculation_status: string; pdf_preview_status: string }>(
      `/api/artifacts/${artifact.id}/preview`,
    );
    setPreview(`${body.text}\n\nRecalculation: ${body.recalculation_status}. PDF preview: ${body.pdf_preview_status}.`);
  }
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Deliverables</h1>
      {(detail.data?.artifacts ?? []).map((artifact) => (
        <Card key={artifact.id}>
          <CardHeader>
            <CardTitle className="text-base">
              {artifact.filename} · {artifact.freshness}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            <p>Checksum {artifact.content_hash}</p>
            <p>Formula inspection: {artifact.formula_inspection_status}. Recalculation: {artifact.recalculation_status}. Validation: {artifact.validation_status}.</p>
            {artifact.demo_label && <p>{artifact.demo_label}</p>}
            <div className="flex gap-2">
              <a className="text-primary underline" href={artifact.download_path}>
                Download
              </a>
              <button className="underline" onClick={() => void openPreview(artifact)}>
                Preview
              </button>
            </div>
          </CardContent>
        </Card>
      ))}
      {preview && <pre className="max-h-80 overflow-auto rounded-lg border bg-card p-3 text-xs whitespace-pre-wrap">{preview}</pre>}
    </div>
  );
}

export function Review({ projectId }: { projectId?: string }) {
  const detail = useDetail(projectId);
  const queryClient = useQueryClient();
  const [reason, setReason] = useState("");
  const resolve = useMutation({
    mutationFn: (id: string) =>
      api(`/api/findings/${id}/resolve`, {
        method: "POST",
        body: JSON.stringify({ actor: "local-user", reason, resolution: "noted" }),
      }),
    onSuccess: () => {
      toast.success("Finding resolved");
      void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const findings = detail.data?.findings ?? [];
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Review inbox</h1>
      <Textarea aria-label="Resolution reason" value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Why this finding is resolved" />
      {findings.length === 0 && <Empty title="No findings" body="The reviewer records gaps here. A fixture calculation is not a commercial recommendation." />}
      {findings.map((finding) => (
        <Card key={finding.id}>
          <CardHeader>
            <CardTitle className="text-base">
              {finding.severity} · {finding.status}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            <p>{finding.explanation}</p>
            {finding.status !== "resolved" && (
              <Button disabled={!reason.trim()} onClick={() => resolve.mutate(finding.id)}>
                Resolve
              </Button>
            )}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

export function Signals({ projectId, capabilities }: { projectId?: string; capabilities?: Capabilities }) {
  const queryClient = useQueryClient();
  const listed = useQuery({
    queryKey: ["signals", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<{ signals: { id: string; platform: string; excerpt: string; classification: string; demo_label: string | null; data_class: string; permalink: string }[] }>(`/api/projects/${projectId}/signals`),
  });
  const [excerpt, setExcerpt] = useState("");
  const importFixture = useMutation({
    mutationFn: () =>
      api(`/api/projects/${projectId}/signals/search`, {
        method: "POST",
        body: JSON.stringify({ adapter: "hackernews", query: excerpt || "building controls", mode: "fixture" }),
      }),
    onSuccess: () => {
      toast.success("Fixture signal stored");
      void queryClient.invalidateQueries({ queryKey: ["signals", projectId] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const live = capabilities?.research_adapters.find((item) => item.id === "hackernews");
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Signals</h1>
      <Alert>
        <AlertTitle>Release 2 — adapters are off</AlertTitle>
        <AlertDescription>
          Social and research adapters are release 2. They stay off unless VENTURELAB_RESEARCH_LIVE is set. Fixture samples are labelled and are not platform content.
        </AlertDescription>
      </Alert>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Curated or fixture import</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <Input aria-label="Signal query" value={excerpt} onChange={(event) => setExcerpt(event.target.value)} placeholder="Query for a labelled fixture signal" />
          <div className="flex gap-2">
            <Button disabled={!projectId || importFixture.isPending} onClick={() => importFixture.mutate()}>
              Store fixture signal
            </Button>
            <Button variant="outline" disabled title={live?.failure_reason || "Live search is off"}>
              Live search off
            </Button>
          </div>
        </CardContent>
      </Card>
      {(listed.data?.signals ?? []).map((signal) => (
        <Card key={signal.id}>
          <CardHeader>
            <CardTitle className="text-base">
              {signal.platform} · {signal.classification}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-sm">
            <p>{signal.excerpt}</p>
            <p className="text-muted-foreground">{signal.demo_label || signal.data_class}</p>
            <p className="truncate">{signal.permalink}</p>
          </CardContent>
        </Card>
      ))}
      <div className="grid gap-3 md:grid-cols-2">
        {(capabilities?.research_adapters ?? []).map((adapter) => (
          <Card key={adapter.id}>
            <CardHeader>
              <CardTitle className="text-base">{adapter.title}</CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground">
              <p>{adapter.enabled ? "Enabled" : "Disabled"}</p>
              <p>{adapter.failure_reason}</p>
              {adapter.missing_env.length > 0 && <p>Needs {adapter.missing_env.join(", ")}</p>}
              <p>{adapter.notes}</p>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}

export function LearningPage() {
  const learning = useQuery({
    queryKey: ["learning"],
    queryFn: () =>
      api<{
        source_note: string;
        entries: {
          concept: string;
          learning_output: string;
          alignment_status: string;
          word_limit: number | null;
          slide_limit: number | null;
          explanation: string;
          understands: boolean;
        }[];
        worked_example: {
          demo_label: string;
          first_year_net_benefit_gbp: string;
          first_year_roi: string;
          vendor_operating_result_gbp: string;
          vendor_operating_cash_movement_gbp: string;
          note: string;
          word_limit: null;
        };
      }>("/api/learning"),
  });
  const queryClient = useQueryClient();
  const [concept, setConcept] = useState("Supplemental finance");
  const [explanation, setExplanation] = useState("");
  const save = useMutation({
    mutationFn: () =>
      api(`/api/learning/${encodeURIComponent(concept)}`, {
        method: "PUT",
        body: JSON.stringify({ explanation, understands: false }),
      }),
    onSuccess: () => {
      toast.success("Explanation saved. This does not mark the topic mastered.");
      void queryClient.invalidateQueries({ queryKey: ["learning"] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const example = learning.data?.worked_example;
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Learning</h1>
      <Alert>
        <AlertTitle>Cambridge pack not supplied</AlertTitle>
        <AlertDescription>
          {learning.data?.source_note} Word limits and slide limits are empty on purpose. Assisted handoff target is native Grok Bot (Nico).
        </AlertDescription>
      </Alert>
      {example && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Worked example · {example.demo_label}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1 text-sm">
            <p className="tabular">First-year customer net benefit {gbp(example.first_year_net_benefit_gbp)}</p>
            <p className="tabular">First-year ROI {example.first_year_roi}</p>
            <p className="tabular">Vendor operating result {gbp(example.vendor_operating_result_gbp)}</p>
            <p className="tabular">Vendor cash movement {gbp(example.vendor_operating_cash_movement_gbp)}</p>
            <p>{example.note}</p>
          </CardContent>
        </Card>
      )}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Your explanation</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <Input aria-label="Concept" value={concept} onChange={(event) => setConcept(event.target.value)} />
          <Textarea aria-label="Your explanation" value={explanation} onChange={(event) => setExplanation(event.target.value)} placeholder="Explain the assumption in your own words" />
          <Button disabled={!explanation.trim()} onClick={() => save.mutate()}>
            Save explanation
          </Button>
        </CardContent>
      </Card>
      {(learning.data?.entries ?? []).map((entry) => (
        <Card key={entry.concept}>
          <CardHeader>
            <CardTitle className="text-base">{entry.concept}</CardTitle>
          </CardHeader>
          <CardContent className="text-sm text-muted-foreground">
            <p>{entry.learning_output}</p>
            <p>Alignment: {entry.alignment_status}. Word limit: {entry.word_limit ?? "not supplied"}. Slide limit: {entry.slide_limit ?? "not supplied"}.</p>
            <p>Understands: {entry.understands ? "yes" : "no"}. Generating a document does not change this.</p>
            {entry.explanation && <p>Your note: {entry.explanation}</p>}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

export function SettingsPage({ capabilities }: { capabilities?: Capabilities }) {
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Settings</h1>
      <Card>
        <CardHeader>
          <CardTitle>Execution</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>Mode: {capabilities?.execution_mode}. Paid API: {capabilities?.paid_api_enabled ? "on" : "off"}.</p>
          <p>Research live: {capabilities?.research_live ? "on" : "off"}.</p>
          <p>Worker queue: {capabilities?.worker.queue}. API calls: {capabilities?.worker.api_calls}.</p>
          <p>LangGraph installed: {capabilities?.worker.langgraph_installed ? "yes" : "no"}.</p>
          <p>Assisted handoff target: native Grok Bot (Nico). Account access from this environment is unverified.</p>
          <p>{capabilities?.native_usage.statement}</p>
        </CardContent>
      </Card>
    </div>
  );
}

export function Placeholder({ title, body }: { title: string; body: string }) {
  return (
    <div className="space-y-3">
      <h1 className="text-2xl font-semibold">{title}</h1>
      <Empty title="Not in this release" body={body} />
    </div>
  );
}
