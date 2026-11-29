# Core integration contract

The CLI and Python package are runnable today. Section 18 of the product specification defines the planned FastAPI routes. The route mappings below specify how Grok should connect those routes to the core.

| Surface | Core call | Acceptance check |
| --- | --- | --- |
| Admit a run | `Workflow.admit` with validated project, stable run ID, mode and input hash | Return 202 only after commit. Exact replay reuses the admission. Conflicting parameters yield 409. |
| Task results | `Workflow.submit` with a current lease or dispatch, trusted writer and a digest of its records | Resolve parent project on the server. Identical retry has no extra writes. Conflicting bytes, ownership or versions leave the previous result intact. |
| Native export / import | `native_manifest`, `export_native_task`, `Workflow.handoff`, `import_native_result` | An actual leased task makes a portable ZIP. Its JSON response advances the same run. Revoked grants block export. Wrong inputs produce bounded digest-only quarantine. |
| Run history | `Workflow.snapshot`, `Workflow.events`, `Workflow.result` | Start at snapshot.sequence. Replay strictly greater event IDs in ascending order. Preserve completed sibling tasks during repair and restart. |
| Run controls | `control`, `wait_for_input`, `answer`, `confirm_cancel` | Return the durable state, outstanding question and current cursor. Confirm remote cancellation only on observed acknowledgement. |
| Assumptions / artifacts | `RevisionStore.append/inspect/restore/approve` | Check project ACL, exact revision and outstanding findings. Map stale expected versions to 409. Keep earlier decisions readable. |
| Finance | `customer_value`, `customer_scenarios`, `vendor_forecast` | Parse wire decimal strings, submit fractional percentages, pin assumption versions and serialize exact decimal outputs. Verify both financial fixtures. |
| Evidence / retrieval | `adjudicate`, `market_size`, `score_retrieval` | Use authenticated source, reviewer and author records. Return evidence gaps and conflicts alongside the decision. |
| Cost display | `CostLedger.record`, `CostLedger.summary` | Scope the read to an authorised run or account. Report known cost, held budget and uncertain requests independently. |
| Optional API worker | `APIDispatch.begin/recover/receive/apply_pending/reconcile_cost` | Share the workflow DB with the ledger. Begin grants one send to the winning caller. On restart, recover the intent. Apply a saved result after a writer failure. A later invoice updates the ledger and preserves the historical task output. |

Print the v1 schema catalog with `venturelab schemas`. Each named entry is a self-contained JSON Schema. Pin a catalog with the service version and validate identical examples against generated TypeScript types and backend parsing. The service returns typed errors with code, message, retryability, trace ID and authorised resource identity. Validation errors need sanitising before logging because original inputs may contain private extracts. A new required field or changed unit needs a new wire version and compatibility tests for persisted v1 records.

For native handoff, compose the source manifest from application-selected authorised excerpts. Pin the SHA-256 of its canonical JSON as the run root. The claimed task's input hash covers the workflow manifest, including upstream result digests. Reload grants at export and allow only exact, approved human answers. The task's objective, tool scope and output requirements come from server-owned task configuration. The bundle carries `task.json`, the workflow `manifest.json`, the pinned `sources.json` and the listed extracts. Resolve any upstream artifacts through their own version and egress grants. Bind every returned artifact, claim or finding ID to trusted project records in the result transaction.

The default offline fixture uses a hash of its fictional case and finance inputs as the run root. Fixture output tables and the CLI decision packet are a reference integration. The application service owns general project CRUD, file extraction and download, SSE transport, native routine transport and dashboard-facing view models.

## Skills and graph worker

Use `SkillRegistry.load().pins` to enumerate installed procedures with their version, role and content hash. `run_local_skill(registry, pin, payload)` returns the validated result envelope, structured output, pin and executed local tools. `SkillRegistry.run` takes a trusted executor and tool handlers. It checks the pinned assignment, restricts the session to the intersection of procedure and host grants, charges each bounded operation before invocation and validates the returned identity. The synchronous executor must enforce transport timeouts on its own blocking I/O.

For a skill-aware assisted bundle, pass the exact admitted tuple to `native_manifest(..., skill_pins=pins)`. At export, pass the same `skill_pins` and installed `registry`. The archive includes the selected `procedure/SKILL.md`; its SHA-256 must match the trusted pin in the root manifest. Older source-only task packages keep their original wire format.

`run_graph_fixture` is the offline exercise entry point. `admit_api_graph` pins a separately authorised source hash, tool scope and output ceiling for an API-mode run. `run_api_graph` takes an application-owned adapter, the business workflow and a different checkpoint database. Adapter preparation is side-effect-free. Sending uses the durable grant once. Lookup reconciles the existing intent with a trusted response. The bounded text protocol and receipt/cost validation are exercised with a counted synthetic transport. The application adapter owns authorised source selection, current prices, authenticated networking and the live capability checks.

## HTTP routes on this branch

The table above is still the core mapping. These are the routes the FastAPI service actually registers, and how each one relates to that mapping. Release 1 is the first group. Release 2 routes stay in the service and are labelled as such in the shell.

| Route | Release | Core call today |
| --- | --- | --- |
| `GET /api/health`, `GET /api/session`, `GET /api/capabilities` | 1 | Application. Capabilities report `paid_api_enabled` from settings. |
| `GET/POST/PATCH /api/projects`, documents, sources | 1 | Application CRUD. `POST /api/projects/{id}/documents` clashes with PR #2. Provisional lead decision, awaiting Roshan and Astra: PR #2's store is the main record. The route delegates there when that package is installed. Until then responses set `record_status` to `provisional` and `canonical_store` to `pr2_pending`. |
| `POST /api/projects/{id}/runs` | 1 | Dashboard planner and job queue. It calls `Workflow.admit`, then mirrors the dashboard status into that core run so the snapshot agrees. It does not call `claim` or `complete`. `POST /api/graph/fixture` is the call that drives `run_graph_fixture`. |
| `GET /api/runs/{id}/events/history` | 1 | Dashboard `run_events`, plus `core_events` from `Workflow.events`. The cursors are separate. |
| `GET /api/runs/{id}/events` | 1 | SSE transport over the dashboard event log. `Last-Event-ID` skips that cursor. It does not replace `Workflow.events`. |
| `POST /api/runs/{id}/pause`, `resume`, `cancel` | 1 | Dashboard run row. Not yet `Workflow.control`. |
| `GET /api/tasks/{id}/export`, `POST /api/tasks/{id}/results` | 1 | Dashboard ZIP and import. Not yet `export_native_task` / `import_native_result`. See `docs/DECISIONS_FOR_CODEX.md`. |
| `POST /api/projects/{id}/assumptions`, `POST /api/projects/{id}/finance/calculate` | 1 | `customer_value`, `customer_scenarios`, `vendor_forecast`. The project service writes the indexed assumption projection and immutable `RevisionStore` snapshot together. Calculations use that snapshot. |
| `GET /api/projects/{id}/revisions/{record_id}/{version}` | 1 | Authenticated project-scoped inspection of a finance or cited-source revision, exact dependencies, historical content and current stale causes. |
| `GET /api/costs` | 1 | `CostLedger.summary` for the UTC month. Known, held, and uncertain ticks are separate. Native usage is not reported as zero. |
| `GET /api/history`, findings, artifacts, search, preferences, claims | 1 | Application view models and files. |
| `POST /api/demo/seed` | 1 | Fixture case. Creates a project and admits an example run. |
| `GET/POST /api/projects/{id}/signals`, `POST /api/projects/{id}/signals/search`, `POST /api/providers/{id}/probe` | 2 | Live search stays behind `VENTURELAB_RESEARCH_LIVE`. The Hacker News, GitHub, Crossref and OpenAlex clients are temporary until this search calls PR #4's adapters. The shell labels Signals as Release 2. |
| `GET /api/skills`, `POST /api/skills/{id}/run` | 1 | `SkillRegistry.load` and `run_local_skill` / `execute_skill`. |
| `POST /api/graph/fixture` | 2 | `run_graph_fixture`. Checkpoints go to `venturelab-app-graph-checkpoints.sqlite`, not `data/checkpoints.sqlite`. |
| `GET /api/learning` | 2 | Catalog of PR #2's nine concepts and Astra skill ids. It does not accept `understands` and it does not write `cur_mastery`. Project lessons are `GET /api/projects/{id}/learning/{concept_id}` once that module is mounted. |
| `POST /api/worker/tick` | 1 | Dashboard job queue, including expired-lease recovery. |

`venturelab demo`, `venturelab graph-demo` and `venturelab history` use Astra's CLI database, `data/venturelab.sqlite` by default. `venturelab serve` uses `data/venturelab-app.sqlite` unless `VENTURELAB_APP_DB` is set. The schemas can share one file: the dashboard usage table is `app_provider_requests`, and Astra's ledger keeps `provider_requests`.


For assumption edits, send `expected_version` from the most recent `revision_ref.version` (zero for the first version). A concurrent change or superseded evidence pin returns 409. Each optional `evidence` entry includes `source_id`, `version` and `locator`. Omitting the field inherits the previous pins. An empty list clears them. The project must allow local processing of each passage. Fixture evidence makes the dependent calculation fictional.

## Workbench search

Open search with Ctrl+K or Cmd+K. Arrow keys move through results, Enter opens the selection, and Escape closes the palette. Workbench actions are available immediately. Record results span all projects in the current local session. A selected run opens its workspace. Claim and source links preserve the project, record ID, store and version, including after a reload. A missing or revoked selection displays its unavailable state. The standalone benchmark distribution searches its own pages without making project API requests.

`GET /api/search?q=term` accepts up to 200 characters, trims surrounding whitespace and returns `query`, `projects`, `runs`, `claims` and `sources`. Each record group contains at most 20 matches. An empty term returns four empty groups. Search uses literal substrings in project names, run titles, claim assertions and source titles, and accepts record IDs. Source results carry metadata only. Their locations point to the exact matching revision. Search and claim inspection check current local processing grants, including grants on cited evidence and retained social-source expiry.
