"""Synthetic teaching inputs and dependency-aware stage assignments for the local graph."""

from decimal import Decimal

from venturelab.finance import finance_fixture_inputs


def fixture_skill_inputs() -> dict:
    case = finance_fixture_inputs()
    version = "building-controls-v1"
    values = {
        "intake": {
            "project": case["case"],
            "objective": "Evaluate conditional customer savings",
            "geography": "UK",
            "requirements": [
                {
                    "deliverable": "Report",
                    "applicability": "public_programme",
                    "source": "Fixture programme description",
                    "locator": "assessment section",
                }
            ],
        },
        "feasibility": {
            "mechanism": "Adjust heating schedules",
            "trials": [
                {
                    "environment": "simulation",
                    "metric": "addressable cost reduction",
                    "measurement": "20% assumed",
                    "source": "fixture:simulation",
                }
            ],
        },
        "market-sizing": {
            "geography": "UK",
            "segment": "Commercial buildings",
            "buyer_role": "facilities manager",
            "buying_unit": "site",
            "currency": "GBP",
            "year": 2026,
            "total_units": 1000,
            "serviceable_units": 400,
            "channel_reach": 120,
            "sales_capacity": 90,
            "deployment_capacity": 12,
            "conversion": "0.255",
            "annual_price": "4800",
            "assumptions_version": version,
            "alternatives": ["Manual heating schedules"],
        },
        "signals": {
            "posts": [
                {
                    "origin": "pilot-post",
                    "link": "https://example.org/controls",
                    "theme": "scheduling",
                    "kind": "opinion",
                },
                {
                    "origin": "pilot-post",
                    "link": "https://example.org/repost",
                    "theme": "scheduling",
                    "kind": "repost",
                },
            ]
        },
        "discovery": {
            "segment": "Facilities teams",
            "observations": [
                {
                    "role": "user",
                    "kind": "simulated",
                    "insight": "Test whether manual schedules cause downtime.",
                }
            ],
        },
        "ip": {
            "records": [
                {
                    "family": "Fictional control method",
                    "jurisdiction": "GB",
                    "reported_status": "application",
                    "source": "fixture:application",
                }
            ]
        },
        "strategy": {
            "segment": "UK facilities teams",
            "horizon_months": 12,
            "routes": [
                {
                    "channel": "direct",
                    "qualified_buyers": 90,
                    "conversion": "0.255",
                    "deployment_limit": 12,
                    "sale_months": 6,
                },
                {
                    "channel": "partner",
                    "qualified_buyers": 35,
                    "conversion": "0.20",
                    "deployment_limit": 10,
                    "sale_months": 5,
                },
            ],
        },
        "finance": {
            "assumptions_version": version,
            "currency": case["currency"],
            "customer": case["customer"],
            "vendor": case["vendor"],
            "sales_months": case["sales_months"],
            "prepaid_subscription": case["prepaid_subscription"],
            "reduction_scenarios": case["scenario_cost_reductions"],
        },
        "funding": {
            "currency": "GBP",
            "opening_cash": "40000",
            "minimum_buffer": "30000",
            "milestones": [
                {"month": 1, "objective": "Commission pilot", "cost": "12000", "committed_receipts": "1000"},
                {"month": 2, "objective": "Complete baseline", "cost": "7000", "committed_receipts": "0"},
            ],
        },
        "review": {
            "target_version": version,
            "checks": [
                {"label": "Customer first-year benefit", "actual": "2400", "expected": "2400", "unit": "GBP"}
            ],
            "assertions": [
                {"assertion": "Savings depend on achieving a 20% reduction.", "provenance": "assumed"}
            ],
        },
        "publish": {
            "title": case["case"],
            "model_version": version,
            "model_metrics": {"customer_year_one_net": "2400"},
            "model_units": {"customer_year_one_net": case["currency"]},
            "figures": [
                {
                    "metric_id": "customer_year_one_net",
                    "name": "Conditional first-year net benefit",
                    "value": "2400",
                    "unit": "GBP",
                    "model_version": version,
                }
            ],
            "critical_findings": [],
            "limitations": ["Fictional inputs; deployment performance requires measurement."],
            "recommendation": "Validate through a metered pilot.",
        },
        "learning": {"concept": "prepaid_service", "annual_fee": "4800", "prepaid_contracts": 5},
    }
    return {"venturelab-" + name: {"fixture": True, **value} for name, value in values.items()}


def skill_input_example(skill_id: str) -> dict:
    return fixture_skill_inputs()[skill_id]


STAGE_SKILLS = {
    "intake": "intake",
    "scope": "intake",
    "technology": "feasibility",
    "market": "market-sizing",
    "signals": "signals",
    "evidence_review": "review",
    "strategy": "strategy",
    "finance": "finance",
    "independent_review": "review",
    "publish": "publish",
    "repair": "review",
    "ip": "ip",
    "discovery": "discovery",
    "funding": "funding",
    "learning": "learning",
}


def stage_assignment(stage: str, previous: dict[str, dict]) -> tuple[str, dict]:
    """Materialise the next exercise using only fixture inputs and pinned predecessor results.

    The worker supplies the transitive closure of its immutable upstream records.
    The fictional finance case has its own independently specified sales schedule.
    """
    skill_id = "venturelab-" + STAGE_SKILLS[stage]
    data = skill_input_example(skill_id)
    if stage == "scope":
        intake = previous["intake"]
        data.update(project=intake["project"], objective=intake["objective"], geography=intake["geography"])
    elif stage in {"technology", "market", "signals"}:
        if stage == "market":
            data["geography"] = previous["scope"]["geography"]
    elif stage == "evidence_review":
        data["checks"] = [
            {
                "label": "Independent example origins",
                "actual": str(previous["signals"]["origin_count"]),
                "expected": "1",
                "unit": "origins",
            },
            {
                "label": "Field evidence in the fictional trial",
                "actual": str(previous["technology"]["comparable_field_records"]),
                "expected": "0",
                "unit": "trials",
            },
            {
                "label": "Reachable sites after capacity constraints",
                "actual": str(previous["market"]["obtainable_units"]),
                "expected": "12",
                "unit": "sites",
            },
        ]
        if "ip" in previous:
            data["checks"].append(
                {
                    "label": "Granted patents demonstrated by the fixture",
                    "actual": str(previous["ip"]["grant_records"]),
                    "expected": "0",
                    "unit": "records",
                }
            )
    elif stage == "discovery":
        data["segment"] = previous["market"]["scope"]["segment"]
        for capture in previous["signals"]["posts"]:
            data["observations"].append(
                {"role": "user", "kind": "social", "reference": capture["link"], "insight": capture["theme"]}
            )
    elif stage == "strategy":
        data["routes"][0]["deployment_limit"] = previous["market"]["obtainable_units"]
        if "discovery" in previous:
            data["segment"] = previous["discovery"]["segment"]
    elif stage == "finance":
        strategy = previous["strategy"]
        route = strategy["routes"][0]
        data["commercial_plan"] = {
            "segment": strategy["segment"],
            "channel": route["channel"],
            "first_year_starts": route["starts"],
            "sale_months": route["sale_months"],
        }
    elif stage == "funding":
        finance = previous["finance"]
        months = finance["commercial_forecast"]["months"]
        data.update(currency=finance["currency"], opening_cash=months[0]["opening"]["cash"])
        data["milestones"] = []
        for p in months:
            flows = p["flows"]
            expense = sum(
                Decimal(flows[k]) for k in ("direct_cost_payments", "acquisition_expense", "fixed_opex")
            )
            receipts = sum(Decimal(flows[k]) for k in ("subscription_receipts", "installation_receipts"))
            data["milestones"].append(
                {
                    "month": p["last_month"],
                    "objective": "Operate and deploy forecast sites",
                    "cost": str(expense),
                    "scenario_receipts": str(receipts),
                }
            )
    elif stage == "learning":
        finance = previous["finance"]
        m = finance["vendor_months"][0]
        data["prepaid_contracts"] = m["flows"]["starts"]
        data["annual_fee"] = (
            str(Decimal(m["closing"]["arr"]) / data["prepaid_contracts"])
            if data["prepaid_contracts"]
            else "0"
        )
    elif stage == "independent_review":
        finance = previous["finance"]
        values = [
            (finance["customer"]["first_year_net_benefit"], "2400", "customer first-year benefit"),
            (finance["vendor_years"][0]["flows"]["operating_result"], "-33300", "vendor operating result"),
        ]
        data["target_version"] = finance["assumptions_version"]
        data["checks"] = [
            {"label": label, "actual": actual, "expected": expected, "unit": finance["currency"]}
            for actual, expected, label in values
        ]
        data["checks"].extend(previous["evidence_review"]["checks"])
    elif stage == "repair":
        review = previous["independent_review"]
        data["target_version"] = review["target_version"]
        data["checks"] = review["checks"]
    elif stage == "publish":
        finance = previous["finance"]
        data["model_version"] = finance["assumptions_version"]
        data["figures"][0].update(
            value=finance["customer"]["first_year_net_benefit"],
            unit=finance["currency"],
            model_version=data["model_version"],
        )
        data["model_metrics"]["customer_year_one_net"] = finance["customer"]["first_year_net_benefit"]
        data["model_units"]["customer_year_one_net"] = finance["currency"]
        vendor_years = finance.get("vendor_years") or []
        if vendor_years:
            data["operating_result"] = vendor_years[0]["flows"]["operating_result"]
        data["critical_findings"] = [
            f["reason"] for f in previous["independent_review"]["findings"] if f["severity"] == "critical"
        ]
        strategy = previous["strategy"]
        data["recommendation"] = (
            f"Validate the {strategy['provisional_route']} route for {strategy['segment']} through a metered pilot."
        )
        if "funding" in previous:
            if previous["funding"]["currency"] != finance["currency"]:
                raise ValueError("Funding and finance must use the same reporting currency")
            buffer_gap = str(previous["funding"]["capital_to_maintain_buffer"])
            data["model_metrics"]["buffer_gap"] = buffer_gap
            data["model_units"]["buffer_gap"] = previous["funding"]["currency"]
            data["figures"].append(
                {
                    "metric_id": "buffer_gap",
                    "name": "Scenario capital needed to maintain cash buffer",
                    "value": buffer_gap,
                    "unit": finance["currency"],
                    "model_version": data["model_version"],
                }
            )
    return skill_id, data
