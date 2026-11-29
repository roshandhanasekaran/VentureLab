import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { Button } from "@/components/ui/button";
import { ErrorAlert } from "@/components/states";

type Ref = { source_id: string; version: number; locator: string };
type Source = { source_id: string; version: number; title: string };
type Passage = { source: Ref; text: string };
type Result = {
  skill: { result: { status: string }; output: { evidence_outcome: string } };
  advice: {
    status: string;
    mode: string;
    source: Ref;
    model: string;
    reason?: string;
    decision: {
      disposition?: string;
      reasons?: string[];
      findings?: { severity: string; detail: string }[];
    } | null;
    cost: { basis: string; usd: string | null };
  };
};
const input = "w-full rounded-md border border-input bg-background p-2";
const words = (v: string) => v.replaceAll("_", " ");

export function SkillAdvice({ projectId }: { projectId: string }) {
  return <AdviceForm key={projectId} projectId={projectId} />;
}
function AdviceForm({ projectId }: { projectId: string }) {
  const base = "/api/projects/" + encodeURIComponent(projectId) + "/research";
  const sources = useQuery({
    queryKey: [base, "skill-advice-sources"],
    queryFn: () => api<{ items: Source[] }>(base + "/sources"),
  });
  const [sourceKey, setSourceKey] = useState("");
  const [locator, setLocator] = useState("");
  const [selection, setSelection] = useState<string | null>(null);
  const [purpose, setPurpose] = useState("question");
  const source = sources.data?.items.find((s) => s.source_id === sourceKey);
  const passages = useQuery({
    queryKey: [
      base,
      "skill-advice-passages",
      source?.source_id,
      source?.version,
    ],
    enabled: !!source,
    queryFn: () =>
      api<{ passages: Passage[] }>(
        base +
          "/sources/" +
          encodeURIComponent(source!.source_id) +
          "/versions/" +
          source!.version,
      ),
  });
  const passage = passages.data?.passages.find(
    (p) => p.source.locator === locator,
  );
  const wording = selection ?? passage?.text ?? "";
  const run = useMutation({
    retry: false,
    mutationFn: () => {
      if (!passage) throw new Error("Select a passage.");
      const discovery = purpose === "question";
      const exercise = discovery
        ? {
            segment: "Project interview guide",
            observations: [],
            questions: [wording],
          }
        : {
            title: "Wording review",
            model_version: "excerpt-v1",
            recommendation: wording,
            limitations: ["Only the selected wording was supplied."],
            figures: [],
            model_metrics: {},
            critical_findings: [],
          };
      return api<Result>(base + "/skill-advice", {
        method: "POST",
        body: JSON.stringify({
          skill_id: discovery ? "venturelab-discovery" : "venturelab-publish",
          exercise,
          field: purpose,
          passage: passage.source,
        }),
      });
    },
  });
  const result = run.data;
  return (
    <section className="mt-4 space-y-3 rounded-lg border border-border bg-card p-4">
      <h2>Review wording with Jev</h2>
      <p className="text-sm text-muted-foreground">
        Run a local skill and request advice on wording from a saved passage.
        Live advice requires TypeSafe permission for that source version.
      </p>
      {sources.error && <ErrorAlert error={sources.error} />}
      {sources.data?.items.length === 0 ? (
        <p>Import a project source to review its wording.</p>
      ) : (
        <fieldset disabled={run.isPending} className="space-y-2">
          <label className="block text-sm">
            Source
            <select
              className={input}
              value={sourceKey}
              onChange={(e) => {
                setSourceKey(e.target.value);
                setLocator("");
                setSelection(null);
                run.reset();
              }}
            >
              <option value="">Select a source</option>
              {sources.data?.items.map((s) => (
                <option key={s.source_id} value={s.source_id}>
                  {s.title} · v{s.version}
                </option>
              ))}
            </select>
          </label>
          {passages.error && <ErrorAlert error={passages.error} />}
          {source && (
            <label className="block text-sm">
              Passage
              <select
                className={input}
                value={locator}
                onChange={(e) => {
                  setLocator(e.target.value);
                  setSelection(null);
                  run.reset();
                }}
              >
                <option value="">Select a passage</option>
                {passages.data?.passages.map((p) => (
                  <option key={p.source.locator} value={p.source.locator}>
                    {p.source.locator}
                  </option>
                ))}
              </select>
            </label>
          )}
          {passage && (
            <>
              <label className="block text-sm">
                Review as
                <select
                  className={input}
                  value={purpose}
                  onChange={(e) => {
                    setPurpose(e.target.value);
                    run.reset();
                  }}
                >
                  <option value="question">Discovery interview question</option>
                  <option value="recommendation">Publication wording</option>
                </select>
              </label>
              <label className="block text-sm">
                Wording from passage
                <textarea
                  className={input}
                  rows={2}
                  value={wording}
                  onChange={(e) => {
                    setSelection(e.target.value);
                    run.reset();
                  }}
                />
              </label>
              <Button
                disabled={!wording.trim() || !passage.text.includes(wording)}
                onClick={() => run.mutate()}
              >
                {run.isPending ? "Reviewing…" : "Run wording review"}
              </Button>
            </>
          )}
        </fieldset>
      )}
      {run.error && <ErrorAlert error={run.error} />}
      {result && (
        <div aria-live="polite" className="space-y-1 text-sm">
          <p>
            <strong>Skill result</strong> {words(result.skill.result.status)} ·{" "}
            {words(result.skill.output.evidence_outcome)}
          </p>
          <p>
            <strong>Advisory result</strong> {words(result.advice.status)}
            {result.advice.reason && " · " + words(result.advice.reason)}
          </p>
          {result.advice.decision?.disposition && (
            <p>
              {words(result.advice.decision.disposition)}{" "}
              {result.advice.decision.reasons?.map(words).join(", ")}
            </p>
          )}
          {result.advice.decision?.findings?.map((f, i) => (
            <p key={i}>
              {words(f.severity)} · {f.detail}
            </p>
          ))}
          <p>
            {result.advice.model} ·{" "}
            {result.advice.cost.usd === null
              ? "Charge unknown"
              : "$" + result.advice.cost.usd}{" "}
            · {words(result.advice.cost.basis)}
          </p>
          <p>
            Source v{result.advice.source.version} ·{" "}
            {result.advice.source.locator}
          </p>
        </div>
      )}
    </section>
  );
}
