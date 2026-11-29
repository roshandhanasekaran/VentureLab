"""Reproducible offline product cases evaluated against dated public disclosures."""

from collections import Counter
from decimal import Context, Decimal, localcontext

from venturelab.skill_tools import run_local_skill
from venturelab.skills import SkillRegistry

from . import catalyst, crowdfunding, devices, dropbox, nintendo, vehicles
from .baselines import apple_holdout
from .trials import run_trials

CASE_IDS = ("catalyst", "dropbox", "nintendo", *devices.CASES, *vehicles.CASE_IDS, *crowdfunding.CASE_IDS)


def _case(case_id):
    if case_id in devices.CASES:
        result = devices.run(case_id)
        actual = devices.CASES[case_id].net_sales_usd_millions.current
        frozen = apple_holdout(case_id, actual)
        result["comparisons"].append(frozen["comparison"])
        result["sources"].append(frozen["source"])
        result["forecast"] = frozen["forecast"]
        result["category"] = "Consumer electronics"
        return result
    if case_id in vehicles.CASE_IDS:
        return vehicles.run(case_id) | {"category": "Automotive"}
    if case_id in crowdfunding.CASE_IDS:
        return crowdfunding.run(case_id) | {"category": "Crowdfunding"}
    handler, category = {
        "catalyst": (catalyst.run, "Energy technology"),
        "dropbox": (dropbox.run, "Subscription software"),
        "nintendo": (nintendo.run, "Consumer electronics"),
    }[case_id]
    return handler() | {"category": category}


def _review_case(case, registry):
    checks = []

    # The skill's public decimal contract accepts 38 significant digits. Twenty
    # decimal places preserve ample precision for the published source units.
    def wire(value):
        return format(value.quantize(Decimal("1e-20")), "f")

    for row in case["comparisons"]:
        if row["basis"] != "reconstruction" or row["status"] == "unknown":
            continue
        actual, reported = Decimal(row["calculated"]), Decimal(row["published"])
        tolerance = Decimal(row["published_quantum"] or 0) / 2
        if row["calculated_bounds"]:
            low, high = map(Decimal, row["calculated_bounds"])
            tolerance += actual - low if actual > reported else high - actual
        checks.append(
            dict(
                label=row["label"],
                actual=wire(actual),
                expected=wire(reported),
                tolerance=wire(tolerance),
                unit=row["unit"],
            )
        )

    assertions = [
        {"assertion": c["label"], "provenance": "calculated", "calculation_check": c["label"]} for c in checks
    ]
    if not checks:
        # Shipment guidance is a non-calculated claim requiring passage review.
        # Keep the task actionable when only an issuer forecast and outcome exist.
        assertions.append(
            {
                "assertion": case["comparisons"][0]["label"],
                "provenance": "observed",
                "locator": case["sources"][0]["locator"],
            }
        )
    receipt = run_local_skill(
        registry,
        registry.pin("venturelab-review"),
        {"fixture": False, "target_version": case["id"], "checks": checks, "assertions": assertions},
    )
    return {
        "pin": receipt["pin"],
        "input_manifest_hash": receipt["result"]["input_manifest_hash"],
        "decision": receipt["output"]["decision"],
        "findings": receipt["output"]["findings"],
        "checks": len(checks),
        "tools": receipt["tool_calls"],
    }


def run_benchmarks(case_id=None, *, operations=None):
    """Run the selected case or full suite, its registered review skill and applicable trials."""
    if case_id is not None and case_id not in CASE_IDS:
        raise ValueError("Unknown product case")
    registry = SkillRegistry.load()
    with localcontext(Context(prec=64)):
        cases = [_case(key) for key in ((case_id,) if case_id is not None else CASE_IDS)]
        for case in cases:
            case["numeric_review"] = _review_case(case, registry)
            if operations:
                pin = case["numeric_review"]["pin"]
                operations.skill_run(pin["skill_id"], pin["content_hash"], "success")
        trials = run_trials(cases, registry)
    counts = Counter(row["status"] for case in cases for row in case["comparisons"])
    return {
        "schema_version": 1,
        "summary": {
            "products": len(cases),
            "comparisons": sum(counts.values()),
            "outcomes": dict(counts),
            "review_skill_runs": len(cases),
            "trials_passed": sum(t["status"] == "passed" for t in trials),
            "trials_failed": sum(t["status"] != "passed" for t in trials),
        },
        "cases": cases,
        "blind_tests": trials,
    }
