import { useState } from "react";
import { useQuery, useQueryClient, useMutation } from "@tanstack/react-query";
import { api } from "@/api/client";
import { Button } from "@/components/ui/button";
import { ErrorAlert } from "@/components/states";

interface Source {
  permitted_processing: string[];
  source_id: string;
  version: number;
  title: string;
  source_type: string;
  data_label: string;
}
interface Passage {
  text: string;
  source: { source_id: string; version: number; locator: string };
  extraction_quality: string;
}
const field = "block w-full rounded-md border border-input bg-background p-2";
function SourcePermissions({ base, source }: { base: string; source: Source }) {
  const cache = useQueryClient();
  const [destinations, setDestinations] = useState(source.permitted_processing);
  const privateRecord = ["interview_notes", "paid_pilot_contract"].includes(
    source.source_type,
  );
  const save = useMutation({
    mutationFn: () =>
      api(base + "/grants", {
        method: "PUT",
        body: JSON.stringify({
          source_id: source.source_id,
          version: source.version,
          destinations,
        }),
      }),
    onSuccess: () => cache.invalidateQueries({ queryKey: [base] }),
  });
  return (
    <details>
      <summary>Processing permissions</summary>
      <form
        className="space-y-2 py-2"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <p>
          These permissions apply to version {source.version}. External use also
          requires project permission.
        </p>
        {["local", "native_grok", "xai_api", "typesafe"].map((d) => (
          <label key={d} className="block">
            <input
              type="checkbox"
              checked={destinations.includes(d)}
              disabled={privateRecord && d !== "local"}
              onChange={(e) =>
                setDestinations(
                  e.target.checked
                    ? [...destinations, d]
                    : destinations.filter((v) => v !== d),
                )
              }
            />{" "}
            {d}
          </label>
        ))}
        <Button disabled={save.isPending}>Save source permissions</Button>
        {save.error && <ErrorAlert error={save.error} />}{" "}
        {save.isSuccess && <p role="status">Permissions saved.</p>}
      </form>
    </details>
  );
}
export function SourceReader({
  projectId,
  claimId,
}: {
  projectId: string;
  claimId?: string;
}) {
  const base = "/api/projects/" + projectId + "/research",
    cache = useQueryClient();
  const [id, setId] = useState(""),
    [revision, setRevision] = useState(0),
    [locator, setLocator] = useState("");
  const catalog = useQuery({
    queryKey: [base, "sources"],
    queryFn: () => api<{ items: Source[] }>(base + "/sources"),
  });
  const src =
    catalog.data?.items.find((s) => s.source_id === id) ??
    catalog.data?.items[0];
  const version = revision || src?.version || 1;
  const read = useQuery({
    queryKey: [base, src?.source_id, version],
    enabled: !!src,
    queryFn: () =>
      api<{ source: Source; passages: Passage[] }>(
        base +
          "/sources/" +
          encodeURIComponent(src!.source_id) +
          "/versions/" +
          version,
      ),
  });
  const passage =
    read.data?.passages.find((p) => p.source.locator === locator) ??
    read.data?.passages[0];
  const capture = useMutation({
    mutationFn: (body: unknown) =>
      api<{ source: Source }>(base + "/sources", {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: (r) => {
      setId(r.source.source_id);
      setRevision(r.source.version);
      setLocator("");
      return cache.invalidateQueries({ queryKey: [base, "sources"] });
    },
  });
  const review = useMutation({
    mutationFn: (body: unknown) =>
      api(base + "/reviews", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () =>
      cache.invalidateQueries({ queryKey: ["project", projectId] }),
  });
  return (
    <section className="mt-6 space-y-4 rounded-lg border border-border p-4">
      <h2 className="text-lg font-semibold">Source passages</h2>
      <details>
        <summary>Import source text</summary>
        <form
          className="space-y-2 py-2"
          onSubmit={(e) => {
            e.preventDefault();
            const form = e.currentTarget;
            capture.mutate(Object.fromEntries(new FormData(form)), {
              onSuccess: () => form.reset(),
            });
          }}
        >
          <label>
            Original URL
            <input type="url" name="url" required className={field} />
          </label>
          <label>
            Source text
            <textarea name="text" required className={field} />
          </label>
          <Button disabled={capture.isPending}>Save source text</Button>
        </form>
      </details>
      {capture.error && <ErrorAlert error={capture.error} />}{" "}
      {catalog.error && <ErrorAlert error={catalog.error} />}
      {src && (
        <div className="grid gap-2 md:grid-cols-2">
          <label>
            Source
            <select
              className={field}
              value={src.source_id}
              onChange={(e) => {
                setId(e.target.value);
                setRevision(0);
                setLocator("");
              }}
            >
              {catalog.data?.items.map((s) => (
                <option value={s.source_id} key={s.source_id}>
                  {s.title}
                </option>
              ))}
            </select>
          </label>
          <label>
            Pinned version
            <input
              className={field}
              type="number"
              min="1"
              max={src.version}
              value={version}
              onChange={(e) => setRevision(Number(e.target.value))}
            />
          </label>
        </div>
      )}
      {read.data && (
        <SourcePermissions
          key={
            read.data.source.source_id +
            ":" +
            read.data.source.version +
            ":" +
            read.data.source.permitted_processing.join(",")
          }
          base={base}
          source={read.data.source}
        />
      )}
      {read.error && <ErrorAlert error={read.error} />}{" "}
      {read.data && !read.data.passages.length && (
        <p>No readable passages in this version.</p>
      )}
      {passage && (
        <>
          <label>
            Passage
            <select
              className={field}
              value={passage.source.locator}
              onChange={(e) => setLocator(e.target.value)}
            >
              {read.data?.passages.map((p) => (
                <option key={p.source.locator} value={p.source.locator}>
                  {p.source.locator}
                </option>
              ))}
            </select>
          </label>
          <blockquote className="max-h-64 overflow-auto whitespace-pre-wrap border-l-2 pl-3">
            {passage.text}
          </blockquote>
          {claimId && (
            <details>
              <summary>Review the selected claim against this passage</summary>
              <form
                className="space-y-2 py-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  review.mutate({
                    ...Object.fromEntries(new FormData(e.currentTarget)),
                    passage: passage.source,
                    claim_id: claimId,
                  });
                }}
              >
                <label>
                  Finding
                  <select name="verdict" className={field}>
                    <option value="insufficient">Insufficient evidence</option>
                    <option value="contradicts">Contradicts</option>
                    <option value="supports">Supports</option>
                  </select>
                </label>
                <label>
                  Review rationale
                  <textarea className={field} required name="rationale" />
                </label>
                <Button disabled={review.isPending}>Save passage review</Button>
              </form>
              {review.error && <ErrorAlert error={review.error} />}{" "}
              {review.isSuccess && (
                <p role="status">
                  Review saved for this claim and source version.
                </p>
              )}
            </details>
          )}
        </>
      )}
    </section>
  );
}
