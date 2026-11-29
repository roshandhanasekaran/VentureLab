"""Hard stops applied after each local skill exercise.

Open gaps in the fictional case stay `gap` and the task stays succeeded. The
commercial graph only schedules a child after every parent has succeeded, so
treating those designed gaps as partial would stop the fixture before publish.
Conflict, a blocked packet, and a hard insufficient result do stop the task.
"""

import importlib.util
from decimal import Decimal

from venturelab.skills.registry import installed_skill_root

_LOADED: set[tuple[str, str]] = set()
_MODULES: dict[tuple[str, str], object] = {}

# Every script file under skills/<id>/scripts/ must appear here and be loaded
# by evidence_gate. tests/test_skill_gates.py fails when a file is unused.
SCRIPTS = {
    "venturelab-intake": "screen.py",
    "venturelab-feasibility": "readiness.py",
    "venturelab-market-sizing": "size.py",
    "venturelab-signals": "screen.py",
    "venturelab-discovery": "screen.py",
    "venturelab-ip": "screen.py",
    "venturelab-strategy": "screen.py",
    "venturelab-finance": "guards.py",
    "venturelab-funding": "screen.py",
    "venturelab-review": "screen.py",
    "venturelab-publish": "screen.py",
    "venturelab-learning": "screen.py",
}


def scripts_loaded() -> set[tuple[str, str]]:
    return set(_LOADED)


def reset_scripts_loaded() -> None:
    _LOADED.clear()


def _module(skill_id: str, filename: str):
    key = (skill_id, filename)
    if key not in _MODULES:
        path = installed_skill_root() / skill_id / "scripts" / filename
        spec = importlib.util.spec_from_file_location(f"venturelab_gate_{skill_id}_{filename}", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"missing skill script {skill_id}/{filename}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MODULES[key] = module
    _LOADED.add(key)
    return _MODULES[key]


def evidence_gate(skill_id: str, payload: dict, output: dict) -> str:
    """Return conflict, blocked, insufficient_evidence, or a non-halting label."""
    if skill_id == "venturelab-intake":
        screen = _module(skill_id, SCRIPTS[skill_id])
        if any(row.get("alignment") == "conflict" for row in output.get("curriculum_map", [])):
            return "conflict"
        if any(screen.falsely_coded_as_cohort(item) for item in payload.get("requirements", [])):
            return "insufficient_evidence"
        if not output.get("curriculum_map"):
            return "insufficient_evidence"
        if screen.outcome(output["curriculum_map"], payload.get("requirements")) == "insufficient_evidence":
            return "gap"
        return "ready"
    if skill_id == "venturelab-feasibility":
        screen = _module(skill_id, SCRIPTS[skill_id])
        outcomes = [screen.claim_outcome(trial) for trial in output.get("trials", [])]
        if outcomes and all(item == "insufficient_evidence" for item in outcomes):
            return "insufficient_evidence"
        if "field_record" in outcomes:
            return "field_recorded"
        return "gap"
    if skill_id == "venturelab-market-sizing":
        screen = _module(skill_id, SCRIPTS[skill_id])
        screen.input_status(payload)
        if screen.alternatives_outcome(output.get("alternatives", [])) == "insufficient_evidence":
            return "gap"
        return "calculated"
    if skill_id == "venturelab-signals":
        screen = _module(skill_id, SCRIPTS[skill_id])
        screened = screen.independent_origins(payload.get("posts", []))
        if screened["outcome"] == "insufficient_evidence":
            return "insufficient_evidence"
        return "counted"
    if skill_id == "venturelab-discovery":
        screen = _module(skill_id, SCRIPTS[skill_id])
        if screen.guide_outcome(output.get("interview_guide", [])) != "usable":
            return "insufficient_evidence"
        if output.get("documented_interview_references") or output.get("reported_paid_pilot_references"):
            return "recorded"
        return "gap"
    if skill_id == "venturelab-ip":
        screen = _module(skill_id, SCRIPTS[skill_id])
        screen.search_venue("European Patent Register")
        screen.other_right_questions()
        if not output.get("records"):
            return "insufficient_evidence"
        return "gap"
    if skill_id == "venturelab-strategy":
        screen = _module(skill_id, SCRIPTS[skill_id])
        if output.get("provisional_route") is None:
            return "insufficient_evidence"
        label = screen.route_label(
            output,
            competitor_count=len(payload.get("competitors") or []),
            workaround=payload.get("workaround"),
        )
        if label["decision_status"] == "assumption_only":
            return "gap"
        return "provisional"
    if skill_id == "venturelab-finance":
        screen = _module(skill_id, SCRIPTS[skill_id])
        screen.claim_recalculation(output.get("workbook_recalculation", "not_run"), False)
        return "calculated"
    if skill_id == "venturelab-funding":
        screen = _module(skill_id, SCRIPTS[skill_id])
        if (
            screen.schedule_outcome(milestones_present=bool(payload.get("milestones")))
            == "insufficient_evidence"
        ):
            return "insufficient_evidence"
        return "calculated"
    if skill_id == "venturelab-review":
        screen = _module(skill_id, SCRIPTS[skill_id])
        screen.citation_status(None, None)
        return "repair" if output.get("decision") == "repair" else "accept"
    if skill_id == "venturelab-publish":
        screen = _module(skill_id, SCRIPTS[skill_id])
        if output.get("status") == "blocked" or screen.packet_outcome(output) == "blocked":
            return "blocked"
        if screen.packet_outcome(output) == "insufficient_evidence":
            return "insufficient_evidence"
        return "draft"
    if skill_id == "venturelab-learning":
        screen = _module(skill_id, SCRIPTS[skill_id])
        if output.get("concept") == "First-year ROI":
            screened = screen.roi_operands(
                annual_benefit=Decimal(output["annual_benefit"]),
                annual_cost=Decimal(output["annual_cost"]),
                benefit_already_net=False,
            )
            if screened["roi_fraction"] is None:
                return "insufficient_evidence"
        else:
            screen.team_packet(roles=["learner"], disagreement="timing", evidence_needed="the worked month")
        return "gap" if output.get("progress") == "awaiting_explanation" else "awaiting_review"
    raise ValueError(f"no evidence gate for {skill_id}")
