import { SkillsPage } from "@/pages/skills";
import {
  ProjectLearning,
  Discovery,
  Signals,
  Organisations,
} from "@/pages/project-research";
import { ensureSession } from "@/api/client";
import { Shell } from "@/components/shell";
import {
  BriefPage,
  DownloadsPage,
  EvidencePage,
  HandoffPage,
  HistoryPage,
  InputsPage,
  OverviewPage,
  ProjectsPage,
  ReviewPage,
  RunsPage,
  ScenariosPage,
  SettingsPage,
} from "@/pages/app-pages";
import { lazy, Suspense, useEffect, useState } from "react";
import {
  Link,
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
  useParams,
} from "react-router-dom";

const Benchmarks = lazy(() => import("@/features/benchmarks/Benchmarks"));

function HomeRedirect() {
  const { hash } = useLocation();
  const legacy =
    /^#\/(overview|products|financials|evidence|checks)(?:\/([^/]+))?\/?$/.exec(
      hash,
    );
  if (legacy)
    return (
      <Navigate
        replace
        to={
          legacy[1] === "overview"
            ? "/benchmarks"
            : "/benchmarks" + hash.slice(1)
        }
      />
    );
  if (
    import.meta.env.VITE_BENCHMARK_SNAPSHOT_ONLY === "true" ||
    import.meta.env.VITE_BENCHMARK_HOME === "true"
  )
    return <Navigate replace to="/benchmarks" />;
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

function ProjectSession() {
  const [ready, setReady] = useState(false);
  const [error, setError] = useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    let active = true;
    void ensureSession().then(
      () => {
        if (active) setReady(true);
      },
      () => {
        if (active) setError(true);
      },
    );
    return () => {
      active = false;
    };
  }, [attempt]);
  if (error)
    return (
      <div className="p-6" role="alert">
        <p>Could not start the local project session.</p>
        <button
          onClick={() => {
            setError(false);
            retry(attempt + 1);
          }}
        >
          Retry
        </button>{" "}
        · <Link to="/benchmarks">Open public benchmarks</Link>
      </div>
    );
  if (!ready) {
    return <p className="p-6">Starting local session…</p>;
  }
  return <Outlet />;
}

export default function App() {
  const { hash, pathname } = useLocation();
  if (
    pathname === "/benchmarks" &&
    /^#\/(overview|products|financials|evidence|checks)(?:\/[^/]+)?$/.test(hash)
  ) {
    return (
      <Navigate
        replace
        to={
          hash === "#/overview" ? "/benchmarks" : "/benchmarks" + hash.slice(1)
        }
      />
    );
  }
  return (
    <Routes>
      <Route path="/" element={<HomeRedirect />} />
      <Route element={<Shell />}>
        <Route
          path="/benchmarks/*"
          element={
            <Suspense fallback={<p role="status">Loading benchmarks…</p>}>
              <Benchmarks />
            </Suspense>
          }
        />
      </Route>
      <Route element={<ProjectSession />}>
        <Route element={<Shell />}>
          <Route path="/projects" element={<ProjectsPage />} />
          <Route path="/skills" element={<SkillsPage />} />
        <Route path="/projects/new" element={<ProjectsPage creating />} />
          <Route path="/history" element={<HistoryPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/settings/connections" element={<SettingsPage />} />
          <Route
            path="/release-2"
            element={<LegacyProjectRedirect suffix="/signals" />}
          />
          <Route
            path="/learning"
            element={<LegacyProjectRedirect suffix="/learning" />}
          />
          <Route path="/p/:projectId" element={<OverviewPage />} />
          <Route path="/p/:projectId/learning" element={<ProjectLearning />} />
          <Route path="/p/:projectId/discovery" element={<Discovery />} />
          <Route path="/p/:projectId/signals" element={<Signals />} />
          <Route
            path="/p/:projectId/organisations"
            element={<Organisations />}
          />
          <Route path="/p/:projectId/brief" element={<BriefPage />} />
          <Route path="/p/:projectId/inputs" element={<InputsPage />} />
          <Route path="/p/:projectId/runs" element={<RunsPage />} />
          <Route path="/p/:projectId/runs/:runId" element={<RunsPage />} />
          <Route
            path="/p/:projectId/runs/:runId/tasks/:taskId/handoff"
            element={<HandoffPage />}
          />
          <Route path="/p/:projectId/scenarios" element={<ScenariosPage />} />
          <Route path="/p/:projectId/evidence" element={<EvidencePage />} />
          <Route path="/p/:projectId/review" element={<ReviewPage />} />
          <Route path="/p/:projectId/downloads" element={<DownloadsPage />} />
          <Route
            path="/workspace"
            element={<LegacyProjectRedirect suffix="/brief" />}
          />
          <Route
            path="/finance"
            element={<LegacyProjectRedirect suffix="/scenarios" />}
          />
          <Route
            path="/deliverables"
            element={<LegacyProjectRedirect suffix="/downloads" />}
          />
          <Route
            path="/runs"
            element={<LegacyProjectRedirect suffix="/runs" />}
          />
          <Route
            path="/evidence"
            element={<LegacyProjectRedirect suffix="/evidence" />}
          />
          <Route
            path="/review"
            element={<LegacyProjectRedirect suffix="/review" />}
          />
        </Route>
      </Route>
    </Routes>
  );
}
