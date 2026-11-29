# VentureLab build status

## Astra handoff · 29 November 2026

The installed Python package runs the fictional Predictive Building Controls case through ten durable workflow tasks. It commits the scenario inputs and financial model, checks independent reference values, and produces a decision packet with the outstanding market evidence gap. A repeated run returned the same packet and event sequence, including after a process restart. Open the saved numbers with `uv run --frozen venturelab history --stage finance`.

| Astra assignment | Delivered | Acceptance evidence |
| --- | --- | --- |
| Architecture, shared contracts and trust boundaries | Single-host writer model, versioned strict Pydantic records, JSON Schema export, processing grants and API/worker interfaces | Contract tests cover identity, units, UTC timestamps, versions, schema exports and tool ceilings. |
| Workflow and recovery | Three-way join, partial branch replacement, bounded repair, human input, fencing, event cursors and explicit pause/cancel states | Process death and concurrent claims, retry then repair, rollback, exact replay, conflicting results and reopening the run. |
| Native and API execution boundaries | Task ZIP export, authenticated-scope native JSON import, stale-input receipts, atomic paid dispatch gate and Responses normalization | Native export/import advances a real task. Synthetic provider replies exercise refusal, incomplete output, missing charges, and recovery of a verified result after a record write fails. |
| Cost enforcement | Default-deny, integer USD ticks, run and UTC-month reservations, one dispatch grant per intent and trusted receipt reconciliation | Independent workers compete for the last budget and concurrency slot. Unknown charges retain holds. Month rollover rechecks the cap. |
| Research and version history | Passage-bound adjudication, independent origin counting, retrieval evaluation, scoped TAM/SAM/SOM, versioned assumptions, dependent outputs and historical approvals | False locators, changed scope, reposts, cross-project records, concurrent version edits, restore and transitive staleness. |
| Financial core | Customer ROI and payback, scenarios, 24-month cohort model, revenue recognition, receipts, working capital and funding shortfall | £2,400 first-year customer benefit and 20% ROI; £33,300 vendor operating loss with £98,700 positive operating cash movement. Month-13 renewal and expiry both reconcile. |
| Release and integration review | Locked installation, CLI, wheel, populated-schema migration, database restore check and independent acceptance tests | See the reproducible commands below, the [architecture](docs/architecture.md), [API contract](docs/api-contract.md) and [analytical decisions](docs/research-decisions.md). |

### Reproduce the checks

Clean locked installs on CPython 3.11.18, 3.12.14 and 3.13.5 each passed all 129 tests on Linux. Lint and formatting checks passed. A separate environment installed the built wheel and ran the CLI outside the source tree. The demo completed at event 21, the saved finance output matched the reference values, and schema export returned 16 record definitions. The test suite made zero paid calls.

```sh
uv sync --locked
uv run --frozen ruff check src tests
uv run --frozen ruff format --check src tests
uv run --frozen pytest -q
uv run --frozen venturelab demo
uv run --frozen venturelab history --stage finance
uv build
```

The suite uses fictional records, independent numeric expectations, real SQLite files, competing workers, subprocesses and synthetic provider receipts. The native importer accepts a bounded UTF-8 JSON envelope. Artifact/claim references require a trusted record writer in the same transaction. The API coordinator supports one bounded provider request per workflow task. Future tool-enabled or multi-call agents require a versioned extension and their own cost and replay tests.

### Grok build queue

| Order | Owner and deliverable | Acceptance gate |
| --- | --- | --- |
| 1 | Backend and Dashboard integrate FastAPI, migrations and the React/TypeScript workspace with the installed package | Create two projects, admit a run, display real events, refresh and inspect pinned inputs and saved numbers after restart. Enforce authenticated project scope at each HTTP entry point. |
| 2 | Research and Artifacts integrate permitted document ingestion, full result bundles, scenarios, XLSX, DOCX and PPTX | Open evidence at the original passage. Recalculate a formula workbook in Calc, perturb an input, reconcile numbers with the pinned model and inspect the rendered output. |
| 3 | Research and Commercial connect live source adapters, social imports, consortium edges and customer discovery | Demonstrate a permitted source and a blocked source. Preserve dates, roles, upstream origin and processing grants. |
| 4 | Backend connects native routine transport and the optional LangGraph/xAI worker | Verify actual account capabilities, replay after restart, import structured output and reconcile authorised usage. Keep ordinary CI on fixtures. |
| 5 | Build Lead and QA finish learning, presentation, UI, backup/restore for files, accessibility and delivery | Run the full application acceptance journey from a fresh install, supply checked artifacts and capture browser evidence. |

For an escalation include the commit, run/task IDs, mode, exact input versions, redacted event sequence, expected invariant and smallest reproducing test. The [capability report](capability_report.json) records what was observed in the Codex environment. Account-side settings and future Grok integration work have separate verification gates.
