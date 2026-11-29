"""Publication gates the local pin check does not apply.

A draft packet is not a rendered file. Missing figures, missing limitations,
a unit conflict, or a loss described as profit keep the packet from being ready.
"""

from decimal import Decimal

from venturelab.skill_tools.decisions import negative_result_called_profit


def packet_outcome(result: dict) -> str:
    if result.get("status") == "blocked" or result.get("decision_packet") is None:
        return "blocked"
    packet = result["decision_packet"]
    if not packet.get("figures") or not packet.get("limitations"):
        return "insufficient_evidence"
    return "draft"


def figure_units(figures: list[dict], expected_unit: str) -> dict:
    bad = [
        figure.get("name", figure.get("metric_id"))
        for figure in figures
        if figure.get("unit") != expected_unit
    ]
    if bad:
        return {"outcome": "blocked", "figures": bad}
    return {"outcome": "aligned", "figures": []}


def loss_called_profit(operating_result: Decimal, text: str) -> bool:
    """Delegate to the publish blocker so the script and the exercise cannot drift."""
    return negative_result_called_profit(operating_result, [text])
