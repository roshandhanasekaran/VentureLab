"""Map dashboard assumption JSON onto Astra's finance functions.

The calculations stay in customer.py and vendor.py. This module only renames
fields for the workbook, report, and dashboard.
"""

from __future__ import annotations

from decimal import Decimal

from venturelab.finance.customer import CustomerInputs, customer_scenarios, customer_value
from venturelab.finance.vendor import SalesMonth, VendorInputs, vendor_forecast

DEMO_LABEL = "DEMO / FIXTURE"
SCHEMA_VERSION = 1


def present_case(customer: dict, vendor: dict, labels: dict) -> dict:
    customer_view, scenarios = _customer(customer)
    label = labels.get("demo_label") if labels.get("fictional") else None
    vendor_view = _vendor(vendor, demo_label=label if isinstance(label, str) else None)
    return {
        "schema_version": SCHEMA_VERSION,
        "customer": customer_view,
        "scenarios": scenarios,
        "vendor": {key: value for key, value in vendor_view.items() if key != "months"},
        "vendor_months": vendor_view["months"],
        "cash_increased_while_loss": vendor_view["cash_increased_while_loss"],
        "presented_as_research": False,
        **labels,
    }


def _customer(payload: dict) -> tuple[dict, list[dict]]:
    inputs = CustomerInputs(
        annual_energy_bill=Decimal(str(payload["total_energy_bill_gbp"])),
        addressable_share=Decimal(str(payload["addressable_share"])),
        cost_reduction=Decimal(str(payload["reduction_on_addressable"])),
        annual_subscription=Decimal(str(payload["annual_subscription_gbp"])),
        annual_maintenance=Decimal(str(payload["annual_maintenance_gbp"])),
        installation=Decimal(str(payload["installation_gbp"])),
    )
    result = customer_value(inputs)
    named = customer_scenarios(
        inputs,
        {"10%": Decimal("0.10"), "20%": Decimal("0.20"), "25%": Decimal("0.25")},
    )
    scenarios = [
        {
            "name": name,
            "reduction": format(reduction, "f"),
            "gross_annual_saving_gbp": format(value.gross_annual_saving, "f"),
            "recurring_annual_net_saving_gbp": format(value.recurring_annual_net_saving, "f"),
            "first_year_net_benefit_gbp": format(value.first_year_net_benefit, "f"),
            "simple_payback_months": None
            if value.simple_payback_months is None
            else format(value.simple_payback_months, "f"),
            "payback_status": "no_payback" if value.simple_payback_months is None else "achieved",
        }
        for name, reduction, value in (
            ("10%", Decimal("0.10"), named["10%"]),
            ("20%", Decimal("0.20"), named["20%"]),
            ("25%", Decimal("0.25"), named["25%"]),
        )
    ]
    return _customer_view(inputs, result, payload), scenarios


def _customer_view(inputs: CustomerInputs, result, payload: dict) -> dict:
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


def _text(value: Decimal | int) -> str | int:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return format(value, "f")


def vendor_forecast_for(payload: dict):
    """Build Astra's monthly forecast from the dashboard vendor assumption."""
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
    return vendor_forecast(inputs, months)


def _vendor(payload: dict, *, demo_label: str | None = None) -> dict:
    horizon = int(payload.get("horizon_months") or 12)
    forecast = vendor_forecast_for(payload)
    period = forecast.years[0] if horizon >= 12 else forecast.months[-1]
    flows = period.flows
    closing = period.closing
    loss = flows.operating_cash_movement > 0 and flows.operating_result < 0
    month_rows = []
    for item in forecast.months:
        row = {
            "month": item.first_month,
            "active_sites": item.closing.active_sites,
            "service_site_months": item.flows.service_site_months,
            "starts": item.flows.starts,
            "subscription_receipts_gbp": format(item.flows.subscription_receipts, "f"),
            "subscription_revenue_gbp": format(item.flows.subscription_revenue, "f"),
            "installation_revenue_gbp": format(item.flows.installation_revenue, "f"),
            "installation_receipts_gbp": format(item.flows.installation_receipts, "f"),
            "deferred_revenue_gbp": format(item.closing.deferred_revenue, "f"),
            "recurring_direct_cost_gbp": format(item.flows.recurring_direct_cost, "f"),
            "installation_direct_cost_gbp": format(item.flows.installation_direct_cost, "f"),
            "operating_result_gbp": format(item.flows.operating_result, "f"),
            "operating_cash_movement_gbp": format(item.flows.operating_cash_movement, "f"),
            "cash_gbp": format(item.closing.cash, "f"),
            "mrr_gbp": format(item.closing.mrr, "f"),
            "arr_gbp": format(item.closing.arr, "f"),
            "equity_gbp": format(item.closing.equity, "f"),
        }
        if demo_label:
            row["demo_label"] = demo_label
        month_rows.append(row)
    return {
        "closing_active_sites": closing.active_sites,
        "service_site_months": _text(flows.service_site_months),
        "closing_mrr_gbp": format(closing.mrr, "f"),
        "closing_arr_gbp": format(closing.arr, "f"),
        "earned_subscription_revenue_gbp": format(flows.subscription_revenue, "f"),
        "subscription_receipts_gbp": format(flows.subscription_receipts, "f"),
        "closing_deferred_subscription_revenue_gbp": format(closing.deferred_revenue, "f"),
        "installation_revenue_gbp": format(flows.installation_revenue, "f"),
        "installation_receipts_gbp": format(flows.installation_receipts, "f"),
        "total_earned_revenue_gbp": format(flows.earned_revenue, "f"),
        "total_cash_receipts_gbp": format(flows.cash_receipts, "f"),
        "recurring_direct_cost_gbp": format(flows.recurring_direct_cost, "f"),
        "installation_direct_cost_gbp": format(flows.installation_direct_cost, "f"),
        "gross_profit_gbp": format(flows.gross_profit, "f"),
        "acquisition_expense_gbp": format(flows.acquisition_expense, "f"),
        "fixed_opex_gbp": format(flows.fixed_opex, "f"),
        "operating_result_gbp": format(flows.operating_result, "f"),
        "operating_cash_movement_gbp": format(flows.operating_cash_movement, "f"),
        "closing_cash_gbp": format(closing.cash, "f"),
        "closing_equity_gbp": format(closing.equity, "f"),
        "cash_increased_while_loss": loss,
        "months": month_rows,
    }
