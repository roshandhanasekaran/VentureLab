# VentureLab build status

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

This environment is a Cursor cloud agent, not native Grok Bot. Observed runtimes are in [docs/capability_report.json](docs/capability_report.json). LibreOffice was not installed, so workbook recalculation and PDF preview are `not_run`, not passed. Optional `api` and `research` extras are not in the default install (`langgraph`, `trafilatura`, and `openai` do not import).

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
| Two projects survive a new process | passed — `tests/api/test_release.py` |
| Duplicate import and conflicting duplicate | passed — same file |
| Stale input hash quarantined | passed — same file |
| Event replay without duplicating the cursor | passed — same file |
| Secret in export or frontend | passed — `tests/security/test_secret_leak.py` and the export test. Frontend scan requires `apps/web/dist`. |
| Fixture run presented as supported research | passed — support update returns `fixture_cannot_be_research` |
| Percentage 20 instead of 0.20 | passed in Astra's finance tests; the dashboard validates fractions before calling that code |
| Whole-bill versus addressable saving | passed — displayed gross saving is £14,400, from `customer_value` |
| Prepaid cash versus earned revenue | passed — Astra's vendor fixture; the dashboard shows the operating loss beside the cash movement |
| Assumption change marks artifacts stale | passed — `tests/api/test_release.py` |
| Converter absent | not_run — LibreOffice is not installed. Formula inspection can still pass. It is not recorded as a recalculation pass. |
| Mobile 390px and 1024px | passed for horizontal overflow in Playwright. Axe was run at 1440px only. |
| Keyboard-only operation | unverified beyond the Playwright controls that were clicked |
| Live provider calls | not run. No API key. Ordinary CI does not enable them. |
| Backup of the dashboard file store | unverified. Astra's database restore check is in their suite. |

### Next

Wire the HTTP budget gate to `providers/ledger.py`. Connect document ingestion to Astra's source records.

## Grok continuation · 29 November 2026

Roshan confirmed assisted handoff targets native Grok Bot (Nico) and that the Cambridge pack is not available yet. Layout restyling is waiting for a design spec. Main had no newer Astra commits. The code for this section is commit `3100342` on `cursor/venturelab-foundation-67b4`.

### Commands run here

| Command | Result |
| --- | --- |
| `uv sync --locked` | Default install. `langgraph` does not import. |
| `uv run ruff check src tests` | Passed. |
| `uv run pytest -q` | **158 passed, 1 skipped.** The skip is `tests/worker/test_langgraph_checkpoint.py` because the api extra is not installed. The skip is not a pass. |
| `uv sync --locked --extra api` | Installs LangGraph and the SQLite checkpointer. This is not the default install. |
| `uv run pytest tests/worker/test_langgraph_checkpoint.py -q` | **1 passed.** A second connection reads the same fixture checkpoint. The committed gross label is not duplicated. |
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

LibreOffice recalculation, live calls to Hacker News or any other provider, keyboard-only coverage beyond the Playwright controls, and axe at 390px and 1024px. Those remain unverified or `not_run`. Layout restyling is intentionally unchanged.
