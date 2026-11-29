import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  use: {
    ...devices["Desktop Chrome"],
    baseURL: "http://127.0.0.1:5173",
  },
  webServer: [
    {
      command: "mkdir -p /tmp/venturelab-playwright-data && uv run venturelab serve",
      cwd: "../..",
      env: {
        ...process.env,
        VENTURELAB_DATA_ROOT: "/tmp/venturelab-playwright-data",
        VENTURELAB_APP_DB: "/tmp/venturelab-playwright-data/venturelab-app.sqlite",
        VENTURELAB_CHECKPOINT_DB: "/tmp/venturelab-playwright-data/checkpoints.sqlite",
        VENTURELAB_SESSION_SECRET_FILE: "/tmp/venturelab-playwright-data/session.secret",
      },
      url: "http://127.0.0.1:8000/api/health",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      command: "pnpm dev --host 127.0.0.1 --port 5173",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
  ],
});
