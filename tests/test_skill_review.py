"""Review behaviour: mismatches, unreviewed citations, and the repair limit."""

from tests.procedure_support import load_script
from venturelab.skill_tools import execute_skill, skill_input_example


def test_an_inferred_claim_stays_unreviewed_and_the_task_still_succeeds():
    from venturelab.skill_tools import run_local_skill
    from venturelab.skills import SkillRegistry

    registry = SkillRegistry.load()
    data = skill_input_example("venturelab-review")
    data["assertions"] = [{"assertion": "Demand is broad", "provenance": "inferred"}]
    result = run_local_skill(registry, registry.pin("venturelab-review"), data)
    assert result["output"]["decision"] == "repair"
    assert result["output"]["evidence_outcome"] == "repair"
    assert result["result"]["status"] == "succeeded"
    assert "citation" in result["output"]["findings"][0]["reason"]


def test_matching_assumption_accepts_the_numeric_gate_only():
    screen = load_script("venturelab-review", "screen.py")
    output = execute_skill("venturelab-review", skill_input_example("venturelab-review"))
    assert output["fixture"] is True
    assert output["decision"] == "accept" and output["findings"] == []
    assert screen.commercial_recommendation("accept", None) == "insufficient_evidence"
    assert screen.commercial_recommendation("accept", "validate_further") == "validate_further"
    assert screen.citation_status("p.1", "supports")["support_status"] == "unreviewed"


def test_wrong_bill_wrong_fraction_and_unread_citations_are_critical():
    screen = load_script("venturelab-review", "screen.py")
    data = skill_input_example("venturelab-review")
    data["checks"][0]["actual"] = "24000"
    data["checks"][0]["expected"] = "14400"
    output = execute_skill("venturelab-review", data)
    assert output["decision"] == "repair"
    assert output["findings"][0]["severity"] == "critical"
    assert output["findings"][0]["reason"] == "numeric mismatch"

    fraction = skill_input_example("venturelab-review")
    fraction["checks"][0]["actual"] = "20"
    fraction["checks"][0]["expected"] = "0.20"
    assert execute_skill("venturelab-review", fraction)["decision"] == "repair"

    cited = skill_input_example("venturelab-review")
    cited["assertions"] = [{"assertion": "All sites saved 20%", "provenance": "observed", "locator": "p.1"}]
    cited_output = execute_skill("venturelab-review", cited)
    assert cited_output["decision"] == "repair"
    assert "adjudication" in cited_output["findings"][0]["reason"]
    status = screen.citation_status("p.1", "supports")
    assert status["support_status"] == "unreviewed" and status["outcome"] == "needs_adjudication"
    assert screen.citation_status("https://example.org/paper", None)["outcome"] == "insufficient_evidence"
    assert screen.citation_status("p.1", "contradicts")["outcome"] == "disputed"
    assert (
        screen.scope_mismatch(stated_year=2026, source_year=2019, stated_unit="site", source_unit="site")
        == "mismatch"
    )
    assert screen.commercial_recommendation("repair", "proceed") == "blocked"


def test_repair_budget_stays_on_the_workflow_and_empty_checks_fail():
    """Automatic repair stops in Workflow.admit. This skill does not keep a second counter."""
    import inspect

    from venturelab.workflow.engine import Workflow

    assert inspect.signature(Workflow.admit).parameters["max_reviews"].default == 2
    empty = skill_input_example("venturelab-review")
    empty["checks"] = []
    empty["assertions"] = []
    empty_output = execute_skill("venturelab-review", empty)
    assert empty_output["decision"] == "repair"
    assert empty_output["findings"][0]["reason"] == "no checks or assertions supplied"

    calculated = skill_input_example("venturelab-review")
    calculated["assertions"] = [
        {"assertion": "Benefit is 2400", "provenance": "calculated", "calculation_check": "missing-label"}
    ]
    assert execute_skill("venturelab-review", calculated)["decision"] == "repair"

    within = skill_input_example("venturelab-review")
    within["checks"][0]["actual"] = "2400.01"
    within["checks"][0]["tolerance"] = "0.01"
    assert execute_skill("venturelab-review", within)["decision"] == "accept"
    outside = skill_input_example("venturelab-review")
    outside["checks"][0]["actual"] = "2400.02"
    outside["checks"][0]["tolerance"] = "0.01"
    assert execute_skill("venturelab-review", outside)["decision"] == "repair"
