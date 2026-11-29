"""The routine transport is always replaced; these tests never contact Grok."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient

from venturelab.api.app import create_app
from venturelab.research.http import FetchExchange
from venturelab.worker import native_routine

URL = "https://hooks.example.org/bot/fictional-routine"
SECRET = "sample-fixture-routine-key"
ORIGIN = {"Origin": "http://127.0.0.1:5173"}


def verified(settings, **updates):
    return settings.model_copy(
        update={
            "grok_routine_webhook_url": URL,
            "grok_routine_webhook_secret": SECRET,
            "grok_routine_manual_return_verified": True,
            "grok_routine_verified_url_sha256": hashlib.sha256(URL.encode()).hexdigest(),
            **updates,
        }
    )


@pytest.fixture
def waiting(settings):
    s = verified(settings)
    app = create_app(s, serve_frontend=False)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/api/session", headers=ORIGIN).status_code == 200
        client.headers.update(ORIGIN)
        project = client.post("/api/projects", json={"name": "PRIVATE PROJECT NAME"})
        p = project.json()["id"]
        assert (
            client.put(
                f"/api/projects/{p}/research/policy", json={"destinations": ["local", "native_grok"]}
            ).status_code
            == 200
        )
        admission = client.post(
            f"/api/projects/{p}/runs", json={"mode": "native_webhook", "workflow": "example"}
        )
        assert admission.status_code == 202, admission.text
        run = admission.json()
        task = next(t for t in run["tasks"] if t["status"] == "dispatch_unknown")
        yield s, client, app.state.session_factory, run["id"], task


class Sender:
    def __init__(self, status):
        self.requests = []
        self.status = status

    def exchange(self, request):
        self.requests.append(request)
        if isinstance(self.status, BaseException):
            raise self.status
        return FetchExchange(
            self.status, headers=(("Location", "https://elsewhere.example/"),), body=b"ignored"
        )


def _send(waiting, transport):
    settings, _, factory, run, task = waiting
    with factory() as session:
        return native_routine.dispatch_routine(session, settings, run, task["id"], http_transport=transport)


def _result(task):
    return {
        "schema_version": 1,
        "run_id": task["run_id"],
        "project_id": task["project_id"],
        "task_id": task["id"],
        "input_manifest_hash": task["input_manifest_hash"],
        "status": "succeeded",
        "summary": "Returned evidence gaps.",
        "usage": {"billing_kind": "native_subscription", "actual_cost_usd": None},
    }


def test_configuration_requires_matching_url_and_tested_manual_return(settings):
    assert not native_routine.capability(settings)["enabled"]
    assert native_routine.capability(verified(settings))["enabled"]
    for update in [
        {"grok_routine_manual_return_verified": False},
        {"grok_routine_webhook_secret": ""},
        {"grok_routine_webhook_url": URL + "-other"},
        {"grok_routine_webhook_secret": "bad\r\nkey"},
    ]:
        assert not native_routine.capability(verified(settings, **update))["enabled"]
    for url in [
        "http://public.example/test",
        "https://127.0.0.1/test",
        "https://local.localhost/test",
        "https://token@public.example/test",
        "https://public.example:42/test",
        "https://example.org/test#part",
    ]:
        assert not native_routine.capability(
            verified(
                settings,
                grok_routine_webhook_url=url,
                grok_routine_verified_url_sha256=hashlib.sha256(url.encode()).hexdigest(),
            )
        )["enabled"]
    assert SECRET not in repr(verified(settings)) and URL not in repr(verified(settings))


def test_acknowledgment_then_authenticated_manual_return(waiting, monkeypatch):
    _, client, _, run, task = waiting
    endpoint = f"/api/tasks/{task['id']}"
    assert client.post(endpoint + "/results", json=_result(task)).status_code == 409
    sender = Sender(200)
    monkeypatch.setattr(native_routine, "_HTTPS", lambda timeout: sender)
    posted = client.post(endpoint + "/dispatch")
    assert posted.status_code == 200, posted.text
    assert posted.json()["dispatch_state"] == "started"
    assert client.post(endpoint + "/dispatch").json() == posted.json()
    assert len(sender.requests) == 1
    request = sender.requests[0]
    assert (request.method, request.url, dict(request.headers)["Authorization"]) == (
        "POST",
        URL,
        "Bearer " + SECRET,
    )
    assert SECRET.encode() not in request.body and b"PRIVATE PROJECT NAME" not in request.body
    content = json.loads(request.body)
    assert "dispatch_id" not in content and "dispatch_id" not in posted.json()
    assert json.loads(content["files"]["task.json"])["input_manifest_hash"] == task["input_manifest_hash"]
    assert content["return_mode"] == "manual_import" and "procedure/SKILL.md" in content["files"]
    assert client.get("/api/runs/" + run).json()["status"] == "waiting_native"
    assert client.post(endpoint + "/results", json=_result(task)).status_code == 200
    reply = client.get(endpoint + "/result")
    assert reply.json()["result"]["summary"] == "Returned evidence gaps."
    assert reply.json()["result"]["usage"]["actual_cost_usd"] is None


@pytest.mark.parametrize("status", [202, 301, 401, 500])
def test_documented_non_200_is_a_local_failure_with_no_resend(waiting, status):
    _, client, _, _, task = waiting
    sender = Sender(status)
    result = _send(waiting, sender)
    assert result["dispatch_state"] == "rejected" and result["http_status"] == status
    assert _send(waiting, sender) == result and len(sender.requests) == 1
    reply = client.get(f"/api/tasks/{task['id']}/result").json()["result"]
    assert reply["status"] == "failed" and str(status) in reply["summary"]
    assert client.post(f"/api/tasks/{task['id']}/results", json=_result(task)).status_code == 409


@pytest.mark.parametrize("cut", [TimeoutError(), SystemExit("process loss")])
def test_uncertain_send_can_resume_only_by_result_import(waiting, cut):
    _, client, _, _, task = waiting
    sender = Sender(cut)
    if isinstance(cut, SystemExit):
        with pytest.raises(SystemExit):
            _send(waiting, sender)
    else:
        assert _send(waiting, sender)["dispatch_state"] == "dispatch_unknown"
    reopened = _send(waiting, sender)
    assert reopened["dispatch_state"] == "dispatch_unknown" and reopened["http_status"] is None
    assert len(sender.requests) == 1
    assert client.post(f"/api/tasks/{task['id']}/results", json=_result(task)).status_code == 200


def test_concurrent_requests_share_one_committed_grant(waiting):
    entered, release = Event(), Event()

    class Slow(Sender):
        def exchange(self, request):
            entered.set()
            assert release.wait(8)
            return super().exchange(request)

    sender = Slow(200)
    with ThreadPoolExecutor(max_workers=1) as pool:
        sent = pool.submit(_send, waiting, sender)
        assert entered.wait(8)
        try:
            assert _send(waiting, sender)["dispatch_state"] == "dispatch_unknown"
        finally:
            release.set()
        assert sent.result()["dispatch_state"] == "started"
    assert len(sender.requests) == 1


def test_dns_private_destination_fails_before_the_socket(waiting, monkeypatch):
    _, client, _, _, task = waiting
    monkeypatch.setattr(native_routine, "socket_resolver", lambda host: ["127.0.0.1"])
    import socket

    monkeypatch.setattr(
        socket, "create_connection", lambda *a, **kw: pytest.fail("private destination dialed")
    )
    assert _send(waiting, None)["dispatch_state"] == "not_sent"
    assert client.get(f"/api/tasks/{task['id']}/result").json()["result"]["status"] == "failed"


def test_changed_verified_routine_never_receives_an_admitted_package(waiting):
    settings, _, _, _, _ = waiting
    replacement = "https://other.example.org/bot/another-approved-routine"
    settings.grok_routine_webhook_url = replacement
    settings.grok_routine_verified_url_sha256 = hashlib.sha256(replacement.encode()).hexdigest()
    assert native_routine.capability(settings)["enabled"]
    sender = Sender(200)
    from venturelab.errors import ConflictError

    with pytest.raises(ConflictError, match="differs"):
        _send(waiting, sender)
    assert not sender.requests


def test_revoked_project_grant_is_rechecked_after_dispatch_grant(waiting, monkeypatch):
    _, _, factory, _, task = waiting
    from venturelab.storage.orm import ProjectRow

    original = native_routine._package
    count = 0

    def revoke(*args, **kwargs):
        nonlocal count
        count += 1
        if count == 2:
            with factory.begin() as session:
                session.get(ProjectRow, task["project_id"]).source_policy_json = {
                    "permitted_processing": ["local"]
                }
        return original(*args, **kwargs)

    monkeypatch.setattr(native_routine, "_package", revoke)
    sender = Sender(200)
    assert _send(waiting, sender)["dispatch_state"] == "not_sent"
    assert not sender.requests
