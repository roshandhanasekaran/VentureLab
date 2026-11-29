"""Fictional Predictive Building Controls case.

Every figure is a hypothetical test input from the VentureLab plan. Nothing
here is a customer interview, a market study, or an observed energy saving.
"""

from __future__ import annotations

from sqlalchemy import select

from venturelab.finance.presentation import DEMO_LABEL
from venturelab.services.operations import (
    add_document,
    create_assumption,
    create_project,
    create_workflow_run,
)
from venturelab.settings import Settings
from venturelab.storage.orm import DecisionRow, OrganisationRow, ProjectRow, RelationshipRow
from venturelab.util import new_id, utcnow

DEMO_PROJECT_ID = "prj_demo_predictive_controls"
BRIEF = """# Predictive Building Controls

DEMO / FIXTURE. This case is fictional. It is not Cambridge's Smarter Thermostats
project and it is not a real venture.

## Objective
Practice the commercialisation workflow on labelled hypothetical inputs.

## Invention
A software controller that might reduce part of a building's energy use.
No measured saving is claimed.

## Geography
United Kingdom, as a fictional scenario.

## Currency
GBP.

## What is not known
There are no customer interviews, no market study, and no observed energy saving.
"""

CUSTOMER = {
    "total_energy_bill_gbp": "120000",
    "addressable_share": "0.60",
    "reduction_on_addressable": "0.20",
    "annual_subscription_gbp": "4800",
    "annual_maintenance_gbp": "1200",
    "installation_gbp": "6000",
    "currency": "GBP",
    "fictional": True,
}

VENDOR = {
    "new_sites_per_month": 5,
    "horizon_months": 12,
    "prepaid_subscription_gbp": "4800",
    "monthly_earn_gbp": "400",
    "installation_fee_gbp": "6000",
    "installation_direct_cost_gbp": "4500",
    "recurring_direct_cost_gbp": "70",
    "cac_per_new_site_gbp": "1800",
    "fixed_opex_per_month_gbp": "12000",
    "opening_cash_gbp": "100000",
    "renew_expiring": False,
    "term_months": 12,
    "currency": "GBP",
    "fictional": True,
}


def seed_demo(session, settings: Settings) -> dict:
    from sqlalchemy.exc import IntegrityError

    existing = session.get(ProjectRow, DEMO_PROJECT_ID)
    if existing is not None:
        return {"project_id": existing.id, "run_id": None, "created": False, "demo_label": DEMO_LABEL}
    try:
        project = create_project(
            session,
            {
                "id": DEMO_PROJECT_ID,
                "name": "Predictive Building Controls",
                "objective": "Practice commercialisation analysis on a fictional building-controls product.",
                "geography": "United Kingdom",
                "reporting_currency": "GBP",
                "data_class": "fixture",
                "fictional": True,
            },
        )
        session.commit()
    except IntegrityError:
        session.rollback()
        return {"project_id": DEMO_PROJECT_ID, "run_id": None, "created": False, "demo_label": DEMO_LABEL}
    add_document(
        session,
        settings,
        project.id,
        "brief.md",
        BRIEF.encode("utf-8"),
        text=BRIEF,
    )
    create_assumption(
        session,
        project.id,
        {
            "definition": "Fictional customer and venture inputs copied from the plan's test fixture.",
            "rationale": "Hypothetical acceptance data. Not researched economics.",
            "owner": "fixture",
            "customer": CUSTOMER,
            "vendor": VENDOR,
        },
    )
    organisation_id = new_id("org")
    session.add(
        OrganisationRow(
            id=organisation_id,
            project_id=project.id,
            name="Northwind Estates (fictional)",
            org_type="example",
            fictional=True,
            data_class="fixture",
            demo_label=DEMO_LABEL,
            created_at=utcnow(),
        )
    )
    session.add(
        RelationshipRow(
            id=new_id("rel"),
            project_id=project.id,
            from_id=organisation_id,
            to_id=project.id,
            relationship_type="mentioned_in_fixture",
            source_id=None,
            note="Fictional label only. Membership is not buying intent and no grant figure is claimed.",
            fictional=True,
            data_class="fixture",
            demo_label=DEMO_LABEL,
            created_at=utcnow(),
        )
    )
    session.add(
        DecisionRow(
            id=new_id("dec"),
            project_id=project.id,
            run_id=None,
            title="Keep this case fictional",
            chosen_path="Use the labelled fixture for practice only.",
            reasoning="There is no customer evidence and no observed saving.",
            actor="fixture",
            fictional=True,
            data_class="fixture",
            demo_label=DEMO_LABEL,
            created_at=utcnow(),
        )
    )
    created = create_workflow_run(
        session,
        settings,
        project.id,
        {"mode": "fixture", "workflow": "example", "title": "Deterministic example"},
    )
    session.commit()
    from venturelab.storage.db import make_engine, session_factory
    from venturelab.worker.runtime import process_available

    engine = make_engine(settings)
    process_available(session_factory(engine), settings)
    engine.dispose()
    session.expire_all()
    return {
        "project_id": project.id,
        "run_id": created["id"],
        "created": True,
        "demo_label": DEMO_LABEL,
    }


def demo_project(session) -> ProjectRow | None:
    return session.scalars(select(ProjectRow).where(ProjectRow.id == DEMO_PROJECT_ID)).first()
