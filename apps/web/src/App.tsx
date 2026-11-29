import { ensureSession } from "@/api/client";
import { Shell } from "@/components/shell";
import {
  BriefPage,
  DownloadsPage,
  EvidencePage,
  HandoffPage,
  HistoryPage,
  InputsPage,
  LearningRoute,
  OverviewPage,
  ProjectsPage,
  Release2Page,
  ReviewPage,
  RunsPage,
  ScenariosPage,
  SettingsPage,
} from "@/pages/app-pages";
import { useEffect, useState } from "react";
import { Navigate, Route, Routes, useParams } from "react-router-dom";

function HomeRedirect() {
  const stored = localStorage.getItem("venturelab-project");
  return <Navigate to={stored ? `/p/${stored}` : "/projects"} replace />;
}

function LegacyProjectRedirect({ suffix }: { suffix: string }) {
  const stored = localStorage.getItem("venturelab-project");
  const { projectId } = useParams();
  const id = projectId || stored;
  if (!id) {
    return <Navigate to="/projects" replace />;
  }
  return <Navigate to={`/p/${id}${suffix}`} replace />;
}

export default function App() {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    void ensureSession().then(() => setReady(true));
  }, []);
  if (!ready) {
    return <p className="p-6">Starting local session…</p>;
  }
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route path="/" element={<HomeRedirect />} />
        <Route path="/projects" element={<ProjectsPage />} />
        <Route path="/projects/new" element={<ProjectsPage creating />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/settings/connections" element={<SettingsPage />} />
        <Route path="/release-2" element={<Release2Page />} />
        <Route path="/learning" element={<LearningRoute />} />
        <Route path="/p/:projectId" element={<OverviewPage />} />
        <Route path="/p/:projectId/brief" element={<BriefPage />} />
        <Route path="/p/:projectId/inputs" element={<InputsPage />} />
        <Route path="/p/:projectId/runs" element={<RunsPage />} />
        <Route path="/p/:projectId/runs/:runId" element={<RunsPage />} />
        <Route path="/p/:projectId/runs/:runId/tasks/:taskId/handoff" element={<HandoffPage />} />
        <Route path="/p/:projectId/scenarios" element={<ScenariosPage />} />
        <Route path="/p/:projectId/evidence" element={<EvidencePage />} />
        <Route path="/p/:projectId/review" element={<ReviewPage />} />
        <Route path="/p/:projectId/downloads" element={<DownloadsPage />} />
        <Route path="/workspace" element={<LegacyProjectRedirect suffix="/brief" />} />
        <Route path="/finance" element={<LegacyProjectRedirect suffix="/scenarios" />} />
        <Route path="/deliverables" element={<LegacyProjectRedirect suffix="/downloads" />} />
        <Route path="/runs" element={<LegacyProjectRedirect suffix="/runs" />} />
        <Route path="/evidence" element={<LegacyProjectRedirect suffix="/evidence" />} />
        <Route path="/review" element={<LegacyProjectRedirect suffix="/review" />} />
      </Route>
    </Routes>
  );
}
