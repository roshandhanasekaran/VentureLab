"""Offline, bounded execution of the commercial procedures against supplied JSON."""

import json
from dataclasses import asdict
from decimal import Decimal, localcontext
from hashlib import sha256

from venturelab.contracts import Limits, TaskEnvelope
from venturelab.skills import SkillPin, SkillRegistry

from .decisions import Finance, Funding, Learning, Publish, ReceiptLedger, Review
from .examples import STAGE_SKILLS, fixture_skill_inputs, skill_input_example, stage_assignment
from .gates import GATE_VERSION, evidence_gate, gate_implementation_pin, is_blocking
from .research import Discovery, Feasibility, Intake, IntellectualProperty, Market, Signals, Strategy

_MODELS = {
    "venturelab-intake": Intake,
    "venturelab-feasibility": Feasibility,
    "venturelab-market-sizing": Market,
    "venturelab-signals": Signals,
    "venturelab-discovery": Discovery,
    "venturelab-ip": IntellectualProperty,
    "venturelab-strategy": Strategy,
    "venturelab-finance": Finance,
    "venturelab-funding": Funding,
    "venturelab-review": Review,
    "venturelab-publish": Publish,
    "venturelab-learning": Learning,
}
_METHODS = {
    "venturelab-market-sizing": "calculate_market",
    "venturelab-finance": "calculate_finance",
    "venturelab-review": "review_evidence",
    "venturelab-publish": "render_artifact",
}
_MAX_BYTES = 256 * 1024
_LIMITS = Limits(max_opened_pages=0, max_model_calls=0, max_seconds=30)


def local_limits() -> Limits:
    """Upper bounds supported by the offline evaluator."""
    return _LIMITS.model_copy()


def skill_grants(skill_id: str) -> list[str]:
    """Minimum grant for the local executor. None of these handlers perform network I/O."""
    if skill_id not in _MODELS:
        raise ValueError("Unknown local skill")
    return ["read_project_sources"] + ([_METHODS[skill_id]] if skill_id in _METHODS else [])


def _wire_value(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    raise TypeError("Unexpected result value")


def _source_bytes(payload: dict) -> bytes:
    if not isinstance(payload, dict):
        raise ValueError("Skill input must be a JSON object")
    raw = json.dumps(
        payload, allow_nan=False, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()
    if len(raw) > _MAX_BYTES:
        raise ValueError("Local skill input exceeds 256 KiB")
    return raw


def _evaluate(
    skill_id: str, raw: bytes, *, assigned_project: str, receipt_ledger: ReceiptLedger | None
) -> dict:
    data = _MODELS[skill_id].model_validate_json(raw)
    with localcontext() as context:
        # The shared contract allows up to 38 decimal digits and absolute scale 38.
        context.prec = 180
        if isinstance(data, Funding):
            value = data.evaluate(assigned_project=assigned_project, receipt_ledger=receipt_ledger)
        else:
            value = data.evaluate()
        result = {"fixture": data.fixture, **value}
    return json.loads(json.dumps(result, default=_wire_value, allow_nan=False))


def _require_installed_pin(pin: SkillPin) -> None:
    """Refuse a pin that is not the catalog this process loaded with the gate.

    SkillRegistry.load is the installed catalog. A registry built from an older
    tree can still be passed in, and its pin is rejected before the gate runs.
    """
    try:
        installed = SkillRegistry.load().pin(pin.skill_id)
    except KeyError:
        raise ValueError("unsupported skill pin") from None
    if pin != installed:
        raise ValueError("unsupported skill pin")


def run_task_skill(
    registry: SkillRegistry,
    pin: SkillPin,
    task: TaskEnvelope,
    payload: dict,
    *,
    receipt_ledger: ReceiptLedger | None = None,
) -> dict:
    """Run an assigned task under local-only grants and return the validated envelope and output."""
    _require_installed_pin(pin)
    if receipt_ledger is not None and pin.skill_id != "venturelab-funding":
        raise ValueError("Only funding accepts a receipt ledger")
    raw = _source_bytes(payload)
    grants = skill_grants(pin.skill_id)
    used = []
    output = {}

    def read():
        used.append("read_project_sources")
        return raw

    def calculate(*, data):
        used.append(_METHODS[pin.skill_id])
        return _evaluate(pin.skill_id, data, assigned_project=task.project_id, receipt_ledger=receipt_ledger)

    handlers = {"read_project_sources": read}
    if pin.skill_id in _METHODS:
        handlers[_METHODS[pin.skill_id]] = calculate

    def execute(assigned, session):
        data = session.call("read_project_sources")
        if pin.skill_id in _METHODS:
            value = session.call(_METHODS[pin.skill_id], data=data)
        else:
            value = _evaluate(
                pin.skill_id, data, assigned_project=task.project_id, receipt_ledger=receipt_ledger
            )
        gate = evidence_gate(pin.skill_id, json.loads(data), value)
        value["evidence_outcome"] = gate["outcome"]
        value["issues"] = gate["issues"]
        value["unresolved_questions"] = gate["unresolved_questions"]
        value["gate_version"] = GATE_VERSION
        value["gate_pin"] = gate_implementation_pin()
        output.update(value)
        identity = assigned.model_dump(
            include={"schema_version", "project_id", "run_id", "task_id", "input_manifest_hash"}
        )
        partial = value.get("status") == "blocked" or is_blocking(gate["outcome"])
        return {
            **identity,
            "status": "partial" if partial else "succeeded",
            "summary": f"Executed {pin.skill_id} against the supplied local records.",
            "unresolved_questions": gate["unresolved_questions"],
            "usage": {"billing_kind": "fixture" if value["fixture"] else "local", "actual_cost_usd": "0"},
        }

    result = registry.run(
        pin, task, execute=execute, handlers=handlers, trusted_tools=set(grants), limits=_LIMITS
    )
    return {
        "skill": pin.skill_id,
        "skill_version": pin.version,
        "content_hash": pin.content_hash,
        "pin": asdict(pin),
        "result": result.model_dump(mode="json"),
        "output": output,
        "tool_calls": used,
    }


def run_local_skill(
    registry: SkillRegistry,
    pin: SkillPin,
    payload: dict,
    *,
    receipt_ledger: ReceiptLedger | None = None,
    assigned_project: str = "local",
) -> dict:
    """Pin a local invocation to the operator's project and immutable inputs."""
    raw = _source_bytes(payload)
    identity = sha256(pin.content_hash.encode() + b"\0" + raw)
    if assigned_project != "local":
        identity.update(b"\0project\0" + assigned_project.encode())
    if receipt_ledger is not None:
        identity.update(b"\0receipt-ledger\0" + receipt_ledger.model_dump_json().encode())
    digest = identity.hexdigest()
    task = TaskEnvelope(
        schema_version=1,
        project_id=assigned_project,
        run_id="local-" + digest,
        task_id=pin.skill_id,
        input_manifest_hash=digest,
        role=pin.role,
        skill=pin.skill_id,
        skill_version=pin.version,
        objective=registry.describe(pin.skill_id).description,
        dependencies=[],
        allowed_tools=skill_grants(pin.skill_id),
        limits=_LIMITS,
        required_outputs=["output.json"],
        success_conditions=["Validate and evaluate the pinned local inputs."],
        status="running",
    )
    return run_task_skill(registry, pin, task, payload, receipt_ledger=receipt_ledger)


def execute_skill(skill_id: str, payload: dict) -> dict:
    registry = SkillRegistry.load()
    return run_local_skill(registry, registry.pin(skill_id), payload)["output"]


def run_fixture_stage(stage: str, previous: dict[str, dict]) -> dict:
    skill_id, payload = stage_assignment(stage, previous)
    return execute_skill(skill_id, payload)


__all__ = [
    "STAGE_SKILLS",
    "execute_skill",
    "fixture_skill_inputs",
    "run_fixture_stage",
    "run_local_skill",
    "run_task_skill",
    "local_limits",
    "skill_grants",
    "skill_input_example",
    "stage_assignment",
]
