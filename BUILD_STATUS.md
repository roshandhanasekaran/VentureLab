# VentureLab build status

## Integrated workbench · PR #8

The release branch brings PRs #1–#7 together. Open the project and benchmark workspaces in the same React application. Project runs share a persistent workflow and a single task history. Each run pins the project brief, assumptions and permitted source versions. The original plans and earlier branch results are preserved below. [Integration PR](https://github.com/roshandhanasekaran/VentureLab/pull/8)

| Area | Where to inspect the implementation and verification |
| --- | --- |
| Runs, skills, research branches, recovery and history | [Canonical workflow integration](docs/dashboard-convergence.md), [HTTP and concurrency tests](tests/api/test_project_runtime.py), [worker kill and restart](tests/test_local_worker_recovery.py) |
| Research sources, review and permissions | [Project evidence](docs/project-evidence.md), [research API tests](tests/api/test_project_evidence.py) |
| Curriculum, discovery and skill advice | [Project learning and interview tests](tests/api/test_project_learning.py), [skill advice tests](tests/api/test_skill_advice.py) |
| Financial models and checked editable outputs | [Reference cases](docs/finance-reference-cases.md), [Office verification](docs/office-exports.md), [download the verified fictional example](docs/examples/fictional-building-controls.zip) |
| Fifteen real-product studies, hidden outcomes and missing figures | [Case results, sources and limitations](docs/product-benchmarks.md), [desktop](docs/screenshots/portal-benchmarks-1440.png) and [mobile](docs/screenshots/portal-benchmarks-390.png) views |
| Provider execution and cost accounting | [Bounded xAI worker](docs/xai-worker.md), [Jev replay and pricing limits](docs/JEV.md). External provider transports are replaced in automated tests. |
| Local installation, backup and restore | [Startup](README.md#open-the-product-dashboard), [operations](docs/operations.md), [backup integrity tests](tests/test_data_backup.py) |

The public-data pilot imported a freshly downloaded DOE/EPA source through the project API and reproduced the Prius rating from its city and highway values. Direct guarded requests to the Hacker News endpoint and IANA could not connect from this host. Account-bound provider checks used controlled transports. [Public-data results](docs/product-benchmarks.md#integrated-workbench-acceptance-29-november-2026) · [Native routine guide](docs/native-routine.md)

**Release verification.** The production frontend builds with TypeScript and Vite. All 24 frontend unit tests and seven production Chromium journeys passed. Axe scanned 11 workbench screens at desktop, tablet and mobile widths and reported zero serious or critical violations. The generated OpenAPI contract covers 78 paths and 40 schema definitions and reproduces byte-for-byte. The fictional workbook passed 85 baseline and 85 changed-input comparisons in LibreOffice, and both rendered previews passed inspection. The [GitHub checks](https://github.com/roshandhanasekaran/VentureLab/pull/8/checks) contain the Python, browser and accessibility runs for the PR head.

### Operating limits and reproducible checks

The [workbench guide](docs/workbench-guide.md) covers the real user journey. A [single-host performance run](docs/workbench-performance.md) used 1,000 projects, 12,000 claims and 60 runs in the focus project. The [recovery test](tests/test_data_backup.py) backed up the fictional case, moved the original directory aside, started a restored installation, verified every artifact hash and reproduced the model through its authenticated finance endpoint.

`python scripts/verify_core.py --python 3.12` checks a clean locked environment, installs the built wheel separately and executes all twelve examples, all product comparisons and the checkpointed LangGraph workflow. The default suite excludes its explicitly opt-in live Hacker News check. Ordinary tests make no paid model calls. Live xAI requires verified model limits, costs, credentials and project grants. The native routine also needs an operator-verified URL and return path. The current Jev SDK cannot establish a hard billable ceiling, so the spending guard blocks paid Jev dispatch.

The Python dependency audit reported no known advisories for the packages it could check. It excluded the local VentureLab project. The pnpm registry audit reported no advisories among the 610 resolved dependencies on the release branch. GitHub separately reported six Dependabot alerts on the old default branch; this checkout's GitHub integration cannot read the alert details.

## Earlier branch acceptance · PR #5

Builder owns the single product shell in `apps/web/`. The 15-product lab moves into its global Benchmarks section. Astra supplies a mountable benchmark API that preserves existing snapshot IDs. At cutover the project planner will submit a frozen plan to the core workflow, which owns execution and run status. The portal migration and skills corrections are still open on their respective PRs. [Integration decisions](docs/astra-integration-decisions.md) · [Dashboard cutover](docs/dashboard-convergence.md) · [Skills review at c4fd41b](https://github.com/roshandhanasekaran/VentureLab/pull/3#pullrequestreview-6102237085)

The recovery acceptance test kills a Linux worker with an hour left on its lease. Restart retries the interrupted stage, preserves its completed predecessor and reopens the final snapshot. A separate killed-worker test preserves the outstanding provider dispatch and its budget hold. The finance bridge independently reconciles the commercial 12-site, 24-month forecast and the plan’s 60-site first year. [Recovery checks](tests/test_local_worker_recovery.py) · [Finance checks](tests/test_commercial_finance_bridge.py) · [Reference figures](docs/finance-reference-cases.md)

At `15c941e`, clean installations passed all 288 Python tests on each of Python 3.11, 3.12 and 3.13. Each installed wheel ran 12 packaged examples, 15 product benchmarks and the persisted graph. Nine frontend tests, TypeScript and the production benchmark build passed. A combined HTTP check with Builder’s `1b6ca79` mounted the real benchmark router in the workbench, created a project run and a benchmark run, and reopened both after restart. The two APIs rejected each other’s run IDs. The integrated browser routes still await the frontend port.

### Cross-branch acceptance before Jev wiring

A disposable combination of the core at `d4c57c6` and Skills at `c4fd41b` passed 359 tests, including the upgrade from main. A separate funding exercise still counted a duplicated £2,500 receipt as £5,000 of committed cash. Skills sign-off remains pending. Research at `2f6ecb1` deferred Jev calls to the shared module. The Jev parent at `a3dc13f` passed 298 offline tests. Its companion fix at `dc3254e` passed 300, including model mismatch and smoke-ledger persistence. Automatic paid dispatch still needs replay protection, per-run task identity and a verified price ceiling. [Jev review](https://github.com/roshandhanasekaran/VentureLab/pull/6#pullrequestreview-6102240151) · [Companion fix](https://github.com/roshandhanasekaran/VentureLab/pull/7)

Git merge previews identified overlapping files before any product wiring. Builder at `5abebb3` overlaps with Curriculum at `b865419` in test setup and the Python lockfile, Research in environment settings, build status and CLI, and Jev in CI and dependency files. Research and Jev also both edit the documentation index. Reconcile the dependency declarations and regenerate the lockfile when combining those branches.

## Product benchmarks and dashboard · 29 November 2026

The installed CLI ran 15 public product cases through the registered numerical review skill. Among 34 comparisons, six numerical reconstructions matched exactly and fifteen agreed within the source precision. Four campaign goals and five retrospective forecasts differed from their outcomes. Four campaigns had no disclosed net payout. Eight controlled trials passed, including altered calculations, missing evidence and deliberately withheld target figures. The Nintendo shipment claim still calls for passage review.

The React dashboard reads these results on Overview, Products, Financials, Evidence and Checks. The local FastAPI service recomputes the cases and keeps each completed run in SQLite. An HTTP smoke test created two distinct runs, retrieved both snapshots and matched the figures. The hosted edition reads a saved public-data run. [Product results and source links](docs/product-benchmarks.md) · [Run the dashboard](README.md#open-the-product-dashboard)

Locked Linux builds on Python 3.11.18, 3.12.14 and 3.13.5 each passed **276 tests** with zero failures and skips. Each build also installed the base wheel, executed all 15 real-product cases and 12 packaged skills, installed the graph extra and reopened the completed example. The dashboard's reference JSON is compared with the real CLI output in the Python suite.

The frozen pnpm install, TypeScript check, production build and all **nine frontend tests** passed. The CATALYST chart was exercised at 1,200-pixel and 390-pixel viewport widths. At the historical tariff its annual gross savings are $42,426.48. The dashboard uses the same cent rounding as the Python model, so its ten-year energy-only net is $257,640.80 under the displayed assumptions. NREL's lifecycle study reports payback in year five. The different timing and cost treatment remain visible.

## Astra handoff · 29 November 2026

The installed Python package runs the fictional Predictive Building Controls case through **14 workflow stages using 12 versioned skills**. LangGraph runs the work and persists its execution position. SQLite stores task inputs, accepted results, human decisions and the financial model. The publisher produces a draft decision packet that carries its evidence gaps. The original ten-stage example also remains available.

Start with the [folder map](docs/README.md), [responsibility map for all 34 areas](docs/astra-coverage.md), [12 skill procedures and worked examples](docs/skills.md) or [logging and recovery guide](docs/operations.md).

| Astra assignment | Delivered | Acceptance evidence |
| --- | --- | --- |
| Architecture, shared contracts and trust boundaries | Single-host writer model, versioned strict Pydantic records, JSON Schema export, processing grants and API/worker interfaces | Contract tests cover identity, units, UTC timestamps, versions, schema exports and tool ceilings. |
| Workflow and recovery | Real LangGraph worker with SQLite checkpoints, four research branches in the commercial profile, a three-worker concurrency limit, joins, human decisions and bounded repair | Real child processes exit after simulated provider delivery and after business commit. Restart recovers the receipt or committed output. Tests count one submission per task and verify settled charges and terminal replay. |
| Skills and logging | Twelve packaged procedures, role and hash checks, scoped local tools, committed workflow events and JSON logging | All twelve execute from an installed wheel. Tests enforce tool bounds, reject modified procedures, check rollback and log redaction, and monitor outbound connection attempts with tracing enabled in the environment. |
| Native and API execution boundaries | Task ZIP export, authenticated-scope native JSON import, stale-input receipts, atomic paid dispatch gate and Responses normalization | Native export/import advances a real task. Synthetic provider replies exercise refusal, incomplete output, missing charges, and recovery of a verified result after a record write fails. |
| Cost enforcement | Default-deny, integer USD ticks, run and UTC-month reservations, one dispatch grant per intent and trusted receipt reconciliation | Independent workers compete for the last budget and concurrency slot. Unknown charges retain holds. Month rollover rechecks the cap. |
| Research and version history | Passage-bound adjudication, independent origin counting, retrieval evaluation, scoped TAM/SAM/SOM, versioned assumptions, dependent outputs and historical approvals | False locators, changed scope, reposts, cross-project records, concurrent version edits, restore and transitive staleness. |
| Financial core | Customer ROI and payback, scenarios, 24-month cohort model, revenue recognition, receipts, working capital and funding shortfall | The customer reference gives £2,400 first-year benefit and 20% ROI. The independent 60-site vendor reference gives a £33,300 operating loss and £98,700 positive operating cash movement. Month-13 renewal and expiry both reconcile. |
| Release and integration review | Locked installation, CLI, wheel, populated-schema migration, database restore check and independent acceptance tests | See the reproducible commands below, the [architecture](docs/architecture.md), [API contract](docs/api-contract.md) and [analytical decisions](docs/research-decisions.md). |

### Reproduce the checks

The preceding core release at `d0e097f` passed 180 tests on each interpreter. The expanded product-dashboard release results appear above.

One CLI run emitted 29 committed workflow events for 14 stages. A second invocation returned the same snapshot at sequence 29 and emitted zero new events. The fixture completed with zero DNS or network connection attempts observed in the graph privacy test. Provider recovery used counted synthetic requests and made zero paid calls.

The checked commercial scenario limits deployment to 12 sites. Independent arithmetic reconciles 189 site-months to a £89,630 peak cash need over 24 months, or £119,630 to preserve a £30,000 cash buffer. These are fictional planning inputs. The draft packet retains the gaps in demand and field performance evidence.

```sh
python scripts/verify_core.py --python 3.12
uv sync --locked --extra graph
uv run --frozen venturelab --log-json graph-demo
uv run --frozen venturelab history --run-id building-controls-graph-v1 --stage funding
```

The suite uses fictional records, independent numeric expectations, real SQLite files, competing workers, subprocesses and synthetic provider receipts. The native importer accepts a bounded UTF-8 JSON envelope. Artifact/claim references require a trusted record writer in the same transaction. The API coordinator supports one bounded provider request per workflow task. Future tool-enabled or multi-call agents require a versioned extension and their own cost and replay tests.

### Grok build queue

| Order | Owner and deliverable | Acceptance gate |
| --- | --- | --- |
| 1 | Extend the local benchmark service and React workspace to general user projects and commercialisation runs | Create two projects, admit a run, display real workflow events, refresh and inspect pinned inputs and saved numbers after restart. Enforce authenticated project scope at each HTTP entry point. |
| 2 | Research and Artifacts integrate permitted document ingestion, full result bundles, scenarios, XLSX, DOCX and PPTX | Open evidence at the original passage. Recalculate a formula workbook in Calc, perturb an input, reconcile numbers with the pinned model and inspect the rendered output. |
| 3 | Research and Commercial connect live source adapters, social imports, consortium edges and customer discovery | Demonstrate a permitted source and a blocked source. Preserve dates, roles, upstream origin and processing grants. |
| 4 | Backend connects the native routine transport and a live xAI adapter to the existing LangGraph worker | Verify actual account capabilities, disable SDK retries, enforce a priced request ceiling and reconcile an authorised receipt. Keep ordinary CI on fixtures. |
| 5 | Build Lead and QA finish learning, presentation, UI, backup/restore for files, accessibility and delivery | Run the full application acceptance journey from a fresh install, supply checked artifacts and capture browser evidence. |

For an escalation include the commit, run/task IDs, mode, exact input versions, redacted event sequence, expected invariant and smallest reproducing test. The [capability report](capability_report.json) records what was observed in the Codex environment. Account-side settings and future Grok integration work have separate verification gates.

## Grok dashboard · 29 November 2026

Rebased onto Astra's core. The dashboard and FastAPI service call that core for customer and vendor figures. Paid APIs stay disabled. The fictional case is labelled DEMO / FIXTURE in the header, the record, and download headers.

This environment is a Cursor cloud agent, not native Grok Bot. The Codex observations and this environment are both in [capability_report.json](capability_report.json). They disagree on LibreOffice because the machines differ. LibreOffice was not installed here, so workbook recalculation and PDF preview are `not_run`, not passed. Optional `api` and `research` extras are not in the default install (`langgraph`, `trafilatura`, and `openai` do not import).

### Commands run here

| Command | Result |
| --- | --- |
| `uv sync --locked` | Installed the locked environment, including FastAPI on top of Astra's package. |
| `uv run ruff check src tests` | All checks passed. |
| `uv run pytest -q` | 155 passed, including Astra's suite and the dashboard API tests. |
| `uv run pip-audit` | No known vulnerabilities. The local `venturelab` distribution is not on PyPI, so pip-audit skipped that name. |
| `pnpm --dir apps/web test` | 3 passed (DEMO / FIXTURE badge). |
| `pnpm --dir apps/web build` | Typecheck and Vite build completed. |
| `pnpm --dir apps/web exec playwright test` | 1 passed. The fictional case shows DEMO / FIXTURE and Paid API off. Axe reported no serious or critical violations at 1440px. Screenshots: `docs/screenshots/`. |

Dashboard commits on `cursor/venturelab-foundation-67b4`: `489a7ea` adds the UI and API, and `5c43e71` points that API at Astra's finance and workflow. This status note is a later docs commit. It is not Astra's `7f916de`.

### Section 23 rows touched by this slice

| Check | Status |
| --- | --- |
| Clean setup, paid API off, fixture dashboard | passed — pytest and Playwright |
| Two projects survive restart | The older test reopens the app with a second TestClient in the same process. `tests/api/test_durability.py` now also starts a separate Python process, exits, and reads the project back. |
| Duplicate import and conflicting duplicate | passed — `tests/api/test_release.py` |
| Stale input hash quarantined | passed — same file |
| Event replay without duplicating the cursor | Partial. History polling uses `after_seq`. The SSE test sends `Last-Event-ID` and checks that id is not repeated. That is one response, not a dropped socket that stays open. |
| Secret in export or frontend | Partial until the bundle exists. The dist scan skips, and says so, when `apps/web/dist` is missing. CI builds with canary values, sets `VENTURELAB_REQUIRE_DIST=1`, and then the scan fails the job if those strings or `VITE_` appear. |
| Fixture run presented as supported research | passed — support update returns `fixture_cannot_be_research` |
| Percentage 20 instead of 0.20 | passed — the API returns 422. Astra's finance tests also reject it. |
| Whole-bill versus addressable saving | passed — the HTTP model JSON gross saving is £14,400, from `customer_value` |
| Prepaid cash versus earned revenue | passed — the HTTP model JSON includes the year-one vendor figures from `vendor_forecast`, including the operating loss beside the positive cash movement |
| Assumption change marks artifacts stale | passed — `tests/api/test_release.py` |
| Converter absent | not_run — LibreOffice is not installed. Formula inspection can pass or fail. It is not a recalculation pass. |
| Mobile 390px and 1024px | Playwright checks horizontal overflow and serious axe violations on the Projects page at 390, 1024, and 1440. Finance, Evidence, and Deliverables were screenshotted at 1440 only. |
| Keyboard-only operation | Partial. Playwright opens Create project with Enter, types the name, and saves. It is not a full keyboard pass of every screen. |
| Live provider calls | not run. No API key. Ordinary CI does not enable them. |
| Backup of the dashboard file store | unverified. Astra's database restore check is in their suite. |

### Next

The cost view now reads `CostLedger`. Document ingestion still does not create Astra `Source` grants. See the open question in `docs/DECISIONS_FOR_CODEX.md`.

## Grok continuation · 29 November 2026

Roshan confirmed assisted handoff targets native Grok Bot (Nico) and that the Cambridge pack is not available yet. Layout restyling is waiting for a design spec. This section was written when main was `7f916de`. Main later added `d0e097f`. The current results are in the QA section below.

### Commands run here

| Command | Result |
| --- | --- |
| `uv sync --locked` | Historical, before `d0e097f`: LangGraph did not import. After that commit it is in the dev group, so this sentence is not the current install. |
| `uv run ruff check src tests` | Passed at the time. |
| `uv run pytest -q` | **158 passed, 1 skipped** at the time. The skip was the old dashboard checkpoint test. That test and `worker/graph.py` have since been removed. |
| `uv sync --locked --extra api` | Historical. LangGraph is no longer an optional extra on top of an install that lacks it. |
| `uv run pip-audit` | No known vulnerabilities after the extra install. The local package name is skipped because it is not on PyPI. |
| `pnpm --dir apps/web test` | 3 passed. |
| `pnpm --dir apps/web exec tsc -b` | Passed. |
| `pnpm --dir apps/web exec playwright test` | 1 passed. |

### What this slice adds

- Learning screen with the public EnterpriseTECH themes. Every `word_limit`, `slide_limit`, and locator stays null. Alignment stays provisional. Saving an explanation does not mark the topic understood.
- Worked finance example is read from Astra's `finance_fixture()`, labelled DEMO / FIXTURE.
- Signal search: fixture mode stores a labelled sample and deduplicates the origin. Live mode for Hacker News, GitHub, Crossref, and OpenAlex is behind `VENTURELAB_RESEARCH_LIVE`. The default test proves the Hacker News client is not constructed. An opted-in test uses a mocked HTTP client. X, Reddit, LinkedIn, and YouTube still do not send.
- Evidence inspector shows scope, units, time, label, caveats, and the project's stored sources. A claim with no source says it cannot be marked supported.
- CI runs the default suite, then `uv sync --locked --extra api` and the checkpoint test.

### Still not run

LibreOffice recalculation and live calls to Hacker News or any other provider remain `not_run`. Layout restyling is intentionally unchanged.

## QA block on PR #1 · 29 November 2026

Rebased onto Astra's `d0e097f`, which adds twelve skills and `run_graph_fixture`. Those files were kept. The dashboard does not replace that workflow engine. Creating a run also calls `Workflow.admit`, cost reads call `CostLedger.summary`, and finance calls `customer_value`, `customer_scenarios`, and `vendor_forecast`. The job queue, task ZIP, and assumption list are still the dashboard's. That split is the open question in `docs/DECISIONS_FOR_CODEX.md`.

The dashboard database defaults to `data/venturelab-app.sqlite`. Astra's CLI still defaults to `data/venturelab.sqlite`. The usage table is `app_provider_requests`, so both schemas can be initialised on one file. `tests/api/test_shared_database.py` does that in both orders and selects `provider_requests.month`.

Workbook cells now store formula results. `Checks!A4` references `'Customer Value'!B4`. Sales, Revenue, Costs, Cash Flow, Scenarios, Dashboard, and Checks contain formulas. Inspection returns `failed` when one of those sheets has none. Offline recalculation in LibreOffice is still `not_run`.

`GET` model JSON includes the year-one vendor figures and twelve month rows. The monthly CSV contains `DEMO / FIXTURE`. `tests/api/test_golden_http.py` compares those HTTP bodies with the constants in `tests/fixtures/golden_expectations.py`, including month 13 renewal and expiry, a zero saving, a negative recurring value, and a rejected share of 20.

The Paid API badge reads `capabilities.paid_api_enabled`. The header DEMO badge also shows when a run on the selected project is a fixture. Research adapters stay in the tree, labelled release 2, and the Signals item in the shell is marked Release 2.

`worker/graph.py` and `learning.py` are removed. The HTTP graph calls `run_graph_fixture` and writes `venturelab-app-graph-checkpoints.sqlite`, not `data/checkpoints.sqlite`. Learning calls `venturelab-learning`. `GET /api/skills` lists the twelve installed procedures. LangGraph is in the dev group on `d0e097f`, so a locked developer install imports it. That is Astra's dependency choice, recorded in `docs/DECISIONS_FOR_CODEX.md`.

### Commands run for this section

| Command | Result |
| --- | --- |
| `uv sync --locked` | Passed. LangGraph is installed because Astra put it in the dev group. The earlier note that it does not import applied before `d0e097f`. |
| `uv run ruff check src tests` | Passed. |
| `uv run ruff format --check src tests` | Passed. |
| `uv run pytest -q` | **222 passed, 0 skipped** after removing the second graph worker and calling `run_graph_fixture`. |
| `uv run pytest -q --cov=src/venturelab --cov-report=term` | **88%** line coverage. This is a report, not a failing threshold. |
| `uv run pip-audit` | No known vulnerabilities. The local package name is skipped because it is not on PyPI. |
| `pnpm --dir apps/web test` | 3 passed. The paid badge is checked both off and on. |
| `pnpm --dir apps/web lint` | 0 errors, 4 warnings. The warnings are `react-refresh/only-export-components` in existing UI files. |
| Frontend build with `VITE_SECRET_CANARY`, `XAI_API_KEY`, `GROK_ROUTINE_WEBHOOK_SECRET`, and `CROSSREF_MAILTO` set to canary values | `tsc -b` and Vite completed. The app chunk is about 238 kB. ECharts is a separate chunk, still over 500 kB. |
| `VENTURELAB_REQUIRE_DIST=1 uv run pytest tests/security/test_secret_leak.py -q` | **2 passed.** The canary strings are not in `apps/web/dist`. |
| `pnpm --dir apps/web exec playwright test` | **1 passed** after the design pass. Axe had no serious or critical violations on Projects, Overview, Brief, Inputs, Runs, Evidence, Scenarios, Review, Downloads, History and Settings at 1440, 1024 and 390. Screenshots are `docs/screenshots/ui-*.png`. |

Branch protection and the repository licence were not changed.

## Current check · 29 November 2026

Rebased onto `main` at `367b547`. `dashboard/` is Astra's 15-product benchmark UI and is unchanged. `apps/web` is the project workbench. The workbench is not routed through Astra's graph. `POST /api/graph/fixture` is the route that calls `run_graph_fixture`. A dashboard run admits a core row and mirrors status. It does not call `claim` or `complete`.

Assisted handoff is provisional, Nico, awaiting Roshan. `GET /api/learning` lists PR #2's nine concepts and does not write mastery. Live signal search stays behind `VENTURELAB_RESEARCH_LIVE`. The local HTTP guard and the Hacker News, GitHub, Crossref and OpenAlex clients are temporary until PR #4's fetch layer lands. A Devin check is not part of this result.

Recorded after `b8ee47c`. `uv run pytest -q` reported **342 passed**. `pnpm --dir apps/web test` reported **4 passed**. `pnpm --dir apps/web lint` reported **0 errors and 4 warnings**, all `react-refresh/only-export-components`. Playwright passed one test: axe on the eleven main screens at 1440, 1024 and 390, plus overview overflow at 768 and 1280, dark mode, and 200% zoom. Screenshots from that run stay under `apps/web/test-results` unless `UPDATE_SCREENSHOTS=1`. CI also runs `uv sync --locked --extra graph` and an OpenAPI drift check. LibreOffice recalculation is still `not_run`.
## Research milestone 3 · 29 November 2026

`src/venturelab/research/` adds permitted fetch, extraction, citations, social adapters and consortium records. It calls Astra's public `adjudicate` and uses `rs_` tables. It does not edit the dashboard, FastAPI routes, or Astra's workflow, review, finance, or provider modules. Details and open interface questions are in [research adapters](docs/research-m3.md).

| Check | Status | Evidence |
| --- | --- | --- |
| Public-destination and redirect rejection, page and size limits | verified | `tests/research/test_safety.py`, `tests/research/test_fetch.py` |
| HTML, plain text, and simple PDF literal extraction with locators | verified on fixtures | `tests/research/test_extract.py` |
| Docling and pypdf | unverified | Neither was installed or run. |
| Original-byte capture and opening a claim at its passage | verified | `tests/research/test_capture.py`, `tests/research/test_m3_gates.py` |
| Stored claims remain unreviewed; an unsupported conclusion stays insufficient | verified | `tests/research/test_m3_gates.py` |
| Social fixtures for X, Reddit, LinkedIn, YouTube, Hacker News and GitHub | verified offline | `tests/fixtures/research/`, `tests/research/test_social.py` |
| Blocked LinkedIn fetch and curated import | verified | `tests/research/test_m3_gates.py`. A LinkedIn token is not sent. |
| Reposts and copied releases count as one origin | verified | `tests/research/test_social.py`, `tests/research/test_m3_gates.py` |
| UKRI, CORDIS, Crossref and OpenAlex parsers, with grant and total cost kept apart | verified on fixtures | `tests/research/test_public_data.py` |
| Live calls to those services, and a real xAI X-search dispatch | unverified | X search is not dispatched. `tests/research/test_live_opt_in.py` is skipped unless `VENTURELAB_RESEARCH_LIVE_TESTS=true`. |
| Stdlib TLS against the public internet | unverified | The transport was exercised with a fake opener and a fake socket. |
| Signals and Organisations screens | not in this change | Those screens belong to the dashboard work. |

`uv run ruff check src tests` passed and `uv run pytest -q` reported **347 passed, 1 skipped**. The skip is the live opt-in test. It was not run, and it is not counted as a live-service pass. On 29 November 2026 an opt-in smoke query, which is also outside the default suite, got HTTP 200 and 5 hits from Hacker News, OpenAlex, Crossref, CORDIS, and GitHub. Jina Reader returned HTTP 200. Jina Search required a key. Reddit public JSON returned HTTP 403. SearXNG was not started. This package does not call Jev. A read of UKRI `GET /api/search/project` returned HTTP 200 with the faceted project document. That read is not a stored capability probe.
