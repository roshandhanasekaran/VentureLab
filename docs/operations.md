# Run the benchmark dashboard and recover the Astra core

## Local product benchmark dashboard

From the repository root, install the locked Python dependencies with the optional local service, then build the TypeScript dashboard using its pnpm lockfile.

```sh
uv sync --locked --extra graph --extra dashboard
pnpm --dir dashboard install --frozen-lockfile
pnpm --dir dashboard build
uv run --frozen venturelab dashboard
```

Open [VentureLab on the local machine](http://127.0.0.1:8765). The first launch computes a report and saves it to `data/benchmarks.sqlite`. On subsequent launches the service opens the saved history. Use **Run benchmarks** on Overview or Checks to save a new evaluation. The run selector reopens earlier results. Evaluations use the public inputs pinned in the package, so rerunning the same version can legitimately produce the same numbers.

Overview charts the selected run. Products opens an individual case with period, assumptions and comparison rows. Financials compares calculated and published measures in their original units. Evidence links each product to its source documents. Checks shows differences and held-out trials. Unknown measurements retain their status and do not contribute a numeric zero. The saved-snapshot view reads the bundled report when the local API is unavailable.

The optional FastAPI service binds to loopback. Use `--db PATH` to choose a benchmark history database, `--frontend DIRECTORY` for an alternative compiled frontend or `--port PORT` to pick another local port. Back up the SQLite database with SQLite's backup facility to preserve saved evaluations. The full commercial workflow has its own business and checkpoint databases.

For a terminal-only report, use either command below. The CLI writes JSON to standard output and does not need the browser or frontend build.

```sh
uv run --frozen venturelab benchmarks
uv run --frozen venturelab benchmarks --case catalyst
```

Use the [benchmark report](product-benchmarks.md) to look up case IDs, periods, source locators and any discrepancy that remains unresolved.

## Core workflow and skills

Run these commands from a checkout with Python 3.11 or newer and uv. A developer install includes the graph test dependencies. For a wheel install, select the `graph` extra to run the LangGraph worker. Dependency installation needs package access; the examples run locally once installed.

```sh
uv sync --locked --extra graph
uv run --frozen venturelab doctor
uv run --frozen venturelab skills list
uv run --frozen venturelab skills show venturelab-finance
uv run --frozen venturelab skills run venturelab-finance --example
uv run --frozen venturelab --log-json graph-demo
```

The demo consumes fictional exercise inputs using the installed procedures and local tool handlers. To run an individual skill on supplied data, copy its `example_input` object from `skills show`, replace the fictional values, and change `"fixture": true` to `"fixture": false` (or remove the field). Then use `skills run ID --input PATH`. A local non-fixture run reports `billing_kind=local` and zero provider charges. Use `--expected-hash HEX` to require the exact installed procedure bytes. Read the procedure's acceptance criteria before using a result for a real decision.

### What the commercial fixture executes

`graph-demo` admits the `commercial-v1` profile and uses all twelve catalog procedures. Intake and scope establish the research inputs. Technology, market, signals and IP share a dependency on scope. The local worker claims and runs eligible sibling tasks concurrently, up to the workflow's three active leases, then joins their results for evidence review. Discovery, strategy, finance, funding and independent review consume versioned upstream results. The approved case proceeds to learning and then publication. [Graph worker](../src/venturelab/graph_worker.py) · [Parallelism checks](../tests/test_graph_worker.py)

Admission stores the source snapshot hash, stage map, tool/output limits, human-input policy, and each installed skill's ID, role, semantic version and exact SHA-256 in the business database. Changes to those inputs or the procedure bytes prevent replay under the same run ID. LangGraph's separate SQLite database stores the execution cursor. To reopen the old run, restore the matching procedure distribution and both database files.

## Resume after a human decision

Choose a separate run ID for this example. Keep the run ID, business database, checkpoint path and human-input option consistent between invocations. The second command reads one answer from standard input.

```sh
uv run --frozen venturelab graph-demo --run-id human-demo --require-human
uv run --frozen venturelab graph-demo --run-id human-demo --require-human --answer-stdin
```

Use `--db PATH` for canonical records and `--checkpoints PATH` for LangGraph execution state. Restrict access to both files. Keep them on local storage shared by the worker processes. Use a consistent backup of both databases while workers are stopped and include any application-managed immutable files. SQLite's backup API includes committed changes in WAL mode. Restore to a separate directory and compare run state, accepted outputs and event cursor before resuming.

## Operational logs

`--log-json` precedes the command. Standard output carries the command's JSON result. Standard error carries operational JSON lines. For example:

```sh
uv run --frozen venturelab --log-json graph-demo --run-id logged-case 2>> venturelab-case.jsonl
```

Use a new run to observe transitions. Completed runs reuse saved results, so replay can emit no new workflow transitions. Workflow events include a timestamp, severity, event kind, per-run sequence and keyed run reference; task events can include a task reference and stage. The CLI key is process-local. For stable service-side correlation pass a private random key of at least 32 bytes to `OperationalLog.to_stream(..., correlation_key=...)`. Store that key outside the repository. The event stream omits raw IDs, source text, prompts, answers, credentials, exception messages and model output. Command results and the local business database can contain user inputs and need their own access controls.

Workflow events are emitted after the database commit. A rollback produces no committed event. A process can exit between commit and emission, and a log sink can fail. For an audit, recover the authoritative sequence through `Workflow.events(run_id, after_seq=...)` and the current state through `Workflow.snapshot(run_id)`. A standalone skill run can emit a local outcome without a workflow sequence. It does not create a durable run. The library attaches logging only when supplied with an `OperationalLog`.

## Worker recovery decisions

| Observed state | Operator or adapter action |
| --- | --- |
| A local graph or fixture worker was killed before dispatch | Start the same command with the original run ID and database paths. On a supported Linux host the next claim can recover the task immediately. The committed journal records `local_owner_exited_queued`, `local_owner_exited_failed` or `local_owner_exited_cancelled` according to the retry budget and run control. |
| Another worker still owns the stage, or its exit cannot be verified | Read `pending_leases.next_deadlines` in the CLI or graph response. Each entry contains `stage`, `retry_at_unix` and `retry_after_seconds`. Retry at that deadline, or earlier once the local exit can be verified. Polling the parked graph leaves its checkpoint and event sequence unchanged. |
| Ready or an expired local lease | Resume the same run and thread. The business database determines which work remains eligible. |
| Waiting for input | Read the pending question, provide the decision on the same run, and preserve its input history. |
| Run paused or cancellation requested | Read the durable controls before scheduling new work. Verify any outstanding external call before confirming remote cancellation. |
| External dispatch uncertain | Look up the linked intent. Reconcile it with a trusted transport receipt. Preserve its budget hold and avoid another send. |
| Provider pending | Resume polling or apply a trusted completion for the same request. An acknowledgement alone leaves the task pending. |
| Verified result waiting for a local commit | Retry applying the saved result. Reuse the verified bytes and receipt. |
| Changed skill pin, input hash or tool grant | Inspect the original run and installed version. Reproduce the pinned environment or admit a new run with the intended changes. |
| Partial or failed review | Inspect findings, failed branch and remaining repair budget. Successful siblings have durable results. |

Immediate recovery applies to workers that opted into process ownership when they claimed the task. It requires a matching Linux boot, PID namespace, user and procfs view. A live PID with a different recorded start time indicates reuse only if both readings share a known time namespace. Restricted procfs, legacy leases and other operating systems can require waiting for the original deadline. If procfs becomes unreadable while the owner is running, its heartbeat or completion may also have to wait for access to return. A granted external send stays in reconciliation across worker death and lease expiry. [SIGKILL, live lease and migration tests](../tests/test_local_worker_recovery.py)

The API graph accepts a trusted, text-only Responses transport. Its request body has exactly four fields: `model`, `input`, `max_output_tokens` and `instructions`. The worker checks the bytes against the request intent, checks the model and output ceiling, and compares `instructions` to the pinned procedure. The byte-based input bound includes the input, instructions and framing allowance. The adapter is responsible for pricing additional model-specific overhead, respecting timeout and disabling automatic SDK retries. An out-of-scope tool or changed procedure is rejected before a dispatch grant.

The independent crash cases terminate a subprocess immediately after a local result commit, after a synthetic provider send, and after accepting a synthetic provider receipt. Recovery reopens the business and checkpoint stores. The synthetic transport keeps a separate durable send log so the test can count external effects independently, verify one send per task and reconcile the ledger. A parked human decision also survives repeated polling and reopening. [Crash acceptance tests](../tests/test_graph_acceptance.py)

The workbench xAI worker uses a dated model snapshot, operator-verified context and tariff ceilings, and project and source grants. Paid execution defaults off. Its local capability check reads configuration and installed components. Confirm account entitlement separately. See [xAI project worker](xai-worker.md) for configuration, spending bounds and recovery. The [native Grok routine guide](native-routine.md) covers the separate subscription webhook and manual return.

## Verify a checkout and its distribution

Run `python scripts/verify_core.py --python 3.12` from the repository root. The script runs lint, formatting checks and the full test suite, builds the source distribution and wheel, installs the base wheel in a fresh environment, executes all twelve packaged examples, installs the optional graph extra and checks a repeated graph run. It creates temporary environments and databases; package installation can use the network.


## Back up and restore a local installation

Stop the workbench and workers before a full backup so the application database, checkpoint databases and generated files represent the same point in time. The following commands use the default data layout. Use the same directory for all configured state and ledger files or back up external locations separately.

```sh
uv run --locked venturelab backup data backups/venturelab-001
uv run --locked venturelab restore backups/venturelab-001 restored/venturelab-001
```

Each command requires a new destination. The backup uses SQLite's backup API for database files and hashes checked copies of regular files. Restore verifies the manifest and database integrity before publishing the restored directory. It omits the session signing key so the restored service can issue a fresh local session. Set `VENTURELAB_DATA_ROOT`, `VENTURELAB_APP_DB`, `VENTURELAB_SESSION_SECRET_FILE` and any external paths to the restored installation before starting it. Protect the backup as project data.

### Private service on one Linux host

The optional [systemd unit](../deploy/systemd/venturelab.service) assumes an installed checkout and compiled dashboard in `/srv/venturelab`, a dedicated `venturelab` user and group, and all working data in `/var/lib/venturelab`. Build the frontend and install the locked Python environment at that path before installing the unit. Keep the checkout readable by the service user. The service manager creates the private state directory. Optional site settings and credentials belong in a root-owned mode-0600 `/etc/venturelab/venturelab.env`. With the service started, open the workbench on the host or use an SSH tunnel to its loopback port. Stop the service before a full directory backup and start it again after the snapshot is complete.
