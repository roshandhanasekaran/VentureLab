"""Deterministic single-currency customer and vendor economics.

The finance skill accepts GBP, USD or EUR and defaults to GBP. Supply every
monetary argument to these pure calculators in that same currency. Monetary
outputs inherit the input currency. ROI and savings fractions are dimensionless.
"""

from .customer import (
    CustomerInputs,
    CustomerValue,
    customer_scenarios,
    customer_value,
    metered_customer_value,
)
from .fixture import finance_fixture, finance_fixture_inputs
from .subscriptions import SubscriptionKPIs, subscription_kpis
from .vendor import Balance, Flows, Forecast, Period, SalesMonth, VendorInputs, vendor_forecast

__all__ = [
    "Balance",
    "CustomerInputs",
    "CustomerValue",
    "Flows",
    "Forecast",
    "Period",
    "SalesMonth",
    "SubscriptionKPIs",
    "VendorInputs",
    "customer_scenarios",
    "customer_value",
    "finance_fixture",
    "finance_fixture_inputs",
    "metered_customer_value",
    "subscription_kpis",
    "vendor_forecast",
]
