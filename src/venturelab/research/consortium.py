"""Consortium and organisation records.

A grant contribution is not a total project cost, and membership is not
buying intent. Person records from project search are not stored.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from venturelab.contracts import Organisation, Relationship, Source
from venturelab.contracts.base import SourceRef
from venturelab.research.identity import safe_id
from venturelab.research.store import ResearchStore


@dataclass(frozen=True)
class OrganisationDraft:
    name: str
    public_identifier: str | None
    organisation_type: str
    location: str | None
    role: str
    evidence_field: str = ""
    evidence_text: str = ""


@dataclass(frozen=True)
class ConsortiumDraft:
    provider: str
    external_id: str
    title: str
    summary: str
    url: str
    funder: str | None
    programme: str | None
    geography: str | None
    start_on: date | None
    end_on: date | None
    grant_contribution: Decimal | None
    grant_currency: str | None
    total_cost: Decimal | None
    total_currency: str | None
    fund_type: str | None
    organisations: tuple[OrganisationDraft, ...]


@dataclass(frozen=True)
class StoredConsortium:
    record_id: str
    organisations: tuple[Organisation, ...]
    relationships: tuple[Relationship, ...]


def money_conflict(role: str, amount: Decimal, draft: ConsortiumDraft) -> str | None:
    """Flag a statement that uses the grant figure as the total cost, or the reverse."""
    grant = draft.grant_contribution
    total = draft.total_cost
    if grant is None or total is None or grant == total:
        return None
    if role == "total_cost" and amount == grant:
        return "The amount matches the grant contribution, not the total project cost."
    if role == "grant_contribution" and amount == total:
        return "The amount matches the total project cost, not the grant contribution."
    return None


def materialise(
    store: ResearchStore,
    *,
    project_id: str,
    draft: ConsortiumDraft,
    source: Source,
    locator: str,
) -> StoredConsortium:
    """Write organisations and cited edges. Buying intent is never inferred."""
    record_id = safe_id("con-", f"{draft.provider}:{draft.external_id}")
    organisations: list[Organisation] = []
    seen: set[str] = set()
    role_by_id: dict[str, str] = {}
    evidence_by_id: dict[str, str] = {}
    for item in draft.organisations:
        identifier = item.public_identifier or item.name.casefold()
        organisation_id = safe_id("org-", f"{draft.provider}:{identifier}")
        if organisation_id in seen:
            continue
        seen.add(organisation_id)
        role_by_id[organisation_id] = item.role
        evidence_by_id[organisation_id] = item.evidence_field
        organisation = Organisation(
            schema_version=1,
            project_id=project_id,
            organisation_id=organisation_id,
            version=1,
            name=item.name,
            public_identifier=item.public_identifier,
            organisation_type=item.organisation_type,
            location=item.location,
            sources=[
                SourceRef(
                    source_id=source.source_id,
                    version=source.version,
                    locator=item.evidence_field or locator,
                )
            ],
        )
        store.save_organisation(organisation)
        organisations.append(organisation)
    relationships: list[Relationship] = []
    for organisation_id, role in role_by_id.items():
        if role == "funder":
            relationship_type = "funding"
            rationale = (
                "The source records a funder and a grant contribution. "
                "That is not revenue, a purchase, or the total project cost."
            )
        elif role == "coordinator":
            relationship_type = "coordination"
            rationale = (
                "The source names this organisation as the coordinator. Membership is not buying intent."
            )
        else:
            relationship_type = "membership"
            rationale = (
                "The source names this organisation as a participant. Membership is not buying intent."
            )
        edge_locator = evidence_by_id.get(organisation_id) or locator
        relationship = Relationship(
            schema_version=1,
            project_id=project_id,
            relationship_id=safe_id("rel-", f"{organisation_id}:{record_id}:{relationship_type}"),
            version=1,
            from_id=organisation_id,
            to_id=record_id,
            relationship_type=relationship_type,
            start_on=draft.start_on,
            end_on=draft.end_on,
            sources=[SourceRef(source_id=source.source_id, version=source.version, locator=edge_locator)],
            confidence_rationale=f"{rationale} The supporting field is {edge_locator}.",
        )
        store.save_relationship(relationship)
        relationships.append(relationship)
    payload = {
        "provider": draft.provider,
        "external_id": draft.external_id,
        "title": draft.title,
        "summary": draft.summary,
        "url": draft.url,
        "funder": draft.funder,
        "programme": draft.programme,
        "geography": draft.geography,
        "start_on": draft.start_on.isoformat() if draft.start_on else None,
        "end_on": draft.end_on.isoformat() if draft.end_on else None,
        "grant_contribution": _money(draft.grant_contribution),
        "grant_currency": draft.grant_currency,
        "total_cost": _money(draft.total_cost),
        "total_currency": draft.total_currency,
        "fund_type": draft.fund_type,
        "source_id": source.source_id,
        "source_version": source.version,
        "locator": locator,
    }
    store.save_consortium(
        project_id=project_id,
        record_id=record_id,
        version=1,
        external_id=draft.external_id,
        grant_contribution=_money(draft.grant_contribution),
        total_cost=_money(draft.total_cost),
        payload=json.dumps(payload, sort_keys=True),
    )
    return StoredConsortium(record_id, tuple(organisations), tuple(relationships))


def _money(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return format(value, "f")
