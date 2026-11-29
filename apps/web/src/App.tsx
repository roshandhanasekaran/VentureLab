import { api, ensureSession, type Capabilities, type Project } from "@/api/client";
import { Shell } from "@/components/shell";
import {
  Deliverables,
  Evidence,
  Finance,
  HistoryPage,
  LearningPage,
  Overview,
  Placeholder,
  ProjectsPage,
  Review,
  Runs,
  SettingsPage,
  Signals,
  Workspace,
} from "@/pages/screens";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Route, Routes } from "react-router-dom";

export default function App() {
  const [ready, setReady] = useState(false);
  const [projectId, setProjectId] = useState<string>("");
  useEffect(() => {
    void ensureSession().then(() => setReady(true));
  }, []);
  const projects = useQuery({
    queryKey: ["projects"],
    enabled: ready,
    queryFn: () => api<{ projects: Project[] }>("/api/projects"),
  });
  const capabilities = useQuery({
    queryKey: ["capabilities"],
    enabled: ready,
    queryFn: () => api<Capabilities>("/api/capabilities"),
  });
  const list = projects.data?.projects ?? [];
  const selected = list.find((item) => item.id === projectId) ?? list[0];
  const history = useQuery({
    queryKey: ["history", selected?.id],
    enabled: ready && Boolean(selected?.id),
    queryFn: () =>
      api<{ runs: { data_class: string; demo_label: string | null }[] }>(
        `/api/history?project_id=${selected?.id}`,
      ),
  });
  const fixtureRun = Boolean(
    history.data?.runs.some((run) => run.data_class === "fixture" || run.demo_label === "DEMO / FIXTURE"),
  );

  if (!ready) {
    return <p className="p-6">Starting local session…</p>;
  }

  return (
    <Shell
      projects={list}
      project={selected}
      onProject={setProjectId}
      capabilities={capabilities.data}
      fixtureRun={fixtureRun}
    >
      <Routes>
        <Route path="/" element={<Overview projectId={selected?.id} />} />
        <Route path="/projects" element={<ProjectsPage onProject={setProjectId} />} />
        <Route path="/workspace" element={<Workspace projectId={selected?.id} />} />
        <Route path="/runs" element={<Runs projectId={selected?.id} />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/evidence" element={<Evidence projectId={selected?.id} />} />
        <Route path="/finance" element={<Finance projectId={selected?.id} />} />
        <Route path="/deliverables" element={<Deliverables projectId={selected?.id} />} />
        <Route path="/review" element={<Review projectId={selected?.id} />} />
        <Route path="/signals" element={<Signals projectId={selected?.id} capabilities={capabilities.data} />} />
        <Route path="/settings" element={<SettingsPage capabilities={capabilities.data} />} />
        <Route
          path="/organisations"
          element={<Placeholder title="Organisations" body="Consortium records are release 2. Stored relationships stay available through the API." />}
        />
        <Route
          path="/customers"
          element={<Placeholder title="Customer discovery" body="Simulated interviews are not real evidence. This screen is release 2." />}
        />
        <Route path="/learning" element={<LearningPage />} />
      </Routes>
    </Shell>
  );
}
