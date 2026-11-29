"""Map dashboard assumption JSON onto Astra's finance functions.

The calculations stay in customer.py and vendor.py. This module only renames
fields for the workbook, report, and dashboard.
"""

from __future__ import annotations

from decimal import Decimal

from venturelab.finance.customer import CustomerInputs, customer_value
from venturelab.finance.vendor import SalesMonth, VendorInputs, vendor_forecast

DEMO_LABEL = "DEMO/FIXTURE"
SCHEMA_VERSION = 1


def present_case(customer: dict, vendor: dict, labels: dict) -> dict:
    customer_view = _customer(customer)
    vendor_view = _vendor(vendor)
    return {
        "schema_version": SCHEMA_VERSION,
        "customer": customer_view,
        "vendor": {key: value for key, value in vendor_view.items() if key != "months"},
        "vendor_months": vendor_view["months"],
        "cash_increased_while_loss": vendor_view["cash_increased_while_loss"],
        "presented_as_research": False,
        **labels,
    }


def _customer(payload: dict) -> dict:
    inputs = CustomerInputs(
        annual_energy_bill=Decimal(str(payload["total_energy_bill_gbp"])),
        addressable_share=Decimal(str(payload["addressable_share"])),
        cost_reduction=Decimal(str(payload["reduction_on_addressable"])),
        annual_subscription=Decimal(str(payload["annual_subscription_gbp"])),
        annual_maintenance=Decimal(str(payload["annual_maintenance_gbp"])),
        installation=Decimal(str(payload["installation_gbp"])),
    )
    result = customer_value(inputs)
    status = "no_payback" if result.simple_payback_months is None else "achieved"
    return {
        "addressable_annual_bill_gbp": format(result.addressable_spend, "f"),
        "gross_annual_saving_gbp": format(result.gross_annual_saving, "f"),
        "recurring_annual_net_saving_gbp": format(result.recurring_annual_net_saving, "f"),
        "first_year_net_benefit_gbp": format(result.first_year_net_benefit, "f"),
        "first_year_costs_gbp": format(
            inputs.installation + inputs.annual_subscription + inputs.annual_maintenance, "f"
        ),
        "first_year_roi": None if result.first_year_roi is None else format(result.first_year_roi, "f"),
        "simple_payback_months": None
        if result.simple_payback_months is None
        else format(result.simple_payback_months, "f"),
        "payback_status": status,
        "five_year_undiscounted_net_benefit_gbp": format(result.five_year_net_benefit, "f"),
        "statement": (
            "If these assumptions hold, the gross annual saving is conditional. "
            "This is not an observed saving."
        ),
        "fictional_inputs": bool(payload.get("fictional", True)),
    }


def _vendor(payload: dict) -> dict:
    inputs = VendorInputs(
        annual_subscription=Decimal(str(payload["prepaid_subscription_gbp"])),
        installation_fee=Decimal(str(payload["installation_fee_gbp"])),
        installation_cost=Decimal(str(payload["installation_direct_cost_gbp"])),
        monthly_service_cost=Decimal(str(payload["recurring_direct_cost_gbp"])),
        acquisition_cost=Decimal(str(payload["cac_per_new_site_gbp"])),
        monthly_opex=Decimal(str(payload["fixed_opex_per_month_gbp"])),
        opening_cash=Decimal(str(payload["opening_cash_gbp"])),
    )
    horizon = int(payload.get("horizon_months") or 12)
    new_sites = int(payload["new_sites_per_month"])
    renew = bool(payload.get("renew_expiring"))
    months = []
    for index in range(horizon):
        renewals = None
        if index >= 12:
            renewals = new_sites if renew else 0
        months.append(
            SalesMonth(
                eligible_starts=new_sites,
                deployment_capacity=new_sites,
                renewals=renewals,
            )
        )
    forecast = vendor_forecast(inputs, months)
    period = forecast.years[0] if horizon >= 12 else forecast.months[-1]
    loss = period.flows.operating_cash_movement > 0 and period.flows.operating_result < 0
    return {
        "operating_result_gbp": format(period.flows.operating_result, "f"),
        "operating_cash_movement_gbp": format(period.flows.operating_cash_movement, "f"),
        "closing_cash_gbp": format(period.closing.cash, "f"),
        "closing_deferred_subscription_revenue_gbp": format(period.closing.deferred_revenue, "f"),
        "earned_subscription_revenue_gbp": format(period.flows.subscription_revenue, "f"),
        "subscription_receipts_gbp": format(period.flows.subscription_receipts, "f"),
        "cash_increased_while_loss": loss,
        "months": [],
    }
