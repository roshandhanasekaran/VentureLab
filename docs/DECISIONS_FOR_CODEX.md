# Provisional decisions for Codex Astra

Astra's commit `7f916de` is the core. The dashboard does not replace `workflow/engine.py`, `providers/ledger.py`, or `review/evidence.py`. It also does not yet send every HTTP route through those modules. Saying the service "does not replace the engine" was too broad: the dashboard still has its own project, file, job, and task tables. This note is the question for Astra and Roshan about that split.

## Two layers — question for Astra and Roshan

**Status: open. Please decide before merge.**

What the HTTP service now calls on the same SQLite file:

- `Workflow.admit` when `POST /api/projects/{id}/runs` commits. The response includes `core_snapshot`. Event history also returns `core_events` from `Workflow.events`.
- `CostLedger.summary` for `GET /api/costs`. The dashboard reservation table and `costs/ledger.py` are gone. A disabled policy raises `BudgetDenied`.
- `customer_value`, `customer_scenarios`, and `vendor_forecast` for finance. The workbook formulas are a spreadsheet of those inputs, with cached results so an offline viewer is not shown zero.

What the application still owns, which matches the last paragraph of `docs/api-contract.md`: project CRUD, uploaded files, artifact bytes, the SSE transport, learning notes, and dashboard view models.

What is still a second implementation, and why it was not switched in this change:

- The example workflow is still the dashboard planner in `workflow/planner.py` plus the `jobs` queue. `Workflow.admit` creates Astra's stage graph beside that queue. The local worker does not `claim` or `complete` those stages. Replacing the queue means changing the fixture tasks the UI and the export tests already run.
- Task ZIP export and result import are still the dashboard bundle. `export_native_task` and `import_native_result` need source grants, a workflow manifest hash, and a native `TaskResult`. Uploaded briefs are not those records yet.
- Assumption versions are still `assumptions` rows. `RevisionStore` is not the list the finance page reads.

Question: should brief upload create Astra `Source` records so native export replaces the dashboard ZIP, and should the finance page read only `RevisionStore`? Until that is decided, the dashboard job queue and the core workflow both exist. The cost ledger does not.

Builder code that used to sit in Astra-owned packages now lives under `src/venturelab/appkit/` (`inputs.py`, `rules.py`, `paths.py`, `redact.py`, `session.py`). `finance/venture.py` and `contracts/enums.py` were unused and have been removed. Please sign this move off if `appkit` is the wrong home.

## VL-008 — Fixture LangGraph checkpoint

**Status: provisional.**

Astra's `graph_worker.py` is the skill graph. `worker/graph.py` is a separate one-node dashboard checkpoint that writes the fictional gross-saving label `14400` once per thread. It does not call xAI. `run_api_workflow` still refuses while paid APIs are disabled. Current main installs LangGraph in the dev group, so `uv sync --locked` runs the dashboard checkpoint test. It is not a second copy of `run_graph_fixture`.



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
