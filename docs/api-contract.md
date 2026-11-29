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
