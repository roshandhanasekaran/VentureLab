"""No-network checks of the provider dispatch grant and durable receipt."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event

import pytest

from venturelab.judgments import JudgmentService, JudgmentSettings
from venturelab.judgments import dispatch as receipts
from venturelab.judgments.config import PINNED_MODEL
from venturelab.judgments.questions import RESEARCH_TRIAGE
from venturelab.judgments.transport import FakeJevTransport, SdkJevTransport, TransportFailure
from venturelab.providers import BudgetPolicy, CostLedger, RequestBound, RequestIntent


class Meter(FakeJevTransport):
    def ask(self, **kwargs):
        assert kwargs["max_retries"] == 0
        result = super().ask(**kwargs)
        return replace(result, model=PINNED_MODEL, request_id=f"receipt-{len(self.calls)}")


def client(tmp_path, meter, **env):
    settings = JudgmentSettings.from_env(
        {
            "VENTURELAB_JUDGMENTS": "jev",
            "VENTURELAB_JUDGMENTS_LEDGER": str(tmp_path / "ledger.db"),
            "VENTURELAB_JUDGMENTS_LOG": str(tmp_path / "log.db"),
            **env,
        }
    )
    return JudgmentService(settings, transport=meter, key_provider=lambda: "testing-key")


def judge(service, **updates):
    return service.judge(
        **(
            {
                "entity_ref": "e",
                "project_id": "p",
                "run_id": "r",
                "task_id": "default",
                "compiled": RESEARCH_TRIAGE,
                "permissions": [("typesafe",)],
                "state": {"passage": "PRIVATE-CASE-TEXT"},
            }
            | updates
        )
    )


def rows(tmp_path, sql, db="ledger"):
    with sqlite3.connect(tmp_path / f"{db}.db") as connection:
        return connection.execute(sql).fetchall()


def test_sdk_has_no_enforceable_charge_limit_and_never_dispatches(tmp_path, monkeypatch):
    adapter = SdkJevTransport()
    monkeypatch.setattr(adapter, "ask", lambda **kwargs: pytest.fail("unbounded paid dispatch"))
    result = judge(client(tmp_path, adapter))
    assert (result.status, result.reason) == ("skipped_budget", "unbounded_provider_cost")
    assert not rows(tmp_path, "SELECT * FROM provider_requests")
    assert JudgmentSettings.from_env({}).max_retries == 0
    with pytest.raises(ValueError, match="must be zero"):
        JudgmentSettings.from_env({"VENTURELAB_JEV_MAX_RETRIES": "1"})


def test_concurrent_retry_and_restart_have_one_receipt(tmp_path):
    entered, release = Event(), Event()

    class Slow(Meter):
        def ask(self, **kwargs):
            entered.set()
            assert release.wait(15)
            return super().ask(**kwargs)

    meter = Slow()
    first, second = client(tmp_path, meter), client(tmp_path, meter)
    with ThreadPoolExecutor(max_workers=1) as pool:
        ongoing = pool.submit(judge, first)
        assert entered.wait(10)
        try:
            assert judge(second).reason == "dispatch_unresolved"
        finally:
            release.set()
        accepted = ongoing.result()
    assert accepted.ok
    assert judge(client(tmp_path, meter)) == accepted
    assert len(meter.calls) == 1
    assert rows(tmp_path, "SELECT state,actual_ticks FROM provider_requests") == [("settled", 4200)]
    assert rows(tmp_path, "SELECT count(*) FROM jev_receipts_v1") == [(1,)]
    assert rows(tmp_path, "SELECT count(*) FROM judgments WHERE cost_usd IS NOT NULL", "log") == [(1,)]
    assert b"PRIVATE-CASE-TEXT" not in (tmp_path / "ledger.db").read_bytes()
    assert judge(second, permissions=[("local",)]).status == "skipped_permission"


def test_ambiguity_and_missing_usage_keep_exposure_across_reopen(tmp_path):
    meter = Meter(fail=TransportFailure("timeout", ambiguous=True, request_id="pending-1"))
    result = judge(client(tmp_path, meter))
    assert result.reason == "timeout"
    meter.fail = None
    assert judge(client(tmp_path, meter)) == result
    assert len(meter.calls) == 1
    assert rows(tmp_path, "SELECT state,actual_ticks,provider_request_id FROM provider_requests") == [
        ("dispatch_unknown", None, "pending-1")
    ]
    unmetered = Meter(input_tokens=None)
    missing = judge(client(tmp_path / "separate", unmetered))
    assert missing.ok and missing.cost_usd is None
    assert judge(client(tmp_path / "separate", unmetered)) == missing
    assert rows(tmp_path / "separate", "SELECT state,actual_ticks FROM provider_requests") == [
        ("unknown_cost", None)
    ]


def test_crash_after_grant_never_redispatches(tmp_path):
    class Crashed(Meter):
        def ask(self, **kwargs):
            raise SystemExit("simulated worker death")

    with pytest.raises(SystemExit):
        judge(client(tmp_path, Crashed()))
    meter = Meter()
    assert judge(client(tmp_path, meter)).reason == "dispatch_unresolved"
    assert not meter.calls
    assert rows(tmp_path, "SELECT state,actual_ticks FROM provider_requests") == [("dispatching", None)]


def test_receipt_write_failure_rolls_back_settlement_and_keeps_hold(tmp_path, monkeypatch):
    meter = Meter()

    def fail(*args):
        raise sqlite3.OperationalError("simulated storage failure")

    monkeypatch.setattr(receipts, "write_receipt", fail)
    with pytest.raises(sqlite3.OperationalError):
        judge(client(tmp_path, meter))
    assert judge(client(tmp_path, meter)).reason == "dispatch_unresolved"
    assert len(meter.calls) == 1
    assert rows(tmp_path, "SELECT state,actual_ticks FROM provider_requests") == [("dispatching", None)]


def test_audit_projection_can_be_repaired_with_no_second_dispatch(tmp_path, monkeypatch):
    meter = Meter()
    original = client(tmp_path, meter)

    def fail(*args):
        raise sqlite3.OperationalError("audit disk unavailable")

    monkeypatch.setattr(original._logger(), "append", fail)
    with pytest.raises(sqlite3.OperationalError):
        judge(original)
    assert judge(client(tmp_path, meter)).ok
    assert len(meter.calls) == 1
    assert rows(tmp_path, "SELECT count(*) FROM judgments", "log") == [(len(RESEARCH_TRIAGE.questions),)]


def test_default_task_scoped_across_runs_and_independent_entities(tmp_path):
    meter = Meter()
    service = client(tmp_path, meter, VENTURELAB_JEV_MAX_CALLS_PER_TASK="1")
    common = dict(
        entity_ref="e", project_id="p", task_objective="market", passage="public", permissions=[("typesafe",)]
    )
    assert service.research_triage(**common, run_id="r1").jev == "ok"
    assert service.research_triage(**common, run_id="r2").jev == "ok"
    assert service.research_triage(**(common | {"entity_ref": "e2"}), run_id="r2").jev == "off"
    assert len(meter.calls) == 2
    assert rows(tmp_path, "SELECT count(distinct task_id) FROM provider_requests") == [(2,)]


def test_legacy_random_dispatch_preserves_exposure_on_first_v1_replay(tmp_path):
    meter = Meter()
    other = judge(client(tmp_path / "copy", meter))
    ledger = CostLedger(tmp_path / "ledger.db")
    ledger.configure(BudgetPolicy(True, 100000, 100000))
    legacy = RequestIntent(
        intent_id="oldrandom",
        project_id="p",
        run_id="r",
        task_id="default",
        operation_id="randomop",
        model=PINNED_MODEL,
        input_hash=other.input_hash,
        provider="typesafe",
        bound=RequestBound(20, 1, 420, 0),
    )
    ledger.reserve(legacy)
    ledger.begin_dispatch(legacy.intent_id)
    assert judge(client(tmp_path, meter)).reason == "dispatch_unresolved"
    assert len(meter.calls) == 1


def test_transport_ceiling_violation_records_actual_charge_and_blocks_new_grants(tmp_path):
    class BrokenMeter(Meter):
        def input_token_ceiling(self):
            return 1

    meter = BrokenMeter(input_tokens=25)
    result = judge(client(tmp_path, meter))
    assert (result.status, result.reason, result.cost_usd) == (
        "error",
        "provider_bound_exceeded",
        "0.0000010500",
    )
    assert not result.answers
    later = judge(client(tmp_path, meter), entity_ref="other")
    assert (later.status, later.reason) == ("skipped_budget", "provider_bound_exceeded")
    assert len(meter.calls) == 1
    assert rows(tmp_path, "SELECT reserved_ticks,actual_ticks FROM provider_requests") == [(420, 10500)]


def test_unexpected_answer_labels_do_not_reach_the_durable_receipt(tmp_path):
    from venturelab.judgments import ChoiceView

    meter = Meter(script={"source_kind": ChoiceView("private provider echo", {"private provider echo": 1.0})})
    result = judge(client(tmp_path, meter))
    assert (result.status, result.reason, result.cost_usd, result.answers) == (
        "error",
        "incomplete_response",
        "0.0000004200",
        {},
    )
    assert b"private provider echo" not in (tmp_path / "ledger.db").read_bytes()
    assert judge(client(tmp_path, meter)) == result
