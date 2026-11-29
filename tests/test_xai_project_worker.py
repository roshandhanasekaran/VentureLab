"""Exercise the production graph, permission resolver and ledger using in-process HTTP."""

import asyncio
import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from venturelab.api.app import create_app
from venturelab.contracts import Source, SourceChunk, SourceRef
from venturelab.errors import AppError
from venturelab.providers import CostLedger
from venturelab.providers.xai import XaiPolicy, XaiResponses
from venturelab.research.store import ResearchStore
from venturelab.services.project_sources import set_grants
from venturelab.storage.orm import ProjectRow
from venturelab.worker.api_mode import api_capability, run_api_workflow

ORIGIN = {"Origin": "http://127.0.0.1:5173"}
APPROVED = "Two participants reported a difficult installation."
PRIVATE = "Do not send the private brief or unapproved records."


def configured(settings):
    return settings.model_copy(
        update={
            "paid_api_enabled": True,
            "xai_api_key": "synthetic-xai-credential",
            "xai_model": "grok-4-0709",
            "xai_limits_verified": True,
            "xai_context_tokens": 100_000,
            "xai_output_tokens": 1024,
            "xai_input_usd_per_million": Decimal("1"),
            "xai_output_usd_per_million": Decimal("2"),
            "api_run_budget_usd": Decimal("2"),
            "api_month_budget_usd": Decimal("5"),
        }
    )


def capture(db, project, source_id, passage):
    with ResearchStore(db) as store:
        ref = SourceRef(source_id=source_id, version=1, locator="p. 1")
        source = Source(
            schema_version=1,
            project_id=project,
            source_id=source_id,
            version=1,
            original_file_id=source_id,
            title=source_id,
            retrieved_at=datetime.now(UTC),
            content_hash=hashlib.sha256(passage.encode()).hexdigest(),
            source_type="report",
            access_status="accessible",
            permitted_processing=["xai_api"],
            independent_origin_id=source_id,
        )
        chunk = SourceChunk(
            schema_version=1,
            project_id=project,
            chunk_id=source_id,
            source=ref,
            text=passage,
            extraction_quality="complete",
        )
        store.save_capture(
            source,
            (chunk,),
            canonical_url=None,
            access_reason="local",
            media_type="text/plain",
            storage_key=None,
        )


@pytest.fixture
def admitted(settings):
    s = configured(settings)
    app = create_app(s, serve_frontend=False)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/api/session", headers=ORIGIN).status_code == 200
        client.headers.update(ORIGIN)
        new = client.post("/api/projects", json={"name": PRIVATE, "objective": PRIVATE})
        assert new.status_code == 201, new.text
        p = new.json()["id"]
        capture(s.app_db, p, "approved", APPROVED)
        capture(s.app_db, p, "private", PRIVATE)
        url = f"/api/projects/{p}/runs"
        assert client.post(url, json={"mode": "api", "workflow": "example"}).status_code == 403
        with app.state.session_factory.begin() as session:
            project = session.get(ProjectRow, p)
            project.source_policy_json = {"permitted_processing": ["local", "xai_api"]}
            set_grants(session, project, "approved", 1, ["local", "xai_api"])
        opened = client.post(url, json={"mode": "api", "workflow": "example"})
        assert opened.status_code == 202, opened.text
        yield s, p, opened.json()["id"], app.state.session_factory


def test_xai_fails_closed_on_unverified_caps_and_aliases(settings):
    assert api_capability(settings)["code"] == "paid_api_disabled"
    s = configured(settings)
    for changed in (
        {"xai_limits_verified": False},
        {"xai_base_url": "https://unknown.example/v1"},
        {"xai_model": "grok-latest"},
        {"xai_context_tokens": 0},
        {"xai_output_usd_per_million": Decimal("0")},
        {"api_run_budget_usd": Decimal(".001")},
        {"xai_api_key": ""},
    ):
        assert not api_capability(s.model_copy(update=changed))["enabled"]
    assert api_capability(s)["enabled"]
    assert "synthetic-xai-credential" not in repr(s)


def test_graph_runs_through_official_responses_contract_and_reopens(admitted):
    s, _, run, _ = admitted
    posted = []

    def handle(request):
        assert request.url == httpx.URL("https://api.x.ai/v1/responses")
        assert request.method == "POST"
        assert request.headers["Authorization"] == "Bearer synthetic-xai-credential"
        assert PRIVATE.encode() not in request.content
        wire = json.loads(request.content)
        assert set(wire) == {"model", "instructions", "input", "max_output_tokens"}
        data = json.loads(wire["input"])
        assert [p["text"] for p in data["passages"]] == [APPROVED]
        task = data["task"]
        assert [r["task_id"] for r in data["prior_stage_results"]] == task["dependencies"]
        assert all(r["summary"] == "Checked the supplied passage." for r in data["prior_stage_results"])
        posted.append(task["task_id"])
        output = {
            field: task[field]
            for field in ["schema_version", "project_id", "run_id", "task_id", "input_manifest_hash"]
        }
        output.update(
            status="succeeded",
            summary="Checked the supplied passage.",
            usage={"billing_kind": "api", "actual_cost_usd": None},
        )
        return httpx.Response(
            200,
            json={
                "id": "resp-" + str(len(posted)),
                "model": s.xai_model,
                "status": "completed",
                "usage": {"cost_in_usd_ticks": 240},
                "output": [
                    {
                        "type": "message",
                        "status": "completed",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": json.dumps(output)}],
                    }
                ],
            },
        )

    http = httpx.MockTransport(handle)
    first = run_api_workflow(s, run, http_transport=http)
    assert first["waiting_for_input"]
    finished = run_api_workflow(s, run, answer="accept", http_transport=http)
    assert finished["status"] == "succeeded"
    count = len(posted)
    assert count == len(set(posted)) == len(finished["tasks"])
    assert run_api_workflow(s, run, http_transport=http)["sequence"] == finished["sequence"]
    assert len(posted) == count
    ledger = CostLedger(s.app_db)
    assert ledger.summary(run_id=run) == {
        "known_ticks": 240 * count,
        "held_ticks": 0,
        "uncertain_requests": 0,
    }


def test_timeout_retains_worst_case_hold_and_reopen_never_reposts(admitted):
    s, _, run, _ = admitted
    posts = []

    def lost(request):
        posts.append(request.method)
        raise httpx.ReadTimeout("unconfirmed receipt", request=request)

    http = httpx.MockTransport(lost)
    result = run_api_workflow(s, run, http_transport=http)
    assert result["status"] == "dispatch_unknown"
    assert run_api_workflow(s, run, http_transport=http)["status"] == "dispatch_unknown"
    assert posts == ["POST"]
    assert CostLedger(s.app_db).summary(run_id=run) == {
        "known_ticks": 0,
        "held_ticks": XaiPolicy.from_settings(s).bound().reservation,
        "uncertain_requests": 1,
    }


def test_source_revocation_and_policy_drift_block_before_spend(admitted):
    s, project, run, factory = admitted
    http = httpx.MockTransport(lambda _: pytest.fail("No request may be sent"))
    with pytest.raises(AppError, match="differ"):
        run_api_workflow(s.model_copy(update={"xai_output_tokens": 512}), run, http_transport=http)
    with factory.begin() as session:
        set_grants(session, session.get(ProjectRow, project), "approved", 1, ["local"])
    with pytest.raises(RuntimeError, match="Graph step failed"):
        run_api_workflow(s, run, http_transport=http)
    assert CostLedger(s.app_db).summary(run_id=run) == {
        "known_ticks": 0,
        "held_ticks": 0,
        "uncertain_requests": 0,
    }


def test_lookup_verifies_response_identity_and_never_posts(settings):
    s = configured(settings)
    seen = []

    def ack(request):
        seen.append((request.method, request.url.path))
        return httpx.Response(200, json={"id": "different", "status": "completed", "model": s.xai_model})

    adapter = XaiResponses(XaiPolicy.from_settings(s), "test", lambda: [], transport=httpx.MockTransport(ack))
    assert asyncio.run(adapter.lookup("a", None)) is None
    assert asyncio.run(adapter.lookup("a", "../responses")) is None
    assert asyncio.run(adapter.lookup("a", "resp-known")) is None
    assert seen == [("GET", "/v1/responses/resp-known")]


def test_remote_acknowledgement_is_polled_with_get_only(admitted, monkeypatch):
    from venturelab.worker.runtime import process_available
    from venturelab.workflow import Workflow

    s, _, run, factory = admitted
    first_task = []
    methods = []

    def respond(request):
        methods.append((request.method, request.url.path))
        if request.method == "GET":
            assert request.url.path == "/v1/responses/resp-pending"
            return httpx.Response(
                200,
                json={
                    "id": "resp-pending",
                    "model": s.xai_model,
                    "status": "failed",
                    "usage": {"cost_in_usd_ticks": 12},
                },
            )
        assert not first_task, "the accepted submission was sent twice"
        first_task.append(json.loads(json.loads(request.content)["input"])["task"]["task_id"])
        return httpx.Response(200, json={"id": "resp-pending", "status": "queued", "model": s.xai_model})

    http = httpx.MockTransport(respond)
    assert run_api_workflow(s, run, http_transport=http)["status"] == "waiting_provider"
    monkeypatch.setattr(
        "venturelab.worker.api_mode.run_api_workflow",
        lambda cfg, rid: run_api_workflow(cfg, rid, http_transport=http),
    )
    assert process_available(factory, s, limit=1) == 1
    result = Workflow(s.app_db).snapshot(run)
    assert next(t for t in result["tasks"] if t["task_id"] == first_task[0])["status"] == "failed"
    assert methods == [("POST", "/v1/responses"), ("GET", "/v1/responses/resp-pending")]
    assert CostLedger(s.app_db).summary(run_id=run) == {
        "known_ticks": 12,
        "held_ticks": 0,
        "uncertain_requests": 0,
    }


def test_authenticated_run_cost_separates_receipts_holds_and_other_runs(admitted):
    from venturelab.providers import BudgetPolicy, RequestBound, RequestIntent

    settings, project, run, _ = admitted
    ledger = CostLedger(settings.app_db)
    ledger.configure(BudgetPolicy(enabled=True, run_limit_ticks=1000, month_limit_ticks=2000))
    bound = RequestBound(10, 5, 2, 1)
    for task, scope in (("settled", run), ("unknown", run), ("elsewhere", "other-run")):
        intent = RequestIntent(task, project, scope, task, "test", "local-model", "a" * 64, bound)
        ledger.reserve(intent)
        ledger.begin_dispatch(task)
        if task == "unknown":
            ledger.mark_unknown(task)
        else:
            ledger.reconcile(task, actual_ticks=12 if task == "settled" else 25)
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        endpoint = f"/api/runs/{run}"
        assert client.get(endpoint).status_code == 401
        assert client.get("/api/session", headers=ORIGIN).status_code == 200
        response = client.get(endpoint)
        assert response.status_code == 200, response.text
        assert response.json()["api_cost"] == {
            "known_usd": "0.0000000012",
            "reserved_usd": "0.0000000025",
            "uncertain_requests": 1,
        }
        ledger.reconcile("unknown", actual_ticks=8)
        assert client.get(endpoint).json()["api_cost"] == {
            "known_usd": "0.0000000020",
            "reserved_usd": "0.0000000000",
            "uncertain_requests": 0,
        }
