"""Small evidence checks. They do not decide that a market claim is true."""

from __future__ import annotations

from venturelab.errors import AppError, FixtureResearchRejected

ALLOWED_SIGNAL_CLASSES = frozenset(
    {"first_hand", "second_hand", "promotional", "opinion", "repost"}
)


def reject_if_fixture_presented_as_research(
    *,
    data_class: str,
    fictional: bool,
    support_status: str,
    presented_as_research: bool,
) -> None:
    if data_class == "fixture" or fictional:
        if support_status == "supported" or presented_as_research:
            raise FixtureResearchRejected()


def require_real_source_for_support(
    *,
    support_status: str,
    provenance_kind: str,
    linked_source_ids: list[str],
    known_source_ids: set[str],
) -> None:
    if support_status != "supported":
        return
    if provenance_kind in {"assumed", "calculated"}:
        raise AppError(
            "support_rejected",
            "A calculated or assumed statement cannot be marked supported. "
            "Correct arithmetic does not make an assumption an observation.",
            422,
        )
    if not linked_source_ids or any(item not in known_source_ids for item in linked_source_ids):
        raise AppError(
            "fabricated_citation",
            "A claim cannot be marked supported without a stored source record.",
            422,
        )


def scope_date_mismatch(scope_year: int | None, presented_as_year: int | None) -> str | None:
    if scope_year is None or presented_as_year is None:
        return None
    if scope_year != presented_as_year:
        return f"The source scope year is {scope_year} and it is being presented as {presented_as_year}."
    return None


def independent_origin_count(origin_ids: list[str]) -> int:
    return len({item for item in origin_ids if item})


def grant_used_as_total_cost(metric: str, source_metric: str) -> str | None:
    if metric == "total_project_cost" and source_metric == "grant_contribution":
        return "A grant contribution is not the total project cost."
    return None


def reject_interview_classification(classification: str) -> None:
    if classification == "customer_interview" or classification not in ALLOWED_SIGNAL_CLASSES:
        raise AppError(
            "signal_classification_rejected",
            "A social post cannot be stored as a customer interview. "
            "Allowed classes are first-hand, second-hand, promotional, opinion and repost.",
            422,
        )
