"""Wake canonical runs; only Workflow can grant a task and commit its result."""

import json
import time
from contextlib import nullcontext
from dataclasses import asdict
from types import SimpleNamespace

from venturelab.appkit.inputs import validated_finance_assumptions
from venturelab.finance.presentation import present_case
from venturelab.services import operations as ops
from venturelab.services import project_runtime as rt
from venturelab.skill_tools import fixture_skill_inputs, run_task_skill, stage_assignment
from venturelab.skill_tools.gates import GATE_VERSION, gate_implementation_pin
from venturelab.skills import SkillRegistry
from venturelab.storage.orm import AssumptionRow, RunRow
from venturelab.workflow import Conflict

from .staging import publication_pack


def _finance_inputs(data, assumption):
    customer, vendor = assumption["customer"], assumption["vendor"]
    validated_finance_assumptions(customer, vendor)
    data.update(
        assumptions_version=assumption["id"],
        customer={
            "annual_energy_bill": customer["total_energy_bill_gbp"],
            "addressable_share": customer["addressable_share"],
            "cost_reduction": customer["reduction_on_addressable"],
            "annual_subscription": customer["annual_subscription_gbp"],
            "annual_maintenance": customer["annual_maintenance_gbp"],
            "installation": customer["installation_gbp"],
        },
        vendor={
            "annual_subscription": vendor["prepaid_subscription_gbp"],
            "installation_fee": vendor["installation_fee_gbp"],
            "installation_cost": vendor["installation_direct_cost_gbp"],
            "monthly_service_cost": vendor["recurring_direct_cost_gbp"],
            "acquisition_cost": vendor["cac_per_new_site_gbp"],
            "monthly_opex": vendor["fixed_opex_per_month_gbp"],
            "opening_cash": vendor["opening_cash_gbp"],
        },
    )
    starts = vendor["new_sites_per_month"]
    data["sales_months"] = [
        {
            "eligible_starts": starts,
            "deployment_capacity": starts,
            "renewals": None if vendor["renew_expiring"] else 0,
        }
        for _ in range(vendor["horizon_months"])
    ]


def _fixture(session, settings, lease, prepared):
    with rt.transaction(session, write=True) as (db, engine):
        engine.heartbeat(lease, lease_seconds=600)
        plan = rt.load_plan(db, lease.run_id)
        if rt.digest(plan) != engine._run(db, lease.run_id)["seed"]:
            raise ValueError("The project fixture plan has changed since admission.")
        if plan["profile"] == "branch-test-v1":
            task = engine._task(db, lease.run_id, lease.task_id)
            failed = lease.stage == "bad-branch" and task["round"] == 0
            engine.complete(
                lease,
                summary="Injected fixture failure" if failed else "Checked deterministic branch",
                status="failed" if failed else "succeeded",
            )
            return
        registry = SkillRegistry.load()
        if (
            plan["skills"] != {p.skill_id: asdict(p) for p in registry.pins}
            or plan["gate_version"] != GATE_VERSION
            or plan["gate_pin"] != gate_implementation_pin()
            or plan["fixture_inputs_hash"] != rt.digest(fixture_skill_inputs())
        ):
            raise ValueError("The project runtime differs from the admitted fixture and skill versions.")
        previous = {
            r["stage"]: json.loads(r["record"])["output"]
            for r in db.execute(
                """WITH RECURSIVE upstream(id) AS (SELECT parent FROM wf_edges WHERE child=?
               UNION SELECT parent FROM wf_edges JOIN upstream ON child=id)
               SELECT stage,record FROM app_workflow_outputs JOIN upstream ON task_id=id ORDER BY rowid""",
                (lease.task_id,),
            )
        }
        assumption = plan["assumption"]
        if lease.stage == "independent_review":
            # Reconcile against the project's pinned model, including short-horizon scenarios.
            skill_id = "venturelab-review"
            payload = fixture_skill_inputs()[skill_id]
            expected = present_case(assumption["customer"], assumption["vendor"], plan["labels"])
            finance = previous["finance"]
            payload.update(
                target_version=assumption["id"],
                checks=[
                    *previous["evidence_review"]["checks"],
                    {
                        "label": "project customer net benefit",
                        "actual": finance["customer"]["first_year_net_benefit"],
                        "expected": expected["customer"]["first_year_net_benefit_gbp"],
                        "unit": "GBP",
                    },
                ],
            )
        else:
            skill_id, payload = stage_assignment(lease.stage, previous)
        if lease.stage == "intake":
            project = plan["project"]
            payload.update(
                project=project["name"],
                objective=project["objective"] or "Evaluate the fictional case",
                geography=project["geography"] or "Unspecified",
            )
        elif lease.stage == "finance":
            _finance_inputs(payload, assumption)
        snap = rt.public_run(session, session.get(RunRow, lease.run_id))
        view = next(t for t in snap["tasks"] if t["id"] == lease.task_id)
        record = run_task_skill(registry, registry.pin(skill_id), rt.envelope(view), payload)
        result = record["result"]
        decision = (
            record["output"]["decision"]
            if lease.stage == "independent_review" and result["status"] == "succeeded"
            else None
        )
        run = session.get(RunRow, lease.run_id)
        project = SimpleNamespace(**plan["project"])
        # Keep fixture labels even when a user project runs a fictional demonstration.
        project.data_class, project.fictional = "fixture", True
        if lease.stage == "intake":
            claim_id = ops._claim(
                session,
                project,
                run,
                SimpleNamespace(id=lease.task_id),
                "The exercise uses fictional assumptions; no field evidence has been established.",
                "assumed",
            )
            result["claim_ids"] = [claim_id]
        if lease.stage == "publish":
            current = session.get(AssumptionRow, assumption["id"])
            canonical = ops.public_assumption(current) if current else None
            if (
                not canonical
                or current.project_id != lease.project_id
                or any(
                    canonical.get(field) != assumption.get(field)
                    for field in ("customer", "vendor", "revision_ref")
                    if field in assumption
                )
            ):
                raise ValueError("The pinned financial input has changed.")
            model = present_case(assumption["customer"], assumption["vendor"], plan["labels"])
            artifacts = ops.commit_model_artifacts(session, project, current, prepared)
            record["artifacts"] = [{"id": a["id"], "sha256": a["content_hash"]} for a in artifacts]
            if model["cash_increased_while_loss"]:
                finding_id = ops._finding(
                    session,
                    project,
                    run,
                    "major",
                    "Cash rose while the operating result was a loss.",
                    "Compare operating cash flow and operating result in the pinned model.",
                )
                result["finding_ids"] = [finding_id]
        session.flush()
        if record.get("artifacts"):
            result["output_artifact_ids"] = [item["id"] for item in record["artifacts"]]

        def store(db, _result):
            db.execute(
                "INSERT INTO app_workflow_outputs VALUES(?,?,?,?)",
                (lease.task_id, lease.run_id, lease.stage, json.dumps(record)),
            )

        engine.submit(
            lease.run_id,
            lease.task_id,
            result,
            lease=lease,
            decision=decision,
            commit_records=store,
            records_hash=rt.digest(record),
        )


def _stage_publication(factory, settings, lease, pack_id):
    if lease.stage != "publish":
        return []
    # The lengthy external render holds neither the SQLite write lock nor a read snapshot.
    with factory() as session, rt.transaction(session) as (db, _):
        plan = rt.load_plan(db, lease.run_id)
        assumption = plan["assumption"]
        project = SimpleNamespace(**plan["project"])
        project.fictional, project.data_class = True, "fixture"
        frozen = SimpleNamespace(
            id=assumption["id"],
            version=assumption["version"],
            customer_json=assumption["customer"],
            vendor_json=assumption["vendor"],
        )
    model = present_case(assumption["customer"], assumption["vendor"], plan["labels"])
    return ops.prepare_model_artifacts(
        settings, project, SimpleNamespace(id=lease.run_id), frozen, model, pack_id=pack_id
    )


def _provider_wakeups(session_factory):
    """Throttle read-only receipt lookups across workers and process restarts."""
    with session_factory.begin() as session, rt.transaction(session, write=True) as (db, _):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='provider_requests'").fetchone():
            return []
        now = time.time()
        rows = db.execute(
            """SELECT DISTINCT t.run_id FROM wf_tasks t JOIN app_workflow_plans a ON a.run_id=t.run_id
                JOIN provider_requests p ON p.intent_id=t.dispatch_id AND p.task_id=t.task_id AND p.run_id=t.run_id
                LEFT JOIN app_provider_poll w ON w.run_id=t.run_id
                WHERE (w.next_poll IS NULL OR w.next_poll<=?) AND (
                    (t.status IN ('waiting_provider','dispatch_unknown') AND p.provider_request_id IS NOT NULL)
                    OR (t.status='waiting_commit' AND t.stage!='independent_review'))
                ORDER BY t.run_id LIMIT 32""",
            (now,),
        ).fetchall()
        wake = [(r[0], "api") for r in rows]
        db.executemany(
            "INSERT INTO app_provider_poll VALUES(?,?) ON CONFLICT(run_id) DO UPDATE SET next_poll=excluded.next_poll",
            [(run, now + 30) for run, _ in wake],
        )
    return wake


def step(session_factory, settings, engine):
    with session_factory() as session, rt.transaction(session) as (db, _):
        eligible = [
            (r[0], r[1])
            for r in db.execute("""SELECT p.run_id,r.mode FROM app_workflow_plans p JOIN wf_runs r ON r.run_id=p.run_id
          WHERE EXISTS(SELECT 1 FROM wf_tasks t WHERE t.run_id=r.run_id AND t.status='running')
          OR (r.control='active' AND (SELECT count(*) FROM wf_tasks t WHERE t.run_id=r.run_id AND t.status IN
              ('running','waiting_native','waiting_provider','dispatch_unknown'))<r.max_parallel
              AND EXISTS(SELECT 1 FROM wf_tasks t WHERE t.run_id=r.run_id AND t.status='queued' AND NOT EXISTS
                (SELECT 1 FROM wf_edges e JOIN wf_tasks parent ON e.parent=parent.task_id
                 WHERE e.child=t.task_id AND parent.status!='succeeded'))) ORDER BY p.rowid""")
        ]
    if settings.paid_api_enabled:
        eligible = list(dict.fromkeys([*eligible, *_provider_wakeups(session_factory)]))
    for run_id, mode in eligible:
        if mode == "api":
            from .api_mode import api_capability, run_api_workflow

            if not api_capability(settings)["enabled"]:
                continue
            before = engine.snapshot(run_id)["sequence"]
            run_api_workflow(settings, run_id)
            if engine.snapshot(run_id)["sequence"] != before:
                return True
            continue
        lease = engine.claim(run_id, "project-worker", lease_seconds=600, local_process=True)
        if lease is None:
            continue
        if mode in ("assisted", "native_webhook"):
            engine.handoff(lease)
        else:
            try:
                scope = (
                    publication_pack(session_factory, settings, lease)
                    if lease.stage == "publish"
                    else nullcontext(None)
                )
                with scope as pack_id:
                    prepared = _stage_publication(session_factory, settings, lease, pack_id)
                    with session_factory() as session:
                        _fixture(session, settings, lease, prepared)
                        session.commit()
            except Conflict:
                # Cooperatively settle an operator cancellation. A lost lease stays fenced.
                try:
                    engine.confirm_cancel(run_id, lease.task_id, lease=lease)
                except Conflict:
                    pass
            except Exception:
                engine.abandon_fixture_attempt(lease)
                raise
        return True
    return False
