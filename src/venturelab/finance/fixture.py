"""Fictional Predictive Building Controls case, specification section 16."""

from dataclasses import asdict, replace
from decimal import Decimal

from .customer import CustomerInputs, customer_scenarios, customer_value
from .vendor import Period, SalesMonth, VendorInputs, vendor_forecast


def finance_fixture_inputs() -> dict:
    """Return a fresh, JSON-portable snapshot of every fixture input."""
    return {
        "case": "Predictive Building Controls",
        "fixture": True,
        "currency": "GBP",
        "model_version": "1.0",
        "customer_months": 60,
        "prepaid_subscription": False,
        "customer": {
            "annual_energy_bill": "120000",
            "addressable_share": "0.60",
            "cost_reduction": "0.20",
            "annual_subscription": "4800",
            "annual_maintenance": "1200",
            "installation": "6000",
        },
        "scenario_cost_reductions": {"downside": "0.10", "base": "0.20", "upside": "0.25"},
        "vendor": {
            "annual_subscription": "4800",
            "installation_fee": "6000",
            "installation_cost": "4500",
            "monthly_service_cost": "70",
            "acquisition_cost": "1800",
            "monthly_opex": "12000",
            "opening_cash": "100000",
            "installation_collection_lag": 0,
            "direct_payment_lag": 0,
        },
        "sales_months": [
            {"eligible_starts": 5, "deployment_capacity": 5, "renewals": None} for _ in range(24)
        ],
        "expiry_variant": {"month": 13, "renewals": 0},
    }


def _period(period: Period) -> dict:
    result = asdict(period)
    for name in (
        "earned_revenue",
        "cash_receipts",
        "gross_profit",
        "operating_result",
        "operating_cash_movement",
    ):
        result["flows"][name] = getattr(period.flows, name)
    return result


def _json(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dict):
        return {k: _json(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json(v) for v in value]
    return value


def finance_fixture() -> dict:
    """Run both published golden cases. Decimal outputs are serialized as strings."""
    snapshot = finance_fixture_inputs()
    customer = CustomerInputs(**snapshot["customer"])
    value = customer_value(
        customer, prepaid_subscription=snapshot["prepaid_subscription"], months=snapshot["customer_months"]
    )
    scenarios = customer_scenarios(
        customer, snapshot["scenario_cost_reductions"], prepaid_subscription=snapshot["prepaid_subscription"]
    )
    vendor = VendorInputs(**snapshot["vendor"])
    schedule = [SalesMonth(**item) for item in snapshot["sales_months"]]
    forecast = vendor_forecast(vendor, schedule)
    variant = snapshot["expiry_variant"]
    index = variant["month"] - 1
    schedule[index] = replace(schedule[index], renewals=variant["renewals"])
    expiry = vendor_forecast(vendor, schedule[: index + 1])
    return _json(
        {
            "fixture": True,
            "currency": snapshot["currency"],
            "model_version": snapshot["model_version"],
            "customer": asdict(value),
            "customer_scenarios": {k: asdict(v) for k, v in scenarios.items()},
            "year_one_vendor": _period(forecast.years[0]),
            "year_two_vendor": _period(forecast.years[1]),
            "month_13_renewal": _period(forecast.months[index]),
            "month_13_expiry": _period(expiry.months[index]),
        }
    )
