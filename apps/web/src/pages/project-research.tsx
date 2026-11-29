import { useState, type FormEvent } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/api/client";
import { Button } from "@/components/ui/button";
import { ErrorAlert, LoadingRows } from "@/components/states";

const panel = "rounded-lg border border-border bg-card p-4 space-y-3";
const field = "block w-full rounded-md border border-input bg-background p-2";
const words = (value: string) => value.replaceAll("_", " ");
const send = (body: unknown) => ({
  method: "POST",
  body: JSON.stringify(body),
});
function useProject() {
  const { projectId } = useParams();
  return "/api/projects/" + encodeURIComponent(projectId ?? "");
}
function Field({
  name,
  label,
  long = false,
  optional = false,
}: {
  name: string;
  label: string;
  long?: boolean;
  optional?: boolean;
}) {
  return (
    <label className="block text-sm">
      {label}
      {long ? (
        <textarea className={field} name={name} required={!optional} rows={3} />
      ) : (
        <input className={field} name={name} required={!optional} />
      )}
    </label>
  );
}
function values(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  return Object.fromEntries(new FormData(event.currentTarget).entries());
}
type Concept = { concept_id: string; title: string };
type Lesson = {
  title: string;
  mastery_status: string;
  explanations: { body: string; explanation_id: string }[];
  parts: {
    part: string;
    text?: string;
    items?: { note: string; locator?: string }[];
    value?: {
      reason?: string;
      demo_label?: string;
      formula?: string;
      result?: Record<string, string>;
    };
  }[];
};

export function ProjectLearning() {
  const base = useProject();
  const cache = useQueryClient();
  const [choice, setChoice] = useState("");
  const curriculum = useQuery({
    queryKey: [base, "curriculum"],
    retry: false,
    queryFn: () =>
      api<{ concepts: Concept[]; version: number }>(base + "/curriculum"),
  });
  const baseline = useMutation({
    mutationFn: () => api(base + "/curriculum/baseline", { method: "POST" }),
    onSuccess: () =>
      cache.invalidateQueries({ queryKey: [base, "curriculum"] }),
  });
  const selected = curriculum.data?.concepts.some(
    (x) => x.concept_id === choice,
  )
    ? choice
    : curriculum.data?.concepts[0]?.concept_id;
  const lessonKey = [base, "lesson", selected];
  const lesson = useQuery({
    queryKey: lessonKey,
    enabled: !!selected,
    queryFn: () => api<Lesson>(base + "/learning/" + selected),
  });
  const record = useMutation({
    mutationFn: (body: Record<string, FormDataEntryValue>) =>
      api(base + "/learning/" + selected + "/explanations", send(body)),
    onSuccess: () => cache.invalidateQueries({ queryKey: lessonKey }),
  });
  const current = lesson.data;
  return (
    <div className="max-w-4xl space-y-4">
      <h1>Learning</h1>
      {curriculum.isPending && <LoadingRows label="curriculum" />}
      {curriculum.error instanceof ApiError &&
      curriculum.error.code === "not_found" ? (
        <section className={panel}>
          <h2>Public curriculum</h2>
          <p>
            Start with the nine Cambridge-aligned topics and their worked
            examples.
          </p>
          <Button
            disabled={baseline.isPending}
            onClick={() => baseline.mutate()}
          >
            Add curriculum to project
          </Button>
        </section>
      ) : (
        curriculum.error && <ErrorAlert error={curriculum.error} />
      )}
      {baseline.error && <ErrorAlert error={baseline.error} />}
      {curriculum.data && (
        <label className="block max-w-lg">
          Topic
          <select
            className={field}
            value={selected}
            onChange={(e) => setChoice(e.target.value)}
          >
            {curriculum.data.concepts.map((c) => (
              <option key={c.concept_id} value={c.concept_id}>
                {c.title}
              </option>
            ))}
          </select>
        </label>
      )}
      {lesson.error && <ErrorAlert error={lesson.error} />}
      {current && (
        <article className={panel}>
          <h2 className="text-xl font-semibold">{current.title}</h2>
          <p>Progress · {words(current.mastery_status)}</p>
          {current.parts.map((p) => (
            <section key={p.part}>
              <h3 className="font-semibold capitalize">{words(p.part)}</h3>
              {p.text && <p>{p.text}</p>}
              {p.items?.map((e, i) => (
                <p key={i}>
                  {e.note} {e.locator}
                </p>
              ))}
              {p.value && (
                <>
                  <p>{p.value.reason ?? p.value.demo_label}</p>
                  <p>{p.value.formula}</p>
                  {p.value.result && (
                    <dl>
                      {Object.entries(p.value.result).map(([k, v]) => (
                        <div
                          className="flex justify-between border-b py-1"
                          key={k}
                        >
                          <dt>{words(k)}</dt>
                          <dd>{v}</dd>
                        </div>
                      ))}
                    </dl>
                  )}
                </>
              )}
            </section>
          ))}
          <form
            key={selected}
            className="space-y-2"
            onSubmit={(e) => {
              const form = e.currentTarget;
              record.mutate(values(e), { onSuccess: () => form.reset() });
            }}
          >
            <Field name="explanation" label="Your explanation" long />
            <Button disabled={record.isPending}>Save explanation</Button>
          </form>
          {record.error && <ErrorAlert error={record.error} />}
          {current.explanations.map((x) => (
            <blockquote key={x.explanation_id} className="border-l-2 pl-3">
              {x.body}
            </blockquote>
          ))}
        </article>
      )}
    </div>
  );
}

type Experiment = {
  experiment_id: string;
  hypothesis: string;
  owner: string;
  support_class: string;
  observation: string | null;
  expected_observation: string;
  stopping_criterion: string;
  demo_label: string | null;
};
function InterviewNotes({ base }: { base: string }) {
  const save = useMutation({
    mutationFn: (body: object) =>
      api<{ reference_id: string; reference_version: number }>(
        base + "/discovery/notes",
        send(body),
      ),
  });
  return (
    <details className={panel}>
      <summary>Save interview notes or a paid-pilot record</summary>
      <form className="space-y-3" onSubmit={(e) => save.mutate(values(e))}>
        <label>
          Record type
          <select className={field} name="kind">
            <option value="interview">Interview notes</option>
            <option value="paid_pilot">Paid pilot</option>
          </select>
        </label>
        <Field name="title" label="Record title" />
        <label className="block">
          Date recorded
          <input className={field} type="date" name="recorded_on" required />
        </label>
        <Field name="notes" label="Private source notes" long />
        <Button disabled={save.isPending}>Save source</Button>
      </form>
      {save.error && <ErrorAlert error={save.error} />}{" "}
      {save.data && (
        <p role="status">
          Saved source {save.data.reference_id}, version{" "}
          {save.data.reference_version}.
        </p>
      )}
    </details>
  );
}
export function Discovery() {
  const base = useProject(),
    cache = useQueryClient();
  const key = [base, "experiments"];
  const rows = useQuery({
    queryKey: key,
    queryFn: () => api<{ experiments: Experiment[] }>(base + "/experiments"),
  });
  const save = useMutation({
    mutationFn: ({ path, body }: { path: string; body: object }) =>
      api(base + path, send(body)),
    onSuccess: () => cache.invalidateQueries({ queryKey: key }),
  });
  return (
    <div className="max-w-4xl space-y-4">
      <h1>Customer discovery</h1>
      <InterviewNotes base={base} />
      <form
        className={panel}
        onSubmit={(e) => {
          const form = e.currentTarget;
          save.mutate(
            {
              path: "/experiments",
              body: { ...values(e), experiment_id: crypto.randomUUID() },
            },
            { onSuccess: () => form.reset() },
          );
        }}
      >
        <h2 className="text-lg font-semibold">Plan an experiment</h2>
        <Field name="hypothesis" label="Customer hypothesis" />
        <Field name="expected_observation" label="Expected observation" />
        <Field name="stopping_criterion" label="Stopping criterion" />
        <Field name="owner" label="Experiment owner" />
        <Button disabled={save.isPending}>Save experiment</Button>
      </form>
      {save.error && <ErrorAlert error={save.error} />}{" "}
      {rows.error && <ErrorAlert error={rows.error} />}
      {rows.isPending && <LoadingRows label="experiments" />}
      {rows.data?.experiments.map((x) => (
        <section key={x.experiment_id} className={panel}>
          <h2 className="font-semibold">{x.hypothesis}</h2>
          <p>
            {x.owner} · {words(x.support_class)} {x.demo_label}
          </p>
          <p>Expected: {x.expected_observation}</p>
          <p>Stop when: {x.stopping_criterion}</p>
          {x.observation && <p>{x.observation}</p>}
          <details>
            <summary>Record observation</summary>
            <form
              className="space-y-2 py-2"
              onSubmit={(e) => {
                const form = e.currentTarget;
                const body = values(e);
                save.mutate(
                  {
                    path: "/experiments/" + x.experiment_id + "/outcomes",
                    body: {
                      ...body,
                      reference_id: body.reference_id || null,
                      reference_version: body.reference_version
                        ? Number(body.reference_version)
                        : null,
                      refutes: body.refutes === "on",
                    },
                  },
                  { onSuccess: () => form.reset() },
                );
              }}
            >
              <label>
                Evidence type
                <select name="evidence_kind" className={field}>
                  {["simulated", "social", "interview", "paid_pilot"].map(
                    (v) => (
                      <option key={v} value={v}>
                        {words(v)}
                      </option>
                    ),
                  )}
                </select>
              </label>
              <Field name="observation" label="Observation" long />
              <Field
                name="reference_id"
                label="Project source ID (required for interviews and paid pilots)"
                optional
              />
              <Field name="reference_version" label="Source version" optional />
              <label className="block">
                <input type="checkbox" name="refutes" /> Refutes the hypothesis
              </label>
              <Button disabled={save.isPending}>Record outcome</Button>
            </form>
          </details>
        </section>
      ))}
    </div>
  );
}

type Signal = {
  id: string;
  platform: string;
  author: string;
  excerpt: string;
  classification: string;
  permalink: string;
  demo_label: string | null;
  independent_origin_id: string;
};
export function Signals() {
  const base = useProject(),
    cache = useQueryClient(),
    key = [base, "signals"];
  const rows = useQuery({
    queryKey: key,
    queryFn: async () => {
      type Stored = {
        signal_id: string;
        platform: string;
        author_or_organisation: string | null;
        excerpt_or_paraphrase: string;
        classification: string;
        original_url: string;
        data_label: string;
        independent_origin_id: string;
      };
      const [archived, research] = await Promise.all([
        api<{ signals: Signal[] }>(base + "/signals"),
        api<{ signals: Stored[] }>(base + "/research/signals"),
      ]);
      const signals = new Map(archived.signals.map((s) => [s.permalink, s]));
      for (const item of research.signals)
        signals.set(item.original_url, {
          id: item.signal_id,
          platform: item.platform,
          author: item.author_or_organisation ?? "",
          excerpt: item.excerpt_or_paraphrase,
          classification: item.classification,
          permalink: item.original_url,
          demo_label: item.data_label === "fixture" ? "DEMO / FIXTURE" : null,
          independent_origin_id: item.independent_origin_id,
        });
      return { signals: [...signals.values()] };
    },
  });
  const add = useMutation({
    mutationFn: (body: object) => api(base + "/research/signals", send(body)),
    onSuccess: () => cache.invalidateQueries({ queryKey: key }),
  });
  return (
    <div className="max-w-4xl space-y-4">
      <h1>Industry signals</h1>
      <form
        className={panel}
        onSubmit={(e) => {
          const form = e.currentTarget;
          add.mutate(values(e), { onSuccess: () => form.reset() });
        }}
      >
        <h2 className="text-lg font-semibold">Import a public observation</h2>
        <div className="grid gap-3 md:grid-cols-2">
          <label>
            Platform
            <select name="platform" className={field}>
              {[
                "x",
                "reddit",
                "linkedin",
                "youtube",
                "hackernews",
                "github",
              ].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <Field name="author" label="Author or organisation" />
          <Field name="url" label="Original link" />
          <Field name="hypothesis" label="Project hypothesis" />
        </div>
        <label>
          Classification
          <select name="classification" className={field}>
            {["first_hand", "opinion", "promotional", "repost"].map((x) => (
              <option key={x} value={x}>
                {words(x)}
              </option>
            ))}
          </select>
        </label>
        <Field name="excerpt" label="Excerpt or paraphrase" long />
        <Button disabled={add.isPending}>Import signal</Button>
      </form>
      {add.error && <ErrorAlert error={add.error} />}{" "}
      {rows.error && <ErrorAlert error={rows.error} />}{" "}
      {rows.isPending && <LoadingRows label="signals" />}
      {rows.data && (
        <p>
          {rows.data.signals.length} observations ·{" "}
          {new Set(rows.data.signals.map((s) => s.independent_origin_id)).size}{" "}
          recorded origins
        </p>
      )}
      {rows.data?.signals.map((s) => (
        <article className={panel} key={s.id}>
          <h2>{s.author || s.platform}</h2>
          <p>{s.excerpt}</p>
          <p>
            {s.platform} · {words(s.classification)} {s.demo_label}
          </p>
          {/^https?:\/\//i.test(s.permalink) && (
            <a
              className="underline"
              href={s.permalink}
              rel="noreferrer"
              target="_blank"
            >
              Original material
            </a>
          )}
        </article>
      ))}
    </div>
  );
}

type Network = {
  organisations: { id: string; name: string; org_type: string }[];
  relationships: {
    id: string;
    from_id: string;
    to_id: string;
    relationship_type: string;
    source_id: string;
    note: string;
  }[];
};
type ResearchNetwork = {
  organisations: {
    organisation_id: string;
    name: string;
    organisation_type: string;
  }[];
  relationships: {
    relationship_id: string;
    from_id: string;
    to_id: string;
    relationship_type: string;
    confidence_rationale: string;
    sources: { source_id: string; version: number; locator: string }[];
  }[];
  consortia: {
    external_id: string;
    title?: string;
    programme?: string;
    grant_contribution?: string;
    total_cost?: string;
    grant_currency?: string;
    total_currency?: string;
  }[];
};
function PublicDataImport({ base }: { base: string }) {
  const cache = useQueryClient();
  const action = useMutation({
    mutationFn: ({ provider, record }: { provider: string; record: string }) =>
      api(base + "/research/public-data/" + provider, send(JSON.parse(record))),
    onSuccess: () =>
      cache.invalidateQueries({ queryKey: [base, "research-network"] }),
  });
  return (
    <details className={panel}>
      <summary>Import an official project data record</summary>
      <form
        className="space-y-2 py-2"
        onSubmit={(e) => {
          const fields = values(e);
          action.mutate({
            provider: String(fields.provider),
            record: String(fields.record),
          });
        }}
      >
        <label>
          Dataset
          <select className={field} name="provider">
            <option value="ukri">UKRI Gateway to Research</option>
            <option value="cordis">CORDIS</option>
          </select>
        </label>
        <Field name="record" label="Original dataset record (JSON)" long />
        <Button disabled={action.isPending}>Import project record</Button>
        {action.error && <p role="alert">{action.error.message}</p>}
        {action.isSuccess && <p role="status">Record processed.</p>}
      </form>
    </details>
  );
}
export function Organisations() {
  const base = useProject();
  const legacy = useQuery({
    queryKey: [base, "relationships"],
    queryFn: () => api<Network>(base + "/relationships"),
  });
  const research = useQuery({
    queryKey: [base, "research-network"],
    queryFn: () => api<ResearchNetwork>(base + "/research/organisations"),
  });
  const names = new Map<string, string>(
    legacy.data?.organisations.map((o) => [o.id, o.name]),
  );
  for (const org of research.data?.organisations ?? [])
    names.set(org.organisation_id, org.name);
  const edges = [
    ...(legacy.data?.relationships ?? []),
    ...(research.data?.relationships ?? []).map((r) => ({
      id: r.relationship_id,
      from_id: r.from_id,
      to_id: r.to_id,
      relationship_type: r.relationship_type,
      note: r.confidence_rationale,
      source_id: r.sources
        .map((v) => v.source_id + " v" + v.version + " · " + v.locator)
        .join(", "),
    })),
  ];
  return (
    <div className="max-w-4xl space-y-4">
      <h1>Organisations and consortia</h1>
      <PublicDataImport base={base} />
      {(legacy.error || research.error) && (
        <ErrorAlert error={legacy.error || research.error} />
      )}{" "}
      {(legacy.isPending || research.isPending) && (
        <LoadingRows label="organisations" />
      )}
      {legacy.data && research.data && (
        <>
          <p>
            {names.size} organisations · {edges.length} recorded relationships
          </p>
          <div className="grid gap-3 md:grid-cols-2">
            {[...names].map(([id, name]) => (
              <article key={id} className={panel}>
                <h2 className="font-semibold">{name}</h2>
              </article>
            ))}
          </div>
          {research.data.consortia.map((c) => (
            <section key={c.external_id} className={panel}>
              <h2>{c.title || c.external_id}</h2>
              <p>{c.programme}</p>
              <dl>
                <dt>Grant contribution</dt>
                <dd>
                  {c.grant_contribution ?? "Undisclosed"} {c.grant_currency}
                </dd>
                <dt>Total project cost</dt>
                <dd>
                  {c.total_cost ?? "Undisclosed"} {c.total_currency}
                </dd>
              </dl>
            </section>
          ))}
          {edges.map((r) => (
            <article key={r.id} className={panel}>
              <h2>
                {names.get(r.from_id) ?? r.from_id} →{" "}
                {names.get(r.to_id) ?? r.to_id}
              </h2>
              <p>
                {words(r.relationship_type)} · {r.note}
              </p>
              <p>Source: {r.source_id}</p>
            </article>
          ))}
        </>
      )}
    </div>
  );
}
