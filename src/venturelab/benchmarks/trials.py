"""Offline falsification trials with held-back outcome fields and explicit verdicts."""

from datetime import date
from decimal import Decimal, localcontext

from venturelab.finance import subscription_kpis
from venturelab.finance.customer import metered_customer_value
from venturelab.skill_tools import run_local_skill

from .comparison import compare


def _trial(case, label, expected, observed, reason, failure_action, **evidence):
    return {
        "case_id": case["id"],
        "label": label,
        "status": "passed" if expected == observed else "failed",
        "expected": expected,
        "observed": observed,
        "reason": reason,
        "failure_action": failure_action,
        "source_ids": [s["id"] for s in case["sources"]],
        **evidence,
    }


def _reported(case, label):
    """Reveal only the published column of the selected outcome."""
    return next(row["published"] for row in case["comparisons"] if row["label"] == label)


def _review(case, registry, label, checks, assertions, expected, reason, failure_action):
    result = run_local_skill(
        registry,
        registry.pin("venturelab-review"),
        {
            "fixture": True,
            "target_version": "controlled-trial-v1",
            "checks": checks,
            "assertions": assertions,
        },
    )
    output = result["output"]
    observed = {"decision": output["decision"], "finding_reasons": [x["reason"] for x in output["findings"]]}
    return _trial(
        case,
        label,
        expected,
        observed,
        reason,
        failure_action,
        skill_pin=result["pin"],
        tools=result["tool_calls"],
        synthetic_validation=True,
        input_manifest_hash=result["result"]["input_manifest_hash"],
        checks=output["checks"],
    )


def _dropbox(case, registry):
    raw = case["inputs"]
    # Explicit allowlist. The withheld ARPU, gross profit and comparison results
    # never enter the finance function, including in the perturbed replay below.
    features = {
        "currency": raw["currency"],
        "annual_revenue": raw["annual_revenue_usd"],
        "annual_cost_of_revenue": raw["annual_cost_of_revenue_usd"],
        "opening_paying_units": raw["opening_paying_units_2023_12_31"],
        "closing_paying_units": raw["closing_paying_units_2024_12_31"],
    }
    model = subscription_kpis(**features)
    with localcontext() as ctx:
        ctx.prec = 50
        revenue = Decimal(features["annual_revenue"])
        money_half_step = Decimal(raw["display_step_usd"]) / 2
        count_half_step = Decimal(raw["display_step_paying_units"]) / 2
        bounds = (
            (revenue - money_half_step) / (model.average_paying_units + count_half_step),
            (revenue + money_half_step) / (model.average_paying_units - count_half_step),
        )
    reported_arpu = _reported(case, "Annual ARPU")
    arpu = compare(
        "Annual ARPU",
        model.annual_arpu,
        reported_arpu,
        "USD per paying user-year",
        input_bounds=bounds,
        quantum="0.01",
        source_ids=(case["sources"][0]["id"],),
    )
    yield _trial(
        case,
        "Reconstruct withheld FY2024 ARPU",
        True,
        arpu["status"] in {"exact", "consistent_with_rounding"},
        "The finance core received annual revenue, cost and paying-unit counts. The separately disclosed "
        "ARPU was revealed for scoring after calculation. This is a same-period KPI reconstruction.",
        "Inspect unit scaling, the denominator convention and the rounding bounds.",
        features=features,
        comparison=arpu,
    )

    reference = _reported(case, "Gross profit")
    critical = {"decision": "repair", "finding_reasons": ["claim missing citation"]}
    yield _review(
        case,
        registry,
        "Disclosure claim supplied without its passage",
        [],
        [
            {
                "assertion": f"Dropbox reported consolidated FY2024 gross profit of USD {reference}.",
                "provenance": "observed",
            }
        ],
        critical,
        "The value was drawn from the filing, then the locator and source passage were deliberately "
        "withheld from the review packet.",
        "Block publication and obtain the original filing passage.",
    )
    numeric = [
        {
            "label": "gross-profit",
            "actual": str(model.gross_profit + 1_000_000),
            "expected": reference,
            "unit": "USD",
        }
    ]
    yield _review(
        case,
        registry,
        "Inject a USD 1 million gross-profit error",
        numeric,
        [],
        {"decision": "repair", "finding_reasons": ["numeric mismatch"]},
        "The reported figure remains fixed. A deliberate USD 1 million increase is applied only "
        "to the calculated gross profit.",
        "Block publication and reconcile the revenue and cost inputs.",
    )

    corrupted = dict(
        features,
        annual_revenue=str(revenue + 1_000_000),
        annual_cost_of_revenue=str(Decimal(features["annual_cost_of_revenue"]) + 1_000_000),
    )
    equal_profit = subscription_kpis(**corrupted).gross_profit
    yield _review(
        case,
        registry,
        "Offsetting fabricated inputs preserve gross profit",
        [
            {
                "label": "gross-profit",
                "actual": str(equal_profit),
                "expected": reference,
                "unit": "USD",
            }
        ],
        [
            {
                "assertion": "The altered revenue and cost inputs agree with the filing.",
                "provenance": "observed",
            }
        ],
        critical,
        "Both revenue and cost are artificially inflated by USD 1 million. Gross profit still agrees, "
        "but the unsupported input assertion must trigger repair.",
        "Inspect the two original line items separately.",
    )


def _nintendo(case, registry):
    # Freeze only facts presented in the prelaunch guidance; read the outcome afterwards.
    at_cutoff = case["inputs"]
    prediction = Decimal(at_cutoff["forecast_units"])
    cutoff = date.fromisoformat(at_cutoff["information_cutoff"])
    outcome = case["outcome"]
    launch = date.fromisoformat(outcome["public_launch_date"])
    comparison = compare(
        "Frozen launch shipment guidance",
        prediction,
        outcome["reported_units"],
        "hardware units",
        basis="issuer_forecast",
        quantum="10000",
        source_ids=(at_cutoff["forecast_source_id"], outcome["source_id"]),
    )
    yield _trial(
        case,
        "Score the frozen prelaunch shipment guidance",
        {"prelaunch": True, "underforecast_units": "740000"},
        {
            "prelaunch": cutoff < date(launch.year, launch.month, 1),
            "underforecast_units": str(-Decimal(comparison["delta"])),
        },
        "The October 2016 issuer guidance was frozen using a November 1 information cutoff, "
        "before the entire March shipping window. Passing verifies error scoring.",
        "Check the forecast vintage, fiscal cutoff and shipment basis.",
        comparison=comparison,
    )

    unknown = compare("Illustrative retail sell-through", prediction, None, "consumer units")
    yield _trial(
        case,
        "Worldwide consumer sell-through remains unknown",
        {"status": "unknown", "reference": None, "delta": None},
        {"status": unknown["status"], "reference": unknown["published"], "delta": unknown["delta"]},
        "Use the guidance count as a deliberately hypothetical consumer-demand scenario. The cited "
        "worldwide figure measures shipments. Neither source supplies a comparable worldwide retail outcome.",
        "Obtain period-matched global retail sell-through before scoring the consumer scenario.",
        hypothetical_input=str(prediction),
    )
    result = run_local_skill(
        registry,
        registry.pin("venturelab-discovery"),
        {
            "segment": "Launch-period buyers of Nintendo Switch",
            "observations": [],
        },
    )
    output = result["output"]
    yield _trial(
        case,
        "Shipment disclosures leave customer-discovery gaps",
        {
            "interview_refs": [],
            "paid_pilot_refs": [],
            "missing_roles": ["approver", "buyer", "gatekeeper", "user"],
        },
        {
            "interview_refs": output["documented_interview_references"],
            "paid_pilot_refs": output["reported_paid_pilot_references"],
            "missing_roles": output["missing_roles"],
        },
        "The two issuer disclosures supply no customer interview records or paid-pilot observations.",
        "Require linked discovery evidence before promoting a buying hypothesis.",
        skill_pin=result["pin"],
        tools=result["tool_calls"],
        input_manifest_hash=result["result"]["input_manifest_hash"],
    )


def _catalyst(case):
    raw = case["inputs"]
    buildings = raw["normalised_annual_usage_by_building"]
    # Only baseline, retrofit and the period tariff contribute to the gross-energy estimate.
    model = metered_customer_value(
        baseline_kwh=sum(b["baseline_kwh"] for b in buildings),
        retrofit_kwh=sum(b["retrofit_kwh"] for b in buildings),
        tariff_per_kwh=raw["electricity_tariff_usd_per_kwh"],
        annual_subscription=0,
        annual_maintenance=0,
        installation=raw["actual_installed_cost_usd"],
    )
    reference = sum(b["published_annual_saving_usd_per_unit"] * b["units"] for b in buildings)
    scored = compare(
        "Annual gross avoided electricity cost",
        model.gross_annual_saving,
        reference,
        "USD per year",
        quantum=str(sum(b["units"] for b in buildings)),
        source_ids=(case["sources"][0]["id"],),
    )
    yield _trial(
        case,
        "Withhold the reported per-unit electricity-dollar savings",
        True,
        scored["status"] in {"exact", "consistent_with_rounding"},
        "The metered calculation uses the study's weather-normalised annual inputs. "
        "The separate Table 21 per-unit dollar figures enter only the scoring step.",
        "Check the tariff, equipment counts and annualisation basis.",
        comparison=scored,
    )


def run_trials(cases, registry) -> list[dict]:
    """Run relevant trials against the supplied case reports, keeping independent scoring targets separate."""
    rows = []
    for case in cases:
        if case["id"] == "nintendo":
            rows.extend(_nintendo(case, registry))
        elif case["id"] == "dropbox":
            rows.extend(_dropbox(case, registry))
        elif case["id"] == "catalyst":
            rows.extend(_catalyst(case))
    return rows
