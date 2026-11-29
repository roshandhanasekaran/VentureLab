# VentureLab dashboard

The project workspace and public product benchmarks use the React application in `apps/web`, the root pnpm lockfile, one router and one theme preference. The project-independent **Product benchmarks** link opens `/benchmarks`. The project selector, workflow history and evidence library continue to use project records.

## Routes and data

| Location | Content |
| --- | --- |
| `/projects`, `/p/:projectId/…` | Projects, runs, assumptions, sources and deliverables |
| `/history` | Saved project runs and comparisons of their original inputs |
| `/benchmarks` | Benchmark overview, saved run selector and local rerun |
| `/benchmarks/products`, `/benchmarks/products/:id` | Product search, calculations, source locations and reported outcomes |
| `/benchmarks/financials` | Original-currency comparisons and an editable CATALYST customer scenario |
| `/benchmarks/evidence`, `/benchmarks/checks` | Publication references, disagreements, unknowns, controlled trials and CSV export |

The feature lives in `apps/web/src/features/benchmarks/`. Vite includes the public snapshot from `dashboard/public/benchmarks.json` as a versioned asset. Historical hash bookmarks such as `/#/products/apple-iphone` open the corresponding product in the shared router.

## Run locally

From the repository root, use the package-manager version in `package.json`.

```sh
pnpm install --frozen-lockfile
pnpm --dir apps/web build
uv run --frozen venturelab serve
```

Open `http://127.0.0.1:8000/benchmarks`. **Run benchmarks** executes the fixed cases and saves a completed run in `benchmarks.sqlite` under the configured data directory. Previous runs stay accessible by ID. The host applies its local session and origin checks on writes. The standalone command `venturelab dashboard` also supports its original loopback HTTP aliases. Build its distribution with `pnpm --dir dashboard build`.

| Benchmark endpoint | Response |
| --- | --- |
| `GET /api/benchmarks/v1/health` | Service identity and the portal's session requirement |
| `GET /api/benchmarks/v1/latest` | Latest completed dataset |
| `GET /api/benchmarks/v1/runs` | Snapshot IDs and UTC creation times |
| `POST /api/benchmarks/v1/runs` | Metadata for a newly completed snapshot |
| `GET /api/benchmarks/v1/runs/:id` | Immutable dataset for the requested run |

## Distribute a public snapshot

`pnpm --dir dashboard build:snapshot` builds the public viewer into `dashboard/dist/`. It needs no API, credentials or project session. Publish that directory to a static host. The build emits directory indexes for the benchmark sections and each archived product, so direct product links also work on servers without a history rewrite. For deployments beneath a URL prefix, set Vite's base when building the canonical application.

```sh
VITE_BENCHMARK_SNAPSHOT_ONLY=true pnpm --dir apps/web exec vite build --base=/research/
```

## Acceptance checks

The browser tests in `apps/web/e2e/benchmark-workbench.spec.ts` exercise saved-run selection, reruns, CSV exports, product deep links, a missing project API and mobile navigation. `run-history.spec.ts` exercises explicit project consent, pause/resume, cancellation during a disconnected event stream and frozen-brief comparison. The assumptions browser test exercises new versions, recalculation and reopening the original financial result. The backend tests in `tests/test_portal_benchmarks.py` and `tests/test_benchmark_service.py` check stored snapshot compatibility, session enforcement, failures, concurrent saves and asset errors.
