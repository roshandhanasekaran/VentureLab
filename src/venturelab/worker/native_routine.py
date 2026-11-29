"""One-use local dispatch grants for a verified native Grok Bot routine."""

import hashlib
import io
import re
import zipfile
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from venturelab.contracts import TaskResult, Usage
from venturelab.errors import AppError, ConflictError
from venturelab.handoff import canonical_json
from venturelab.research.errors import DestinationRejected
from venturelab.research.http import FetchExchange, FetchRequest, GuardedHTTPSConnection
from venturelab.research.safety import socket_resolver
from venturelab.services import project_results, project_runtime

_MAX_PAYLOAD = 2_000_000
_TABLE = """CREATE TABLE IF NOT EXISTS app_routine_submissions (
    task_id TEXT PRIMARY KEY REFERENCES wf_tasks(task_id),
    run_id TEXT NOT NULL REFERENCES wf_runs(run_id), dispatch_id TEXT NOT NULL,
    url_sha256 TEXT NOT NULL, package_sha256 TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('dispatch_unknown','started','rejected','not_sent')),
    http_status INTEGER, UNIQUE(run_id,task_id,dispatch_id)
)"""


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def capability(settings):
    """Verify the operator's local configuration without probing the remote routine."""
    url = settings.grok_routine_webhook_url
    reason = "Verify the routine access and its authenticated manual return route."
    try:
        parts = urlsplit(url)
        public_name = parts.hostname or ""
        valid = (
            parts.scheme == "https"
            and parts.port in (None, 443)
            and parts.username is None
            and parts.password is None
            and not parts.fragment
            and parts.path not in ("", "/")
            and re.fullmatch(r"(?:[a-zA-Z0-9-]+\.)+[A-Za-z]{2,63}", public_name)
            and not public_name.lower().endswith((".local", ".localhost", ".internal"))
            and url.isascii()
            and not any(c.isspace() or ord(c) < 33 or ord(c) == 127 or c == "\\" for c in url)
        )
    except ValueError:
        valid = False
    if not settings.grok_routine_manual_return_verified:
        pass
    elif not valid:
        reason = "Copy the external HTTPS trigger URL from the tested Bot routine."
    elif not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", settings.grok_routine_webhook_secret):
        reason = "Supply the routine's Bearer secret."
    elif _sha(url.encode()) != settings.grok_routine_verified_url_sha256:
        reason = "Confirm access to this exact routine URL after testing it."
    elif not 1 <= settings.request_timeout_seconds <= 120:
        reason = "Configure a request timeout between 1 and 120 seconds."
    else:
        return {
            "enabled": True,
            "code": "configured",
            "reason": "Operator-verified Grok Bot routine with authenticated manual result import.",
        }
    return {"enabled": False, "code": "webhook_not_configured", "reason": reason}


class _HTTPS:
    def __init__(self, timeout):
        self.timeout = timeout

    def exchange(self, request):
        parts = urlsplit(request.url)
        # The shared HTTPS implementation resolves and connects to the same
        # approved public address while verifying TLS for the original hostname.
        connection = GuardedHTTPSConnection(
            parts.hostname, 443, timeout=self.timeout, resolver=socket_resolver
        )
        try:
            path = parts.path + ("?" + parts.query if parts.query else "")
            connection.request("POST", path, body=request.body, headers=dict(request.headers))
            with connection.getresponse() as response:
                return FetchExchange(status=response.status)
        finally:
            connection.close()


def _receipt(row):
    return {field: row[field] for field in ("run_id", "task_id", "http_status")} | {
        "dispatch_state": row["state"],
        "return_mode": "manual_import",
    }


def submission_states(db, run_id):
    """Expose transport status independently from canonical task completion."""
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='app_routine_submissions'"
    ).fetchone():
        return {}
    return dict(db.execute("SELECT task_id,state FROM app_routine_submissions WHERE run_id=?", (run_id,)))


def has_submission(db, run_id, task_id, dispatch_id):
    """Only an actual durable send grant permits an authenticated manual return."""
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='app_routine_submissions'"
    ).fetchone():
        return False
    return (
        db.execute(
            """SELECT 1 FROM app_routine_submissions WHERE task_id=? AND run_id=? AND dispatch_id=?
           AND state IN ('started','dispatch_unknown')""",
            (task_id, run_id, dispatch_id),
        ).fetchone()
        is not None
    )


def _package(session, settings, run_id, task_id):
    bundle, _ = project_results.export(session, settings, run_id, task_id, for_dispatch=True)
    # Serialize exact UTF-8 contents of the server-generated ZIP, so timestamps
    # cannot change dispatch identity and the routine can read its JSON directly.
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        if sum(f.file_size for f in archive.infolist()) > _MAX_PAYLOAD:
            raise AppError(
                "webhook_payload_too_large", "The authorized handoff exceeds the bridge size limit.", 422
            )
        files = {f.filename: archive.read(f).decode("utf-8") for f in archive.infolist()}
    wire = canonical_json(
        {
            "schema_version": 1,
            "run_id": run_id,
            "task_id": task_id,
            "return_mode": "manual_import",
            "files": files,
        }
    )
    if len(wire) > _MAX_PAYLOAD:
        raise AppError(
            "webhook_payload_too_large", "The authorized handoff exceeds the bridge size limit.", 422
        )
    return wire


def _finish(bind, run_id, task_id, dispatch_id, state, http_status=None):
    with (
        Session(bind) as session,
        session.begin(),
        project_runtime.transaction(session, write=True) as (db, engine),
    ):
        row = db.execute("SELECT * FROM app_routine_submissions WHERE task_id=?", (task_id,)).fetchone()
        if row["dispatch_id"] != dispatch_id or row["run_id"] != run_id:
            raise ConflictError("The routine outcome does not belong to this dispatch.")
        if row["state"] != "dispatch_unknown":
            return _receipt(row)
        task = engine._task(db, run_id, task_id)
        if task["status"] in ("dispatch_unknown", "waiting_native"):
            if state == "started":
                engine.acknowledge(run_id, task_id, dispatch_id)
            elif state in ("rejected", "not_sent"):
                # Local transport failure. No model-generated output or charge is inferred.
                summary = (
                    f"The routine rejected the dispatch (HTTP {http_status})."
                    if state == "rejected"
                    else "The routine was not contacted because handoff or destination validation failed."
                )
                run = engine._run(db, run_id)
                result = TaskResult(
                    schema_version=1,
                    project_id=run["project_id"],
                    run_id=run_id,
                    task_id=task_id,
                    input_manifest_hash=task["input_hash"],
                    status="failed",
                    summary=summary,
                    usage=Usage(billing_kind="native_subscription", actual_cost_usd=None),
                )
                engine.submit(run_id, task_id, result, dispatch_id=dispatch_id)
        db.execute(
            "UPDATE app_routine_submissions SET state=?,http_status=? WHERE task_id=?",
            (state, http_status, task_id),
        )
        return _receipt(
            db.execute("SELECT * FROM app_routine_submissions WHERE task_id=?", (task_id,)).fetchone()
        )


def dispatch_routine(session, settings, run_id, task_id, *, http_transport=None):
    """Grant at most one POST. Concurrent requests and restarts return the observed state."""
    cap = capability(settings)
    if not cap["enabled"]:
        raise AppError(cap["code"], cap["reason"], 409)
    url, secret = settings.grok_routine_webhook_url, settings.grok_routine_webhook_secret
    verified_url_hash = _sha(url.encode())
    bind = session.get_bind()
    # Use an independent, committed write transaction before contacting a routine.
    # The caller's project lookup may already own a read-only transaction.
    with (
        Session(bind) as local,
        local.begin(),
        project_runtime.transaction(local, write=True) as (db, engine),
    ):
        run = engine._run(db, run_id)
        task = engine._task(db, run_id, task_id)
        if run["mode"] != "native_webhook":
            raise ConflictError("This task is outside native webhook mode.")
        db.execute(_TABLE)
        prior = db.execute("SELECT * FROM app_routine_submissions WHERE task_id=?", (task_id,)).fetchone()
        if prior is not None:
            return _receipt(prior)
        if project_runtime.load_plan(db, run_id).get("native_routine_url_sha256") != verified_url_hash:
            raise ConflictError(
                "The verified routine destination differs from the one admitted for this run."
            )
        dispatch_id = task["dispatch_id"]
        if not dispatch_id or task["status"] != "dispatch_unknown" or run["control"] != "active":
            raise ConflictError("The task is not available for native routine dispatch.")
        wire = _package(local, settings, run_id, task_id)
        fingerprint = _sha(wire)
        db.execute(
            """INSERT INTO app_routine_submissions VALUES(?,?,?,?,?,'dispatch_unknown',NULL)""",
            (task_id, run_id, dispatch_id, verified_url_hash, fingerprint),
        )
        engine._event(db, run_id, "routine_dispatch_granted", task_id)

    try:
        with Session(bind) as local:
            authorized = _package(local, settings, run_id, task_id)
            if (
                not capability(settings)["enabled"]
                or url != settings.grok_routine_webhook_url
                or secret != settings.grok_routine_webhook_secret
                or _sha(authorized) != fingerprint
            ):
                raise ConflictError("The native handoff no longer matches its grant.")
    except (AppError, ValueError):
        return _finish(bind, run_id, task_id, dispatch_id, "not_sent")

    request = FetchRequest(
        "POST",
        url,
        (
            ("Authorization", "Bearer " + secret),
            ("Content-Type", "application/json"),
        ),
        wire,
    )
    transport = http_transport if http_transport is not None else _HTTPS(settings.request_timeout_seconds)
    try:
        response = transport.exchange(request)
    except DestinationRejected:
        return _finish(bind, run_id, task_id, dispatch_id, "not_sent")
    except Exception:
        return _finish(bind, run_id, task_id, dispatch_id, "dispatch_unknown")
    status = response.status
    if type(status) is not int or not 100 <= status <= 599:
        return _finish(bind, run_id, task_id, dispatch_id, "dispatch_unknown")
    return _finish(bind, run_id, task_id, dispatch_id, "started" if status == 200 else "rejected", status)
