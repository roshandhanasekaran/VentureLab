"""API-mode entrypoint. PROVISIONAL. Codex Astra owns orchestration. See VL-002.

A developer install includes LangGraph because Astra put it in the dev group.
This function still refuses to run while paid APIs are disabled. The offline
graph is run_graph_fixture, not this function.
"""

from __future__ import annotations

import importlib.util

from venturelab.errors import AppError, PaidApiDisabled
from venturelab.settings import Settings


def langgraph_installed() -> bool:
    return importlib.util.find_spec("langgraph") is not None


def run_api_workflow(settings: Settings, run_id: str) -> dict:
    if not settings.paid_api_enabled:
        raise PaidApiDisabled()
    if settings.api_run_budget_usd <= 0 or settings.api_month_budget_usd <= 0:
        raise PaidApiDisabled()
    if not settings.xai_api_key:
        raise AppError(
            "api_not_configured",
            "XAI_API_KEY is empty, so API mode was not started.",
            409,
        )
    if not langgraph_installed():
        raise AppError(
            "api_extra_not_installed",
            "The optional api extra (LangGraph and the OpenAI-compatible client) is not installed.",
            409,
            resource=run_id,
        )
    raise AppError(
        "api_worker_not_enabled",
        "The LangGraph worker is scaffolded and was not started.",
        409,
        resource=run_id,
    )
