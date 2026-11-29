# VentureLab build status

## Workbench integration and worker recovery · PR #5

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
