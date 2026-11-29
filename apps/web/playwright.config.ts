import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig, devices } from "@playwright/test";

const root =
  process.env.VENTURELAB_E2E_DATA ||
  mkdtempSync(join(tmpdir(), "venturelab-e2e-"));

function localPort(value: string | undefined, fallback: number): number {
  const port = Number(value || fallback);
  if (!Number.isInteger(port) || port < 1 || port > 65535)
    throw new Error("Expected a TCP port");
  return port;
}
const apiPort = localPort(process.env.VENTURELAB_E2E_BACKEND_PORT, 8000);
const webPort = localPort(process.env.VENTURELAB_E2E_FRONTEND_PORT, 5173);
const backend = "http://127.0.0.1:" + apiPort;
const frontend = "http://127.0.0.1:" + webPort;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  workers: 1,
  use: {
    ...devices["Desktop Chrome"],
    launchOptions: {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
    },
    baseURL: frontend,
  },
  webServer: [
    {
      command: "uv run --locked venturelab serve",
      cwd: "../..",
      env: {
        ...process.env,
        VENTURELAB_DATA_ROOT: root,
        VENTURELAB_BIND_PORT: String(apiPort),
        VENTURELAB_CORS_ORIGINS: [backend, frontend].join(","),
        VENTURELAB_PAID_API_ENABLED: "false",
        VENTURELAB_RESEARCH_LIVE: "false",
        VENTURELAB_JUDGMENTS: "off",
        VENTURELAB_APP_DB: join(root, "app.sqlite"),
        VENTURELAB_SESSION_SECRET_FILE: join(root, "session.secret"),
      },
      url: backend + "/api/health",
      reuseExistingServer: process.env.VENTURELAB_E2E_REUSE === "1",
      timeout: 120_000,
    },
    {
      command: `node_modules/.bin/vite build --outDir "$VENTURELAB_E2E_DIST" --emptyOutDir && node_modules/.bin/vite preview --outDir "$VENTURELAB_E2E_DIST" --host 127.0.0.1 --port ${webPort} --strictPort`,
      env: {
        ...process.env,
        VENTURELAB_DEV_API_ORIGIN: backend,
        VENTURELAB_E2E_DIST: join(root, "frontend"),
      },
      url: frontend,
      reuseExistingServer: process.env.VENTURELAB_E2E_REUSE === "1",
      timeout: 120_000,
    },
  ],
});
