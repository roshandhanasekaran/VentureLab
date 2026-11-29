"""Small fixed workflows. This is not a LangGraph runtime.

The application queue executes local tasks. Native tasks stay at
waiting_native until a result bundle is imported. API mode is refused
while paid calls are disabled.
"""

from __future__ import annotations

WORKFLOWS: dict[str, list[dict]] = {
    "example": [
        {
            "key": "intake",
            "skill": "project-intake",
            "role": "director",
            "objective": "Record the imported brief and the missing evidence.",
            "deps": [],
            "native": False,
        },
        {
            "key": "finance",
            "skill": "customer-and-venture-finance",
            "role": "financial_analyst",
            "objective": "Calculate the fictional customer and venture scenarios from the frozen assumptions.",
            "deps": ["intake"],
            "native": False,
        },
        {
            "key": "publish",
            "skill": "report-and-presentation",
            "role": "publisher",
            "objective": "Write the workbook, brief and deck from the calculated model.",
            "deps": ["finance"],
            "native": False,
        },
        {
            "key": "market",
            "skill": "market-and-competitor-research",
            "role": "evidence_analyst",
            "objective": "Handoff: ask Grok for source-backed segment evidence. Do not invent it.",
            "deps": ["intake"],
            "native": True,
        },
    ],
    "branch-test": [
        {
            "key": "ok-branch",
            "skill": "ok-branch",
            "role": "evidence_analyst",
            "objective": "Sibling branch that completes.",
            "deps": [],
            "native": False,
        },
        {
            "key": "bad-branch",
            "skill": "bad-branch",
            "role": "evidence_analyst",
            "objective": "Sibling branch that fails.",
            "deps": [],
            "native": False,
        },
        {
            "key": "join",
            "skill": "join",
            "role": "director",
            "objective": "Join after both branches.",
            "deps": ["ok-branch", "bad-branch"],
            "native": False,
        },
    ],
}
