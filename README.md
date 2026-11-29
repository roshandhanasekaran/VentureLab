# VentureLab

VentureLab is a commercialisation research workbench. Its product dashboard compares 15 real products against public filings, field measurements, fuel-economy ratings, shipment guidance and crowdfunding records. The Python core also runs twelve versioned skills in a separate fictional building-controls exercise. A second React app under `apps/web` reads that core through a local FastAPI service. Paid model APIs stay off. [Documentation and repository map](docs/README.md)

The fictional case is not Cambridge's Smarter Thermostats project and it is not a real venture. The project workbench marks it **DEMO / FIXTURE**.

## Open the product dashboard

Install uv and pnpm, then run these commands from the repository root.

```sh
uv sync --locked --extra dashboard
pnpm --dir dashboard install --frozen-lockfile
pnpm --dir dashboard build
uv run --frozen venturelab dashboard
```

Open **http://127.0.0.1:8765**. The local dashboard saves completed runs to SQLite so you can rerun the calculations and reopen a previous result. The Products, Financials, Evidence and Checks pages use the same figures as the command line. Read the [15-product report](docs/product-benchmarks.md) for the sources, field conditions and forecast cutoffs.

To run every comparison and its controlled trials, or inspect just one case:

```sh
uv run --frozen venturelab benchmarks
uv run --frozen venturelab benchmarks --case dropbox
```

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

The project workbench also needs Node.js 22.23 and pnpm 10.33.4. It lives in `apps/web` and does not replace the product dashboard under `dashboard/`.

```sh
pnpm install --frozen-lockfile
uv run venturelab serve
pnpm --dir apps/web dev
```

Open http://127.0.0.1:5173 and choose **Load fictional case**. `venturelab serve` binds to loopback and does not call a paid API.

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
