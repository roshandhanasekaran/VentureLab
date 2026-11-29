"""Trusted application boundary for one bounded Responses request per workflow task.

The transport calls begin before submitting. Only the winning begin call grants
a send. On process loss recover the intent and reconcile with provider evidence.
No method in this module performs external I/O.
"""

from venturelab.contracts import TaskIdentity, TaskResult, Usage
from venturelab.providers import CostLedger, RequestIntent, ResponseOutcome, accept_response
from venturelab.workflow import Conflict, Lease, Workflow


class APIDispatch:
    def __init__(self, workflow: Workflow, ledger: CostLedger):
        if not workflow.path.samefile(ledger.path):
            raise ValueError("workflow and cost ledger must share a database")
        self.workflow = workflow
        self.ledger = ledger
        with self.workflow._tx() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS wf_api_dispatch (
                       task_id TEXT PRIMARY KEY REFERENCES wf_tasks, intent_id TEXT NOT NULL UNIQUE
                       REFERENCES provider_requests, outcome TEXT, verified_result TEXT)""")

    def begin(self, lease: Lease, intent: RequestIntent) -> str:
        """Reserve and fence a single send. intent.input_hash identifies the priced wire request."""
        with self.workflow._tx() as db, self.ledger.in_transaction(db) as ledger:
            self.workflow._fence(db, lease)
            run = self.workflow._run(db, lease.run_id)
            if run["mode"] != "api" or run["control"] != "active":
                raise Conflict("paid dispatch requires an active API run")
            if lease.project_id != run["project_id"] or (
                intent.project_id,
                intent.run_id,
                intent.task_id,
            ) != (run["project_id"], lease.run_id, lease.task_id):
                raise Conflict("request does not belong to the leased task")
            ledger.reserve(intent)
            ledger.begin_dispatch(intent.intent_id)
            db.execute(
                "INSERT INTO wf_api_dispatch(task_id,intent_id) VALUES(?,?)",
                (lease.task_id, intent.intent_id),
            )
            db.execute(
                """UPDATE wf_tasks SET status='dispatch_unknown',dispatch_id=?,token=NULL,expires=NULL
                          WHERE task_id=?""",
                (intent.intent_id, lease.task_id),
            )
            self.workflow._event(db, lease.run_id, "api_dispatch_granted", lease.task_id, lease.owner)
        return intent.intent_id

    def _context(self, db, run_id, task_id, intent_id=None):
        run = self.workflow._run(db, run_id)
        task = self.workflow._task(db, run_id, task_id)
        link = db.execute("SELECT * FROM wf_api_dispatch WHERE task_id=?", (task_id,)).fetchone()
        if (
            run["mode"] != "api"
            or link is None
            or task["dispatch_id"] != link["intent_id"]
            or (intent_id is not None and link["intent_id"] != intent_id)
        ):
            raise Conflict("expected the assigned provider intent")
        identity = TaskIdentity(
            schema_version=1,
            project_id=run["project_id"],
            run_id=run_id,
            task_id=task_id,
            input_manifest_hash=task["input_hash"],
        )
        return identity, task, link

    def recover(self, run_id, task_id):
        """Return the observation needed to reconcile a lost send or apply a saved result."""
        with self.workflow._tx(write=False) as db, self.ledger.in_transaction(db) as ledger:
            _, task, link = self._context(db, run_id, task_id)
            record = ledger.record(link["intent_id"])
            return {
                "intent_id": link["intent_id"],
                "state": record.dispatch_state,
                "workflow_status": task["status"],
                "provider_request_id": record.provider_id,
                "outcome": link["outcome"],
                "result_pending": bool(link["verified_result"])
                and not db.execute("SELECT 1 FROM wf_results WHERE task_id=?", (task_id,)).fetchone(),
            }

    def receive(
        self, run_id, task_id, intent_id, response, *, decision=None, commit_records=None, records_hash=None
    ):
        """Receive only from a trusted transport associated with this specific send.

        Persist billing even for unusable model output. Retain normalized terminal
        results so an application record-write failure can be retried without
        dispatch or receipt redelivery. Model-provided usage never settles costs.
        """
        error = None
        with self.workflow._tx() as db, self.ledger.in_transaction(db) as ledger:
            identity, task, link = self._context(db, run_id, task_id, intent_id)
            previous_state = ledger.record(intent_id).dispatch_state
            outcome = accept_response(ledger, intent_id, identity, response, mode="api")
            if outcome.status in ("pending", "unknown_response"):
                # Delayed acknowledgements must not undo an accepted terminal response.
                if link["verified_result"]:
                    previous = TaskResult.model_validate_json(link["verified_result"])
                    return ResponseOutcome(
                        link["outcome"], previous if link["outcome"] == "accepted" else None
                    )
                if outcome.status == "pending" and task["status"] != "waiting_provider":
                    db.execute("UPDATE wf_tasks SET status='waiting_provider' WHERE task_id=?", (task_id,))
                    self.workflow._event(db, run_id, "api_dispatch_acknowledged", task_id)
                elif outcome.status == "unknown_response" and previous_state == "dispatching":
                    self.workflow._event(db, run_id, "api_response_unknown", task_id)
                return outcome

            result = outcome.result
            if result is None:
                usage = Usage(billing_kind="api", actual_cost_usd=ledger.record(intent_id).actual_cost_usd)
                result = TaskResult(
                    **identity.model_dump(),
                    status="failed",
                    summary=f"Provider outcome: {outcome.status}",
                    usage=usage,
                )
            if link["verified_result"]:
                # A later cost receipt does not rewrite the original task snapshot.
                previous = TaskResult.model_validate_json(link["verified_result"])
                if outcome.status != link["outcome"] or result.model_dump(
                    exclude={"usage"}
                ) != previous.model_dump(exclude={"usage"}):
                    raise Conflict("conflicting terminal output for this intent")
                result = previous
            else:
                db.execute(
                    "UPDATE wf_api_dispatch SET outcome=?,verified_result=? WHERE task_id=?",
                    (outcome.status, result.model_dump_json(), task_id),
                )
                db.execute("UPDATE wf_tasks SET status='waiting_commit' WHERE task_id=?", (task_id,))
                self.workflow._event(db, run_id, "api_terminal_response", task_id)
            db.execute("SAVEPOINT apply_workflow_result")
            try:
                self.workflow._submit(
                    run_id,
                    task_id,
                    result,
                    dispatch_id=intent_id,
                    decision=decision,
                    commit_records=commit_records,
                    records_hash=records_hash,
                    api_db=db,
                )
            except Exception as exc:
                db.execute("ROLLBACK TO apply_workflow_result")
                error = exc
            db.execute("RELEASE apply_workflow_result")
        if error is not None:
            raise error
        return ResponseOutcome(outcome.status, result if outcome.status == "accepted" else None)

    def apply_pending(
        self, run_id, task_id, intent_id, *, decision=None, commit_records=None, records_hash=None
    ):
        """Retry committing a durably saved terminal response after an application failure."""
        with self.workflow._tx() as db:
            _, _, link = self._context(db, run_id, task_id, intent_id)
            if not link["verified_result"]:
                raise Conflict("no terminal provider response to apply")
            result = TaskResult.model_validate_json(link["verified_result"])
            return self.workflow._submit(
                run_id,
                task_id,
                result,
                dispatch_id=intent_id,
                decision=decision,
                commit_records=commit_records,
                records_hash=records_hash,
                api_db=db,
            )

    def reconcile_cost(self, run_id, task_id, intent_id, receipt):
        """Apply a trusted billing receipt after a known outcome whose initial cost was missing."""
        with self.workflow._tx() as db, self.ledger.in_transaction(db) as ledger:
            _, _, link = self._context(db, run_id, task_id, intent_id)
            if not link["verified_result"] or not isinstance(receipt, dict):
                raise Conflict("a terminal provider outcome is required")
            provider_id = receipt.get("id")
            prior = ledger.record(intent_id)
            if not provider_id or provider_id != prior.provider_id:
                raise Conflict("billing receipt does not match this response")
            usage = receipt.get("usage")
            if not isinstance(usage, dict) or type(usage.get("cost_in_usd_ticks")) is not int:
                raise ValueError("expected verified provider cost ticks")
            ledger.reconcile(
                intent_id, actual_ticks=usage["cost_in_usd_ticks"], provider_request_id=provider_id
            )
            if prior.dispatch_state != "settled":
                self.workflow._event(db, run_id, "api_cost_reconciled", task_id)
