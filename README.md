# VentureLab

VentureLab is a local commercialisation research workbench. One React dashboard connects project briefs, research evidence, commercial assumptions, financial scenarios, reports and saved runs. It also includes a benchmark lab with 15 real products. The fictional building-controls project is labelled **DEMO / FIXTURE** throughout. Paid model calls are disabled by default.

## Open the product dashboard

Install Python 3.11 or newer, uv, Node.js 22.23 or newer and pnpm 10.33.4. From the repository root run:

```sh
uv sync --locked --extra graph
pnpm install --frozen-lockfile
pnpm --dir apps/web build
uv run --locked venturelab serve
```

Open [Projects](http://127.0.0.1:8000/projects) to create a project or load the fictional case. The [benchmark lab](http://127.0.0.1:8000/benchmarks) shows the published figures, assumptions, calculation differences and saved evaluations. Install LibreOffice Calc, Writer and Impress plus Poppler to verify actual spreadsheet calculation and document previews.

To run the comparisons and controlled trials from the command line:

```sh
uv run --locked venturelab benchmarks
uv run --locked venturelab benchmarks --case dropbox
```

See the [workbench guide](docs/workbench-guide.md), [15-product report](docs/product-benchmarks.md), [folder map](docs/README.md) and [release acceptance record](BUILD_STATUS.md).

## Collaboration

This repository is intended for development with human contributors and AI coding assistants, including Codex and Grok. Keep credentials and secrets out of version control; use environment variables and repository secrets instead.

The product plan is [docs/VENTURELAB_IMPLEMENTATION_PLAN.md](docs/VENTURELAB_IMPLEMENTATION_PLAN.md).

## Core

Install Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```sh
uv sync --locked --extra graph
uv run --frozen venturelab doctor
uv run --frozen venturelab skills list
uv run --frozen venturelab --log-json graph-demo
uv run --frozen venturelab history --run-id building-controls-graph-v1 --stage publish
uv run --frozen venturelab demo
uv run --frozen pytest -q
```

The case reports £2,400 in first-year customer benefit under the fictional assumptions. The graph writes business records to `data/venturelab.sqlite` and execution checkpoints to `data/checkpoints.sqlite`. Running it again reopens the same case. Use `--run-id ID` for a separate case. The original ten-stage `venturelab demo` also runs with a base installation. Both examples operate locally after installation.

That pytest command checks the Python package. If `apps/web/dist` is missing, the frontend secret scan skips and says so. A skip is not a pass. Build the dashboard first when you want that scan to run, and set `VENTURELAB_REQUIRE_DIST=1` in CI so a missing bundle fails.

The dashboard service uses `data/venturelab-app.sqlite` unless `VENTURELAB_APP_DB` points somewhere else. The CLI database and the dashboard database are separate by default. A test also initialises both schemas on one file.

To run an individual skill with your own JSON, use the [skills guide](docs/skills.md). For human decisions, safe restart and operational logging, follow the [operations guide](docs/operations.md). The [Astra handoff](BUILD_STATUS.md), [architecture](docs/architecture.md), [API contract](docs/api-contract.md), [research decisions](docs/research-decisions.md) and [responsibility map](docs/astra-coverage.md) are the integration points. `uv run --frozen venturelab schemas` prints the current JSON schemas.

## Dashboard

For frontend development, leave the API running and start `pnpm --dir apps/web dev` in a second terminal. The [operating guide](docs/operations.md) covers local history, recovery and backups. The [integration acceptance record](BUILD_STATUS.md) distinguishes local, mocked and live capabilities.

Frontend checks, in this order:

```sh
pnpm --dir apps/web test
VITE_SECRET_CANARY=vl-canary-vite-value \
  XAI_API_KEY=vl-canary-xai-secret-value \
  GROK_ROUTINE_WEBHOOK_SECRET=vl-canary-webhook-secret \
  CROSSREF_MAILTO=vl-canary-mailto@example.com \
  pnpm --dir apps/web build
VENTURELAB_REQUIRE_DIST=1 uv run --frozen pytest -q
pnpm --dir apps/web exec playwright test
```

Build the project workbench before the secret scan inside pytest, because that scan reads `apps/web/dist`. The build is given fake secrets so the bundle scan can prove those strings are absent. The workbench does not read `import.meta.env` secrets into the client.

## Implementation plan

Read the complete [VentureLab implementation plan for Grok](docs/VENTURELAB_IMPLEMENTATION_PLAN.md).
