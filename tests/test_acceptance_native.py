import json

import pytest

from venturelab.native_results import (
    MAX_ENVELOPE_BYTES,
    QUARANTINE_LIMIT_PER_PROJECT,
    StaleResult,
    import_native_result,
    quarantined_results,
)
from venturelab.workflow import Conflict, Workflow


def handoff(path, *, mode="assisted"):
    engine = Workflow(path)
    engine.admit("p", "r", "a" * 64, mode=mode)
    lease = engine.claim("r", "native-coordinator")
    dispatch = engine.handoff(lease)
    address = dict(project_id="p", run_id="r", task_id=lease.task_id)
    body = {
        **address,
        "schema_version": 1,
        "input_manifest_hash": lease.input_manifest_hash,
        "summary": "Inspection complete",
        "status": "succeeded",
        "usage": {"billing_kind": "native_subscription", "actual_cost_usd": None},
    }
    return engine, address, dispatch, body


def encoded(body):
    return json.dumps(body).encode("utf-8")


@pytest.mark.parametrize("mode", ["assisted", "native_webhook"])
def test_stale_quarantine_reopen_and_accept_original_pin(tmp_path, mode):
    path = tmp_path / "native.db"
    engine, address, dispatch, body = handoff(path, mode=mode)
    stale = body | {"input_manifest_hash": "c" * 64, "summary": "fictional private note"}
    before = engine.snapshot("r")
    for _ in range(2):
        with pytest.raises(StaleResult):
            import_native_result(engine, encoded(stale), **address, dispatch_id=dispatch)
    reopened = Workflow(path)
    entries = quarantined_results(reopened, **address)
    assert len(entries) == 1 and entries[0]["input_hash"] == "c" * 64
    assert "fictional private note" not in str(entries)
    assert reopened.snapshot("r") == before
    assert import_native_result(reopened, encoded(body), **address, dispatch_id=dispatch)
    stored = next(task for task in reopened.snapshot("r")["tasks"] if task["task_id"] == address["task_id"])
    assert stored["status"] == "partial"
    assert not import_native_result(engine, encoded(body), **address, dispatch_id=dispatch)
    with pytest.raises(Conflict):
        import_native_result(engine, encoded(body), **address, dispatch_id="other")
    with pytest.raises(Conflict):
        import_native_result(engine, encoded(stale), **address, dispatch_id=dispatch)
    assert len(quarantined_results(engine, **address)) == 1


def test_reject_out_of_scope_and_invalid_payloads_without_receipts(tmp_path):
    engine, address, dispatch, body = handoff(tmp_path / "native.db")
    foreign = address | {"project_id": "foreign"}
    with pytest.raises(Conflict):
        import_native_result(engine, encoded(body | foreign), **foreign, dispatch_id=dispatch)
    with pytest.raises(Conflict):
        import_native_result(
            engine, encoded(body | {"input_manifest_hash": "d" * 64}), **address, dispatch_id="wrong"
        )
    with pytest.raises(Conflict):
        import_native_result(
            engine,
            encoded(body | {"usage": {"billing_kind": "api", "actual_cost_usd": None}}),
            **address,
            dispatch_id=dispatch,
        )
    with pytest.raises(ValueError):
        import_native_result(
            engine, encoded(body | {"claim_ids": ["missing-claim"]}), **address, dispatch_id=dispatch
        )
    for invalid in (b"[]" * MAX_ENVELOPE_BYTES, b'{"status":0,"status":1}', b"\xff"):
        with pytest.raises(ValueError):
            import_native_result(engine, invalid, **address, dispatch_id=dispatch)
    assert quarantined_results(engine, **address) == []
    assert quarantined_results(engine, **foreign) == []


def test_project_audit_retains_most_recent_digest_only(tmp_path):
    engine, address, dispatch, body = handoff(tmp_path / "native.db")
    for i in range(QUARANTINE_LIMIT_PER_PROJECT + 1):
        stale = body | {"input_manifest_hash": f"{i:064x}"}
        with pytest.raises(StaleResult):
            import_native_result(engine, encoded(stale), **address, dispatch_id=dispatch)
    rows = quarantined_results(engine, **address)
    assert len(rows) == QUARANTINE_LIMIT_PER_PROJECT
    assert rows[-1]["input_hash"] == f"{1:064x}"
    assert rows[0]["input_hash"] == f"{QUARANTINE_LIMIT_PER_PROJECT:064x}"
