"""SQLite job queue. Completed work is committed before the next job starts.

PROVISIONAL recovery behaviour. Codex Astra owns leases and crash design. See VL-003.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from venturelab.services.operations import add_event, execute_task, refresh_run_status
from venturelab.settings import Settings
from venturelab.storage.orm import JobRow, RunRow, TaskRow
from venturelab.util import new_id, utcnow


def _plus(seconds: int) -> str:
    return (
        (datetime.now(UTC) + timedelta(seconds=seconds))
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _lock_legacy_queue(session):
    connection = session.connection().connection.driver_connection
    if not connection.in_transaction:
        connection.execute("BEGIN IMMEDIATE")


def recover_expired(session: Session) -> int:
    _lock_legacy_queue(session)
    now = utcnow()
    recovered = 0
    jobs = session.scalars(select(JobRow).where(JobRow.status == "leased")).all()
    for job in jobs:
        if job.lease_expires_at and job.lease_expires_at < now:
            job.lease_owner = None
            job.lease_expires_at = None
            job.updated_at = now
            if job.attempts >= 3:
                job.status = "failed"
                job.last_error = "Lease expired too many times."
            else:
                job.status = "queued"
            recovered += 1
    return recovered


def lease_one(session: Session) -> JobRow | None:
    _lock_legacy_queue(session)
    jobs = session.scalars(select(JobRow).where(JobRow.status == "queued").order_by(JobRow.created_at)).all()
    for job in jobs:
        if job.run_id:
            run = session.get(RunRow, job.run_id)
            if run is not None and (
                run.runtime == "workflow-v1" or run.status in {"paused", "cancelled", "cancel_requested"}
            ):
                continue
        if job.task_id:
            task = session.get(TaskRow, job.task_id)
            if task is None or not _dependencies_succeeded(session, task):
                continue
        job.status = "leased"
        job.lease_owner = new_id("worker")
        job.lease_expires_at = _plus(30)
        job.attempts = int(job.attempts or 0) + 1
        job.updated_at = utcnow()
        return job
    return None


def _dependencies_succeeded(session: Session, task: TaskRow) -> bool:
    for dependency_id in task.dependencies_json or []:
        dependency = session.get(TaskRow, dependency_id)
        if dependency is None or dependency.status != "succeeded":
            return False
    return True


def process_available(session_factory, settings: Settings, limit: int = 25) -> int:
    from .staging import reconcile_publications

    reconcile_publications(session_factory, settings)
    session = session_factory()
    try:
        recover_expired(session)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    from venturelab.workflow import Workflow

    from .project import step

    workflow = Workflow(settings.app_db)
    processed = 0
    for _ in range(limit):
        if step(session_factory, settings, workflow):
            processed += 1
            continue
        session = session_factory()
        job_id = None
        try:
            job = lease_one(session)
            if job is None:
                session.rollback()
                break
            job_id = job.id
            owner = job.lease_owner
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

        session = session_factory()
        try:
            _lock_legacy_queue(session)
            job = session.get(JobRow, job_id)
            if (
                job is None
                or job.status != "leased"
                or job.lease_owner != owner
                or job.lease_expires_at <= utcnow()
            ):
                session.rollback()
                continue
            task = session.get(TaskRow, job.task_id) if job and job.task_id else None
            if task is None:
                raise RuntimeError("Leased job has no task.")
            execute_task(session, settings, task)
            job.status = "succeeded"
            job.lease_owner = None
            job.lease_expires_at = None
            job.updated_at = utcnow()
            session.commit()
            processed += 1
        except Exception as exc:
            session.rollback()
            _fail_job(session_factory, job_id, owner, exc)
            processed += 1
        finally:
            session.close()
    return processed


def _fail_job(session_factory, job_id: str | None, owner: str, exc: Exception) -> None:
    if job_id is None:
        return
    session = session_factory()
    try:
        _lock_legacy_queue(session)
        job = session.get(JobRow, job_id)
        if job is None or job.status != "leased" or job.lease_owner != owner:
            return
        job.status = "failed"
        job.last_error = str(exc)[:500]
        job.updated_at = utcnow()
        if job.task_id:
            task = session.get(TaskRow, job.task_id)
            if task is not None:
                task.status = "failed"
                task.updated_at = utcnow()
                run = session.get(RunRow, task.run_id)
                if run is not None:
                    add_event(
                        session,
                        run,
                        "task_failed",
                        "worker",
                        {"task_id": task.id, "error": str(exc)[:300]},
                    )
                    refresh_run_status(session, run)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def worker_loop(session_factory, settings: Settings, stop) -> None:
    while not stop.is_set():
        try:
            process_available(session_factory, settings, limit=5)
        except Exception:
            pass
        stop.wait(0.4)
