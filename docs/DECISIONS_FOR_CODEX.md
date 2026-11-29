# Provisional decisions for Codex Astra

Astra's commit `7f916de` is the core. The dashboard does not replace `workflow/engine.py`, `providers/ledger.py`, or `review/evidence.py`. It also does not yet send every HTTP route through those modules. Saying the service "does not replace the engine" was too broad: the dashboard still has its own project, file, job, and task tables. This note is the question for Astra and Roshan about that split.

## PR #4 fetch layer and PDF reader

**Status: provisional, from the build lead. PR #4's guard and transport are the only fetch layer.**

`src/venturelab/research/http_guard.py` checks the URL text and then lets httpx connect. It does not pin the resolved address, and httpx follows `HTTP_PROXY` and `HTTPS_PROXY`. PR #4's `research/safety.py` and `research/http.py` (`FetchSession`) check every redirect, pin the approved address, and do not use environment proxies. That pair replaces this guard. This branch does not add another HTTP client.

The Hacker News, GitHub, Crossref and OpenAlex live clients in `research/adapters.py` are temporary duplicates of PR #4's public-data adapters. `POST /api/projects/{id}/signals/search` stays behind `VENTURELAB_RESEARCH_LIVE`. When PR #4 lands, that route should call those adapters instead of httpx here.

PDF text on upload still uses `pypdf` in `services/operations.py`, with no page cap. PR #2 owns the bounded shared parser for uploads and fetched PDFs. Switch this path to that parser after it lands. PR #4's literal-only fallback reports partial extraction. A claim can cite a passage as complete only after its location and relevant context are verified. Do not add a second PDF parser before then.

VL-001 through VL-008, the benchmark router, and the migration for in-flight jobs are on [PR #5](https://github.com/roshandhanasekaran/VentureLab/pull/5) at `68d238e`: `docs/astra-integration-decisions.md` and `docs/runtime-integration.md`. At admission the project app pins its inputs. Execution, recovery, accepted results and event ordering belong to `Workflow`. The workbench port waits on that register. This branch does not merge PR #1.

## Two dashboards — Astra's choice

**Status: decided by Astra on PR #1, reviewed against `88b8685` and main `367b547`. `apps/web/` is VentureLab's one product dashboard.** The standalone `dashboard/` entry stays usable during the move. It is removed only after the replacements pass parity tests. The recovery changes and the decision register are on draft [PR #5](https://github.com/roshandhanasekaran/VentureLab/pull/5) at `68d238e`. This note does not merge PR #1 and does not change its base.

`apps/web` keeps the project shell, finance, tablet layout and handoff. The 15-product benchmark views move into a project-independent `/benchmarks/*` section of that shell. That section keeps per-product sources, the CATALYST scenario, CSV exports, unknown values, historical snapshots and the saved-run hosted edition.

`/api/benchmarks/v1/*` is reserved for benchmark health, snapshots and recomputation. Project run responses and benchmark run responses stay different shapes.

| | `dashboard/` on main, kept until parity | `apps/web/` chosen product dashboard |
| --- | --- | --- |
| Job | Compare 15 real products with published filings, measurements, ratings, shipment notes and crowdfunding records | Project shell now, plus the benchmark views once they are ported under `/benchmarks/*` |
| How it opens | `uv run venturelab dashboard` on port 8765, after `pnpm --dir dashboard build` | `venturelab serve` plus `pnpm --dir apps/web dev` on port 5173 |
| Data | Benchmark cases and saved HTTP runs in `data/benchmarks.sqlite` | Projects, jobs and files in `data/venturelab-app.sqlite` |
| Screens | Overview, Products, product detail, Financials, Evidence, Checks, and a cash scenario for one case | Projects, overview, brief, inputs, runs, handoff, scenarios, evidence, review, downloads, history, settings, release 2, learning |
| What it does not do | It does not create a project, import a brief, or hand a task to a native routine | It does not yet reproduce the 15-product benchmark or its controlled trials |

| | `dashboard/` on main | `apps/web/` on this branch |
| --- | --- | --- |
| Job | Compare 15 real products with published filings, measurements, ratings, shipment notes and crowdfunding records | Run one venture project: brief, assumptions, fixture finance, runs, handoff, evidence, review and downloads |
| How it opens | `uv run venturelab dashboard` on port 8765, after `pnpm --dir dashboard build` | `venturelab serve` plus `pnpm --dir apps/web dev` on port 5173 |
| Data | Benchmark cases and saved HTTP runs in `data/benchmarks.sqlite` | Projects, jobs and files in `data/venturelab-app.sqlite`, with a status mirror into the core workflow |
| Screens | Overview, Products, product detail, Financials, Evidence, Checks, and a cash scenario for one case | Projects, overview, brief, inputs, runs, handoff, scenarios, evidence, review, downloads, history, settings, release 2, learning |
| What it does not do | It does not create a project, import a brief, or hand a task to a native routine | It does not reproduce the 15-product benchmark or its controlled trials |

The published product comparisons and the fictional project case stay different numbers. The benchmark views move into `apps/web` under `/benchmarks/*` without dropping sources, the CATALYST scenario, CSV export, unknown values, historical snapshots or the saved-run hosted edition. `dashboard/` remains the runnable copy until those views pass the same checks.

## PR #2 learning and documents

**Status: decided for this branch, pending the merge of PR #2.**

Learning keeps PR #2's model: nine concepts (`entrepreneurship`, `team-dynamics`, `opportunity-evaluation`, `intellectual-property`, `business-models`, `routes-to-market`, `investor-readiness`, `venture-progression`, `supplemental-finance`), the `cur_mastery` table, and Astra skill ids. `GET /api/learning` only lists that catalog. The ignored `understands` field and `PUT /api/learning/{concept}` are gone. This service does not mark a concept mastered. When `venturelab.curriculum` is on the branch, the catalog is read from that module. Explanations and assessments stay on `GET/POST /api/projects/{id}/learning/{concept_id}`.

`POST /api/projects/{id}/documents` is a route clash. PR #1 accepts a dashboard file or pasted brief and stores a provisional source. PR #2's `upload_document` takes `media_type`, `category`, `fictional`, and `permitted_processing`, and writes `doc_documents`. Provisional lead decision, awaiting Roshan and Astra: PR #2's document store is the main record. This route calls that store when `venturelab.documents` is installed. Until then the response stays `record_status: provisional` and `canonical_store: pr2_pending`. Evidence on this branch should link to PR #2's chunks after the decision is confirmed.

## Two layers — Astra's call on the status mirror

**Status: decided for the direction. The interim mirror stays until the separate Astra pull request lands the recovery changes.**

Astra's comment on PR #1: project runs should admit, claim and submit through `Workflow`. The status mirror writes core task rows directly. That write is not a committed result, an accepted review, or a dispatch receipt. Project briefs, planning templates, files and display projections stay in the app. The fixture path is all local. Human export and import are for assisted runs.

The code below is the interim that is still on this branch. It is not the end state.

What the HTTP service now calls on the same SQLite file:

- `POST /api/projects/{id}/runs` calls `Workflow.admit`, then writes the dashboard status into that core run so `snapshot` matches `GET /api/runs/{id}`. `core_run` is `synced`. The dashboard queue still does not call `claim` or `complete`, so the core row is a status mirror. A paused, cancelled, succeeded, partial, failed, or `waiting_native` dashboard run is reflected in `wf_runs.control` or `wf_tasks.status`. The open question is whether that mirror should become real `claim` / `complete` calls.
- `POST /api/graph/fixture` calls `run_graph_fixture`, which admits and advances a core run to `succeeded` for the fictional case.
- `CostLedger.summary` for `GET /api/costs`. The dashboard reservation table and `costs/ledger.py` are gone. A disabled policy raises `BudgetDenied`.
- `customer_value`, `customer_scenarios`, and `vendor_forecast` for finance. The workbook formulas are a spreadsheet of those inputs, with cached results so an offline viewer is not shown zero.

What the application still owns, which matches the last paragraph of `docs/api-contract.md`: project CRUD, uploaded files, artifact bytes, the SSE transport, and dashboard view models. Learning mastery is PR #2's `cur_mastery` table, not this service.

What is still a second implementation, and why it was not switched in this change:

- The example workflow is still the dashboard planner in `workflow/planner.py` plus the `jobs` queue. Admitting a core run currently copies dashboard status into core task rows. Astra has said that copy cannot stand in for `Workflow.claim` and `Workflow.submit`. Those calls wait for the recovery changes on Astra's pull request.
- Task ZIP export and result import are still the dashboard bundle. `export_native_task` and `import_native_result` need source grants, a workflow manifest hash, and a native `TaskResult`. Uploaded briefs are not those records yet.
- At the time of this proposal the finance page read the application assumption table. The integrated workbench now uses a project index and reads the frozen inputs from `RevisionStore`.

Question: should brief upload create Astra `Source` records so native export replaces the dashboard ZIP, and should the finance page read only `RevisionStore`? Until that is decided, the dashboard job queue and the core workflow both exist. The cost ledger does not.

Builder code that used to sit in Astra-owned packages now lives under `src/venturelab/appkit/` (`inputs.py`, `rules.py`, `paths.py`, `redact.py`, `session.py`, `core_bridge.py`). `costs/` and `security/` no longer have source files. `finance/venture.py` and `contracts/enums.py` were unused and have been removed. Please sign this move off if `appkit` is the wrong home.

`src/venturelab/workflow/planner.py` is the dashboard's example queue. It lives inside `workflow/`, which is your package. Say if that file should move out of `workflow/` so the engine package stays yours alone.

## VL-008 — One graph worker

**Status: decided for the dashboard.**

`worker/graph.py` is removed. `POST /api/graph/fixture` calls `run_graph_fixture`. Its checkpoint file is `venturelab-app-graph-checkpoints.sqlite` next to the app database. The dashboard does not create `data/checkpoints.sqlite`; that path stays with `venturelab graph-demo`.

`GET /api/skills` and `POST /api/skills/{id}/run` call `SkillRegistry` and `execute_skill`. `GET /api/learning` lists PR #2's nine concepts. The dashboard `learning_notes` table is not created, and this service does not write `cur_mastery`.

The task ZIP from `GET /api/tasks/{id}/export` is still the dashboard bundle. `export_native_task` needs a claimed workflow task, source extracts and a manifest hash. Uploaded briefs are not those records. Question for Astra: should brief upload create `Source` and `SourceChunk` rows so that export can call `export_native_task` with `skill_pins`?

## Dead worker lease — for Astra

After `kill -9` mid-stage, `venturelab graph-demo` can exit with `status: running` and no explanation until the 60 second lease expires. Recovery then completes without duplicate results. Please say why the resume is waiting, in the CLI output, while that lease is still live. The dashboard is not changing `graph_worker.py` for this.

## QA of `d0e097f` — for Astra, not edited here

These are from the review of the commits that landed on `main`. The dashboard does not change those files.

- Future core work should go through a pull request. `7f916de` and `d0e097f` went straight to `main`, and `main` has no workflow of its own. Branch protection stays with Roshan.
- `provider_requests` is Astra's ledger table. The dashboard table is `app_provider_requests`. Please confirm that split in `docs/architecture.md` if you want it written on the core side.
- LangGraph is in the dev group, so `uv sync --locked` installs it. The plan says LangGraph is for the optional API worker. Please either keep that written as a decision or move the packages to the `graph` extra only.
- The publish decision packet is labelled `fixture: true` but the human-readable title does not say DEMO / FIXTURE. Please add that when `fixture` is true.
- `docs/astra-coverage.md` rows that only cite a SKILL.md should say they are procedures, not finished features.
- `docs/research-decisions.md` still has a TAM example that should be marked illustrative and fictional. That file is yours.



These are first versions so the local app runs end to end. They are not the finished design. Codex Astra owns the areas below and can replace them. Grok will adapt to the replacement rather than keeping a parallel interface.

## VL-001 — Contracts and schema

**Status: provisional.**

Pydantic models use `schema_version` 1 and reject unexpected fields on finance inputs. Money is `Decimal`. Percentages are fractions from 0 to 1; `20` is rejected. JSON responses serialise decimals as strings. SQLite tables are created by Alembic revision `0001` from the SQLAlchemy metadata, including an FTS5 table for source text. Sync sessions are used. `aiosqlite` is not a default dependency.

Question for Astra: do task identity, assumption versions, and artifact freshness need a stricter transaction boundary than the single-session commit used here?

## VL-002 — Orchestration

**Status: provisional.**

The dashboard planner is still two fixed lists in `workflow/planner.py`: `example` and `branch-test`. A SQLite `jobs` table is that queue. Astra's `Workflow` is the stage graph, including the profiles added in `d0e097f`. The API-mode function in `worker/api_mode.py` refuses to start while paid APIs are disabled, budgets are zero, or the key is empty. LangGraph is installed by the current dev group. Paid execution stays off.

Question for Astra: should the example workflow's market task remain `waiting_native` inside a fixture run, or should fixture mode skip the handoff entirely?

## VL-003 — Reliability

**Status: provisional.**

Jobs have a lease and an expiry. Startup recovery requeues an expired lease until three attempts, then marks it failed. Result import commits once for an identical payload and rejects a conflicting payload. A mismatched `input_manifest_hash` is stored as `quarantined` and does not create claims. This does not yet reconcile an uncertain provider request with an upstream idempotency key.

## VL-004 — Cost control

**Status: provisional.**

The HTTP cost view reads `CostLedger.summary`. There is no second reservation table. The default policy is disabled, so `reserve` raises `BudgetDenied` before a paid call. Unknown native subscription usage is still described as unmetered, not as £0. X search still refuses to send even if a key appears, until a reviewed per-request bound exists.

## VL-005 — Evidence

**Status: provisional.**

Claims keep `provenance_kind` and `support_status` separate. Fixture or fictional records cannot be marked `supported` or `presented_as_research`. A supported claim needs a stored source and cannot be merely calculated or assumed. Social imports reject `customer_interview`. Reposts share an `independent_origin_id`. These checks are explicit rules, not an entailment model.

## VL-006 — Security

**Status: provisional.**

The server binds to loopback unless `VENTURELAB_ALLOW_NON_LOOPBACK=true`. Mutations require an allowed `Origin` and the `vl_session` cookie signed with a secret stored only under `data/`. Downloads check that cookie as well. Paths must stay inside the data root. Zip imports reject traversal, oversized expansion, and executables. URL checks reject loopback, private, and link-local addresses, including DNS answers that resolve there. Secrets are redacted from event payloads and must not appear in task exports.

Question for Astra: is the cookie-plus-Origin check enough for a single local user, or do you want a different session design before any non-loopback bind is allowed?

## VL-007 — Research adapters

**Status: provisional, and partly outside the written source table.**

Adapters exist for web, X, Reddit, LinkedIn, YouTube, Hacker News, GitHub, UKRI, CORDIS, Crossref, and OpenAlex. Roshan asked for social research on these platforms, including YouTube and Hacker News, so the adapters stay in the tree. They are labelled release 2. The Signals navigation item is marked Release 2 and is not part of the first-release shell. Each adapter stays disabled until `VENTURELAB_RESEARCH_LIVE=true` and, where a key is required, that key is present. X also requires paid API mode and a non-zero budget, and still does not send. Fixture searches return labelled fictional rows and do not call the network.

The live HTTP clients are not turned on. Capability checks and fixture tests are in place so credentials can be added later without changing the call sites.
