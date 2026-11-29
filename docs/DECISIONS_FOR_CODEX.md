# Provisional decisions for Codex Astra

Astra's commit `7f916de` is the core this dashboard sits on. The HTTP layer calls `customer_value` and `vendor_forecast` through `finance/presentation.py`. It does not replace `contracts/`, `workflow/engine.py`, `providers/ledger.py`, or `review/evidence.py`.

Question: the dashboard still has a small `costs/ledger.py` for the loopback API's zero-budget gate. Should that be removed so every reservation goes through `providers/ledger.py`?

## VL-008 — Fixture LangGraph checkpoint

**Status: provisional.**

`worker/graph.py` compiles a one-node graph with `SqliteSaver` only when the optional `api` extra is installed. The node writes the fictional gross-saving label `14400` once per thread. It does not call xAI. `run_api_workflow` still refuses while paid APIs are disabled. Default `uv sync --locked` does not install the extra, so the checkpoint test is skipped there. CI installs `--extra api` and runs that test separately.



These are first versions so the local app runs end to end. They are not the finished design. Codex Astra owns the areas below and can replace them. Grok will adapt to the replacement rather than keeping a parallel interface.

## VL-001 — Contracts and schema

**Status: provisional.**

Pydantic models use `schema_version` 1 and reject unexpected fields on finance inputs. Money is `Decimal`. Percentages are fractions from 0 to 1; `20` is rejected. JSON responses serialise decimals as strings. SQLite tables are created by Alembic revision `0001` from the SQLAlchemy metadata, including an FTS5 table for source text. Sync sessions are used. `aiosqlite` is not a default dependency.

Question for Astra: do task identity, assumption versions, and artifact freshness need a stricter transaction boundary than the single-session commit used here?

## VL-002 — Orchestration

**Status: provisional.**

Workflows are two fixed lists in `workflow/planner.py`: `example` and `branch-test`. A SQLite `jobs` table is the queue. The API-mode function in `worker/api_mode.py` refuses to start while paid APIs are disabled, budgets are zero, the key is empty, or the optional `api` extra is not installed. LangGraph is not imported by the default environment.

Question for Astra: should the example workflow's market task remain `waiting_native` inside a fixture run, or should fixture mode skip the handoff entirely?

## VL-003 — Reliability

**Status: provisional.**

Jobs have a lease and an expiry. Startup recovery requeues an expired lease until three attempts, then marks it failed. Result import commits once for an identical payload and rejects a conflicting payload. A mismatched `input_manifest_hash` is stored as `quarantined` and does not create claims. This does not yet reconcile an uncertain provider request with an upstream idempotency key.

## VL-004 — Cost control

**Status: provisional.**

`costs/ledger.py` takes a SQLite write lock and refuses a positive reservation when paid APIs are disabled or either budget is zero. A timed-out dispatch can mark a reservation `unknown`. Unknown is not displayed as zero. Native subscription usage is reported as unmetered. X search still refuses to send even if a key appears, until a reviewed per-request bound exists.

## VL-005 — Evidence

**Status: provisional.**

Claims keep `provenance_kind` and `support_status` separate. Fixture or fictional records cannot be marked `supported` or `presented_as_research`. A supported claim needs a stored source and cannot be merely calculated or assumed. Social imports reject `customer_interview`. Reposts share an `independent_origin_id`. These checks are explicit rules, not an entailment model.

## VL-006 — Security

**Status: provisional.**

The server binds to loopback unless `VENTURELAB_ALLOW_NON_LOOPBACK=true`. Mutations require an allowed `Origin` and the `vl_session` cookie signed with a secret stored only under `data/`. Downloads check that cookie as well. Paths must stay inside the data root. Zip imports reject traversal, oversized expansion, and executables. URL checks reject loopback, private, and link-local addresses, including DNS answers that resolve there. Secrets are redacted from event payloads and must not appear in task exports.

Question for Astra: is the cookie-plus-Origin check enough for a single local user, or do you want a different session design before any non-loopback bind is allowed?

## VL-007 — Research adapters

**Status: provisional, and partly outside the written source table.**

Adapters exist for web, X, Reddit, LinkedIn, YouTube, Hacker News, GitHub, UKRI, CORDIS, Crossref, and OpenAlex. YouTube and Hacker News were requested by Roshan in addition to the plan's source list. Every adapter stays disabled until `VENTURELAB_RESEARCH_LIVE=true` and, where a key is required, that key is present. X also requires paid API mode and a non-zero budget, and still does not send. Fixture searches return labelled fictional rows and do not call the network.

The live HTTP clients are not turned on. Capability checks and fixture tests are in place so credentials can be added later without changing the call sites.
