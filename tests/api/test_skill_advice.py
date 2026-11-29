"""The selected skill runs locally and only its authorised output wording may leave."""

from dataclasses import replace
from decimal import Decimal

from tests.api.test_project_evidence import post_source, project
from venturelab.judgments.config import PINNED_MODEL
from venturelab.judgments.transport import FakeJevTransport


def inputs(client, sentence):
    pid = project(client, "Advice")
    pin = post_source(client, pid, sentence)["passages"][0]
    base = f"/api/projects/{pid}/research"
    payload = {
        "skill_id": "venturelab-discovery",
        "field": "question",
        "passage": pin,
        "exercise": {
            "segment": "CONFIDENTIAL-SEGMENT",
            "questions": [sentence],
            "observations": [{"role": "user", "kind": "interview", "insight": "PRIVATE-NOTES"}],
        },
    }
    return base, pin, payload


def allow(client, base, pin):
    policy = {"destinations": ["local", "typesafe"]}
    assert client.put(base + "/policy", json=policy).status_code == 200
    assert (
        client.put(
            base + "/grants", json={"source_id": pin["source_id"], "version": pin["version"], **policy}
        ).status_code
        == 200
    )


def test_no_grant_cannot_send_and_off_still_executes_the_skill(client, monkeypatch):
    base, pin, payload = inputs(client, "When did procurement last delay a purchase?")
    route = base + "/skill-advice"
    monkeypatch.setenv("VENTURELAB_JUDGMENTS", "off")
    disabled = client.post(route, json=payload)
    assert disabled.status_code == 200
    assert disabled.json()["skill"]["output"]["interview_guide"] == payload["exercise"]["questions"]
    assert disabled.json()["advice"]["cost"] == {"basis": "not_called", "usd": "0"}
    monkeypatch.setenv("VENTURELAB_JUDGMENTS", "demo")
    denied = client.post(route, json=payload)
    assert denied.status_code == 403 and "PRIVATE-NOTES" not in denied.text
    allow(client, base, pin)
    payload["exercise"]["questions"] = ["A different private question?"]
    mismatch = client.post(route, json=payload)
    assert mismatch.status_code == 422 and "different private" not in mismatch.text
    other = project(client, "Another project")
    assert client.post(f"/api/projects/{other}/research/skill-advice", json=payload).status_code == 404


def test_approved_discovery_only_sends_selected_passage_and_reuses_metered_receipt(
    client, monkeypatch, tmp_path
):
    sentence = "When did you last pay to resolve this problem?"
    base, pin, payload = inputs(client, sentence)
    allow(client, base, pin)
    monkeypatch.setenv("VENTURELAB_JUDGMENTS", "jev")
    monkeypatch.setenv("TYPESAFE_API_KEY", "test-token")
    monkeypatch.setenv("VENTURELAB_JUDGMENTS_LEDGER", str(tmp_path / "ledger.sqlite"))
    monkeypatch.setenv("VENTURELAB_JUDGMENTS_LOG", str(tmp_path / "log.sqlite"))

    class Meter(FakeJevTransport):
        def ask(self, **kwargs):
            return replace(super().ask(**kwargs), model=PINNED_MODEL, request_id="meter-1")

    transport = Meter(input_tokens=10)
    monkeypatch.setattr("venturelab.judgments.client.SdkJevTransport", lambda: transport)
    for _ in range(2):
        result = client.post(base + "/skill-advice", json=payload)
        assert result.status_code == 200, result.text
        r = result.json()
        assert r["advisory_only"] and r["skill"]["result"]["status"] == "succeeded"
        assert r["advice"]["source"] == pin and r["advice"]["decision"]["disposition"] in {
            "warn",
            "keep",
            "reject",
        }
        assert r["advice"]["cost"]["basis"] == "metered"
        assert Decimal(r["advice"]["cost"]["usd"]) == Decimal("0.00000042")
    assert len(transport.calls) == 1
    assert transport.calls[0]["state"] == {"question": sentence}
    assert (
        client.put(
            base + "/grants",
            json={"source_id": pin["source_id"], "version": pin["version"], "destinations": ["local"]},
        ).status_code
        == 200
    )
    assert client.post(base + "/skill-advice", json=payload).status_code == 403
    assert len(transport.calls) == 1


def test_publish_advice_keeps_deterministic_result_and_does_not_approve_a_blocked_packet(
    client, monkeypatch, tmp_path
):
    sentence = "Measure the first installation against a baseline."
    base, pin, _ = inputs(client, sentence)
    allow(client, base, pin)
    monkeypatch.setenv("VENTURELAB_JUDGMENTS", "demo")
    monkeypatch.setenv("VENTURELAB_JUDGMENTS_LOG", str(tmp_path / "log.sqlite"))
    from venturelab.skill_tools import skill_input_example

    exercise = skill_input_example("venturelab-publish")
    exercise["recommendation"] = sentence
    payload = {
        "skill_id": "venturelab-publish",
        "field": "recommendation",
        "passage": pin,
        "exercise": exercise,
    }
    res = client.post(base + "/skill-advice", json=payload)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["skill"]["output"]["status"] == "draft" and data["advice"]["decision"]["jev"] == "ok"
    assert data["advice"]["cost"] == {"basis": "local_fixture", "usd": "0"}
    exercise["critical_findings"] = ["Unresolved contradiction."]
    held = client.post(base + "/skill-advice", json=payload).json()
    assert held["skill"]["output"]["decision_packet"] is None
    assert held["advice"]["status"] == "blocked_by_skill" and held["advice"]["decision"] is None
