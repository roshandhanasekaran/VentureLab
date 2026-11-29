# VentureLab architecture decisions

The first supported environment is one local user, one application database and independent worker processes on the same host. The Python core has an installed CLI and public Python interfaces. Grok's FastAPI service will own authentication, project selection, the artifact store and all access from React. Finance and evidence checks run in the backend for both the UI and exported artifacts.

## Execution and ownership

| Mode | Work owner | Durable boundary |
| --- | --- | --- |
| Fixture | Local deterministic Python | Commit the pinned input, stage output and event through the same task-result transaction. The CLI persists the example, derives the decision packet from its recorded model and reopens it by run ID. |
| Assisted | Human transfers a bundle to and from native Grok | Check project and source grants at export. Pin source manifest, upstream result digests and human input. The authenticated import service accepts only a result for the assigned dispatch. |
| Native webhook | Native Grok routine | Save dispatch intent before sending. An acknowledgement advances to waiting for a result. An ambiguous response holds the assignment until reconciliation. |
| API | Optional Python provider worker | Reserve a conservative cost and durably record dispatch before network I/O. The account-wide ledger retains uncertain charges. A schema-valid response still requires task identity, evidence and output validation. |

### Workflow and recovery

`Workflow.admit` persists a run before the service returns its ID. A run ID binds its project, root input hash, mode and limits. Workers obtain fenced leases from `claim`; admission, claim, completion and events use SQLite write transactions. A lease includes the exact input digest, worker, and unique token. Expired leases are recovered on claim. A running worker extends its own lease through `heartbeat`. Native and uncertain external dispatches require a result or an explicit reconciliation decision. Keep provider side effects outside replayed graph nodes.

The original core profile joins three research branches at evidence review. A failed branch can be replaced while successful siblings remain available. Strategy can suspend for a human answer. A review repair creates a new round with immutable upstream result hashes. Exhausting the configured review budget yields a partial run. Publishing requires successful review. Persist external records and their manifest digest through the trusted callback to `Workflow.submit`. An exception rolls back both the records and the task completion. Binary storage needs the file protocol below.

Schema v4 adds optional process identity to locally executed leases. Recovery can atomically reclaim an unexpired pre-dispatch task when the same Linux host can prove its owning process exited. A migrated lease keeps its deadline. A durable external dispatch ID sends the task through reconciliation. Readers can display the blocked stage and remaining wait without advancing the run. [Operational details](operations.md#worker-recovery-decisions)

The optional LangGraph worker uses a separate asynchronous SQLite checkpointer. Its thread ID binds the application database identity and run ID. In the commercial workflow, intake and scope lead into feasibility, market, signals and IP. The evidence join then feeds discovery, strategy, finance, funding and independent review. Accepted review unlocks learning and publication. The original core workflow remains available under its own profile. V3 of the workflow schema pins the profile on admission and preserves the original topology for earlier runs.

```mermaid
flowchart TD
    intake[Intake] --> scope[Scope]
    scope --> tech[Technology feasibility] & market[Market] & signals[Signals] & ip[IP]
    tech & market & signals & ip --> evidence[Evidence review]
    evidence --> discovery[Customer discovery] --> strategy[Strategy] --> finance[Finance] --> funding[Funding]
    funding --> review{Independent review}
    review -->|Accept| learning[Learning] --> publish[Publish decision packet]
    review -->|Repair within budget| repair[Repair] --> evidence
    review -->|Repair budget exhausted| partial[Partial run]
```

At startup the worker verifies the stored run policy and skill hashes. Before external I/O it obtains a durable dispatch grant and reserves the bounded charge. After a crash it checks committed business records or recovers that same intent. A human answer is stored in the business database and resumes the same checkpoint thread. The answer influences the strategy output. The checkpoint cursor carries identifiers; durable business records hold the analytical output. The worker suppresses ambient tracing around graph execution. [Recovery and logging](operations.md)

### Storage, versions and event history

The core uses Python's SQLite driver to control `BEGIN IMMEDIATE` across processes. All writers for one account must share one file. Workflow tables use a component schema version. Grok's application migration should adopt the existing tables, preserve IDs and verify a populated v1 file before enabling its SQLAlchemy repositories. Preserve immutable versions and old reader behavior, or take a verified backup and perform an offline upgrade with a single reader/writer version.

`RevisionStore.append` uses an expected version and exact input revisions. It can store assumptions, models, reports and decisions. The terminal model depends on the assumptions, and the report and deck depend on the model. Reading a prior version returns its original content and approval, plus current stale causes. A copy-forward restore records its origin. A changed assumption requires recomputation and fresh approval of affected outputs.

Every run's snapshot and event cursor come from one read transaction. Poll from `events(after_seq=...)` or send the same sequence as the SSE event ID. On reconnect, discard already applied IDs and resume at the last applied one. If a client detects a gap, or a future retention policy has pruned its cursor, fetch a fresh snapshot. An operator's request to cancel stops new work; waiting for a remote cancellation acknowledgement is a visible state.

Store large artifacts under server-generated keys. Stage, validate and hash files before an atomic move on the same filesystem. Commit immutable manifest references, results and events together. At startup reconcile unreferenced files after a retention window. Snapshot the live database with SQLite's backup API, pin referenced file versions during the copy and validate hashes after restoring into a new directory. Test restoration before allowing shared private data.

### Cost and capability boundaries

The core `provider_requests` table and its ledger own paid execution. The project application's `app_provider_requests` may reference those intents or record native handoff observations. Only the core can reserve funds, grant a send, settle charges and release a hold. [Workbench integration](astra-integration-decisions.md)

One account uses one trusted policy and one ledger. USD ticks are integers worth one ten-billionth of a dollar. The run limit spans months. The monthly limit uses UTC dispatch time. Price an enforceable bound for input, output and tool units using operator-verified prices. The adapter supplies the bounded payload, model, timeout and an SDK retry limit of zero. Decline an unbounded request. Unknown native subscription usage has a null API cost. A model's own estimate cannot settle a provider receipt.

Count a completed request's total observed provider charge once even when the returned output is invalid. Release a reservation on verified non-execution. A dispatch with unknown execution holds both concurrency and budget until reconciliation. A completed response with missing price keeps a monetary hold and releases the execution slot. An overage is recorded in full and reduces remaining capacity.

### Trust and analytical review

Resolve user identity, project ownership, role, allowed tools, current dispatch and source grants on the server. Validation of an ID or JSON schema alone cannot establish any of these. Imported claims enter review with their original provenance. Take reviewer identity from the authenticated session. Use exact source versions, passage locators and independent judgments to evaluate support. Run the finance model against a frozen assumption set. Cross-check each rendered number, unit, period and version against the decision packet. A calculation can justify a conditional scenario while its input assumption is still open.

At the HTTP boundary use a server-side session, a loopback bind for local mode, explicit Origin/CSRF checks for mutations and an exact development origin. Private sources carry destination-specific egress permission. Web search queries, tool inputs and outbound bundles each need their own scope check. The fetch service should resolve and validate every destination at connection time, including redirects, enforce response limits and operate without access to local or metadata networks. Model text stays data. Fixed tools own navigation, extraction and file writes.

The core accepts typed records and a bounded native JSON result. For full result ZIPs the future importer must bound the compressed body, member count, per-file and aggregate expanded bytes while streaming. Reject duplicate or unsafe names, links, unexpected formats and checksum mismatches before staging. Any Office rendering belongs in an isolated worker with external updates and macros disabled.

### Future scale and finance extensions

Measure lock wait, oldest eligible task age, event lag and output store growth under real workload before changing the design. Multiple hosts need a shared transactional database with fencing, object storage and scoped identities. Migrate and verify one populated project and a replayed run before cutover. The current scheduler's work limit is per run; API concurrency is account-wide. The single-host service will need a separate global worker limit if it admits many simultaneous runs.

## Dashboard and core, interim

Two layers are still in use. Astra has chosen `apps/web` as the product dashboard and said project runs should admit, claim and submit through `Workflow`. The copy below is the interim mirror. It is not a committed result.

The dashboard `POST /api/projects/{id}/runs` path stores projects, files, jobs and its own task rows. It also calls `Workflow.admit` and then copies the dashboard status onto that core run, so `Workflow.snapshot` and `GET /api/runs/{id}` name the same status. The dashboard worker still does not call `claim` or `complete`. The copied status is a mirror, not a proof that the core graph executed the tasks, and not a dispatch receipt.

`POST /api/graph/fixture` is the path that uses the core. It calls `run_graph_fixture`, which admits the commercial profile and drives it to a terminal snapshot. Cost display reads `CostLedger.summary`. Finance display reads `customer_value`, `customer_scenarios` and `vendor_forecast`.

The project finance service writes the immutable assumption revision and its indexed dashboard projection in one SQLite transaction. A model revision pins that exact assumption. Each report, deck and workbook pins its model; PDF previews pin the corresponding report or deck. A source correction invalidates dependent results transitively, including results whose own assumption version has stayed the same. A historical calculation can still be reopened or exported with its original assumptions and current freshness. See [the API contract](api-contract.md).

The current vendor model supports opening equity, operating cash, receivables, payables, annually prepaid service and cohort renewals. For investment appraisal, define incremental period-end free cash flows, time-zero investment, rate period, currency and terminal assumptions in a distinct model version. Reconcile operating cash, capex, debt and equity before calculating valuation. Give IRR a typed ambiguity state for multiple sign changes. Advance this module when its inputs and independent cases exist.
