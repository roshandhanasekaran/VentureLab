import { useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { api } from "@/api/client";
import { Button } from "@/components/ui/button";
import { ErrorAlert, LoadingRows } from "@/components/states";
type Entry = {
  skill_id: string;
  version: string;
  role: string;
  description: string;
};
type Definition = { procedure: string; example: Record<string, unknown> };
type Answer = {
  result: { status: string; unresolved_questions: string[] };
  output: Record<string, unknown>;
  demo_label: string | null;
};
function Exercise({ skill }: { skill: Entry }) {
  const q = useQuery({
    queryKey: ["skill-definition", skill.skill_id],
    queryFn: () => api<Definition>("/api/skills/" + skill.skill_id),
  });
  const [edited, setEdited] = useState<string | null>(null);
  const [parseError, setParseError] = useState("");
  const run = useMutation({
    mutationFn: (input: unknown) =>
      api<Answer>("/api/skills/" + skill.skill_id + "/run", {
        method: "POST",
        body: JSON.stringify(input),
      }),
  });
  if (q.isPending) return <LoadingRows label="procedure" />;
  if (q.error) return <ErrorAlert error={q.error} />;
  const input = edited ?? JSON.stringify(q.data.example, null, 2);
  return (
    <article className="space-y-3 rounded-lg border bg-card p-4">
      <h2 className="text-lg font-semibold">{skill.description}</h2>
      <p>
        {skill.role} · version {skill.version}
      </p>
      <details>
        <summary>Read the procedure</summary>
        <pre className="max-h-80 overflow-auto whitespace-pre-wrap text-sm">
          {q.data.procedure}
        </pre>
      </details>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          try {
            const payload = JSON.parse(input);
            setParseError("");
            run.mutate(payload);
          } catch {
            setParseError("Enter valid JSON for these inputs.");
          }
        }}
        className="space-y-2"
      >
        <label>
          Exercise inputs (JSON)
          <textarea
            className="block w-full rounded-md border bg-background p-2 font-mono text-sm"
            rows={10}
            value={input}
            onChange={(e) => {
              setEdited(e.target.value);
              run.reset();
              setParseError("");
            }}
          />
        </label>
        <Button disabled={run.isPending}>Run locally</Button>
      </form>
      {parseError && <p role="alert">{parseError}</p>}
      {run.error && <ErrorAlert error={run.error} />}
      {run.data && (
        <section className="space-y-2">
          <h3 className="font-semibold">Result · {run.data.result.status}</h3>
          {run.data.demo_label && <p>{run.data.demo_label}</p>}
          {run.data.result.unresolved_questions.map((q) => (
            <p key={q}>{q}</p>
          ))}
          <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-md bg-muted p-3 text-sm">
            {JSON.stringify(run.data.output, null, 2)}
          </pre>
        </section>
      )}
    </article>
  );
}
export function SkillsPage() {
  const catalog = useQuery({
    queryKey: ["portable-skills"],
    queryFn: () => api<{ skills: Entry[] }>("/api/skills"),
  });
  const [id, setId] = useState("");
  const current =
    catalog.data?.skills.find((s) => s.skill_id === id) ??
    catalog.data?.skills[0];
  return (
    <div className="max-w-4xl space-y-4">
      <h1>Skill library</h1>
      {catalog.error && <ErrorAlert error={catalog.error} />}
      {current && (
        <>
          <label>
            Procedure
            <select
              value={current.skill_id}
              onChange={(e) => setId(e.target.value)}
              className="block w-full rounded-md border bg-background p-2"
            >
              {catalog.data?.skills.map((s) => (
                <option value={s.skill_id} key={s.skill_id}>
                  {s.skill_id}
                </option>
              ))}
            </select>
          </label>
          <Exercise key={current.skill_id} skill={current} />
        </>
      )}
    </div>
  );
}
