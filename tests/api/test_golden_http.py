"""HTTP results compared with the plan's stated figures, not with a second model."""

from __future__ import annotations

import json
from decimal import Decimal

from tests.fixtures.golden_expectations import (
    CUSTOMER_ADDRESSABLE,
    CUSTOMER_FIRST_YEAR_BENEFIT,
    CUSTOMER_FIRST_YEAR_COSTS,
    CUSTOMER_FIVE_YEAR,
    CUSTOMER_GROSS,
    CUSTOMER_PAYBACK_MONTHS,
    CUSTOMER_RECURRING_NET,
    CUSTOMER_ROI,
    MONTH_13_EXPIRE_ACTIVE,
    MONTH_13_EXPIRE_DEFERRED,
    MONTH_13_EXPIRE_EARNED,
    MONTH_13_EXPIRE_RECEIPTS,
    MONTH_13_RENEW_ACTIVE,
    MONTH_13_RENEW_DEFERRED,
    MONTH_13_RENEW_EARNED,
    MONTH_13_RENEW_RECEIPTS,
    NEGATIVE_BENEFIT,
    NEGATIVE_GROSS,
    NEGATIVE_RECURRING,
    NEGATIVE_REDUCTION,
    SCENARIOS,
    VENDOR_ACQUISITION,
    VENDOR_CASH_MOVEMENT,
    VENDOR_CLOSING_ARR,
    VENDOR_CLOSING_CASH,
    VENDOR_CLOSING_DEFERRED,
    VENDOR_CLOSING_EQUITY,
    VENDOR_CLOSING_MRR,
    VENDOR_CLOSING_SITES,
    VENDOR_EARNED_SUBSCRIPTION,
    VENDOR_FIXED_OPEX,
    VENDOR_GROSS_PROFIT,
    VENDOR_INSTALLATION,
    VENDOR_INSTALLATION_DIRECT,
    VENDOR_OPERATING_RESULT,
    VENDOR_RECURRING_DIRECT_TOTAL,
    VENDOR_SERVICE_MONTHS,
    VENDOR_SUBSCRIPTION_RECEIPTS,
    VENDOR_TOTAL_EARNED,
    VENDOR_TOTAL_RECEIPTS,
    WRONG_WHOLE_BILL_GROSS,
    ZERO_SAVINGS_BENEFIT,
    ZERO_SAVINGS_GROSS,
    ZERO_SAVINGS_RECURRING,
)
from venturelab.finance.presentation import DEMO_LABEL


def _customer(**overrides) -> dict:
    body = {
        "total_energy_bill_gbp": "120000",
        "addressable_share": "0.60",
        "reduction_on_addressable": "0.20",
        "annual_subscription_gbp": "4800",
        "annual_maintenance_gbp": "1200",
        "installation_gbp": "6000",
        "fictional": True,
    }
    body.update(overrides)
    return body


def _vendor(**overrides) -> dict:
    body = {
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
        "fictional": True,
    }
    body.update(overrides)
    return body


def _nine(value: str) -> Decimal:
    return Decimal(value).quantize(Decimal("0.000000001"))


def test_seeded_case_exposes_every_year_one_figure_and_the_monthly_csv(client) -> None:
    project_id = client.post("/api/demo/seed").json()["project_id"]
    detail = client.get(f"/api/projects/{project_id}").json()
    model_artifact = next(item for item in detail["artifacts"] if item["kind"] == "model_results")
    body = json.loads(client.get(model_artifact["download_path"]).content)
    customer = body["customer"]
    vendor = body["vendor"]
    assert Decimal(customer["addressable_annual_bill_gbp"]) == CUSTOMER_ADDRESSABLE
    assert Decimal(customer["gross_annual_saving_gbp"]) == CUSTOMER_GROSS
    assert Decimal(customer["gross_annual_saving_gbp"]) != WRONG_WHOLE_BILL_GROSS
    assert Decimal(customer["recurring_annual_net_saving_gbp"]) == CUSTOMER_RECURRING_NET
    assert Decimal(customer["first_year_net_benefit_gbp"]) == CUSTOMER_FIRST_YEAR_BENEFIT
    assert Decimal(customer["first_year_costs_gbp"]) == CUSTOMER_FIRST_YEAR_COSTS
    assert Decimal(customer["first_year_roi"]) == CUSTOMER_ROI
    assert _nine(customer["simple_payback_months"]) == CUSTOMER_PAYBACK_MONTHS
    assert Decimal(customer["five_year_undiscounted_net_benefit_gbp"]) == CUSTOMER_FIVE_YEAR
    assert vendor["closing_active_sites"] == VENDOR_CLOSING_SITES
    assert vendor["service_site_months"] == VENDOR_SERVICE_MONTHS
    assert Decimal(vendor["closing_mrr_gbp"]) == VENDOR_CLOSING_MRR
    assert Decimal(vendor["closing_arr_gbp"]) == VENDOR_CLOSING_ARR
    assert Decimal(vendor["earned_subscription_revenue_gbp"]) == VENDOR_EARNED_SUBSCRIPTION
    assert Decimal(vendor["subscription_receipts_gbp"]) == VENDOR_SUBSCRIPTION_RECEIPTS
    assert Decimal(vendor["closing_deferred_subscription_revenue_gbp"]) == VENDOR_CLOSING_DEFERRED
    assert Decimal(vendor["installation_revenue_gbp"]) == VENDOR_INSTALLATION
    assert Decimal(vendor["installation_receipts_gbp"]) == VENDOR_INSTALLATION
    assert Decimal(vendor["total_earned_revenue_gbp"]) == VENDOR_TOTAL_EARNED
    assert Decimal(vendor["total_cash_receipts_gbp"]) == VENDOR_TOTAL_RECEIPTS
    assert Decimal(vendor["recurring_direct_cost_gbp"]) == VENDOR_RECURRING_DIRECT_TOTAL
    assert Decimal(vendor["installation_direct_cost_gbp"]) == VENDOR_INSTALLATION_DIRECT
    assert Decimal(vendor["gross_profit_gbp"]) == VENDOR_GROSS_PROFIT
    assert Decimal(vendor["acquisition_expense_gbp"]) == VENDOR_ACQUISITION
    assert Decimal(vendor["fixed_opex_gbp"]) == VENDOR_FIXED_OPEX
    assert Decimal(vendor["operating_result_gbp"]) == VENDOR_OPERATING_RESULT
    assert Decimal(vendor["operating_cash_movement_gbp"]) == VENDOR_CASH_MOVEMENT
    assert Decimal(vendor["closing_cash_gbp"]) == VENDOR_CLOSING_CASH
    assert Decimal(vendor["closing_equity_gbp"]) == VENDOR_CLOSING_EQUITY
    by_name = {item["name"]: item for item in body["scenarios"]}
    for name, expected in (("10%", SCENARIOS[0]), ("20%", SCENARIOS[1]), ("25%", SCENARIOS[2])):
        row = by_name[name]
        assert Decimal(row["gross_annual_saving_gbp"]) == expected["gross"]
        assert Decimal(row["recurring_annual_net_saving_gbp"]) == expected["recurring"]
        assert Decimal(row["first_year_net_benefit_gbp"]) == expected["benefit"]
        assert row["payback_status"] == expected["payback_status"]
        if expected["payback_months"] == CUSTOMER_PAYBACK_MONTHS:
            assert _nine(row["simple_payback_months"]) == expected["payback_months"]
        else:
            assert Decimal(row["simple_payback_months"]) == expected["payback_months"]
    assert len(body["vendor_months"]) == 12
    assert body["vendor_months"][0]["demo_label"] == DEMO_LABEL
    csv_artifact = next(item for item in detail["artifacts"] if item["kind"] == "monthly_csv")
    csv_body = client.get(csv_artifact["download_path"]).content
    assert len(csv_body) > 1
    assert DEMO_LABEL.encode() in csv_body
    assert b"month" in csv_body
    workbook = next(item for item in detail["artifacts"] if item["kind"] == "workbook")
    assert workbook["formula_inspection_status"] == "passed"
    assert workbook["recalculation_status"] == "not_run"


def test_month_thirteen_renewal_and_expiry_come_through_the_api(client) -> None:
    project = client.post("/api/projects", json={"name": "Month 13", "fictional": True}).json()
    renewed = client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": _customer(), "vendor": _vendor(horizon_months=13, renew_expiring=True)},
    )
    assert renewed.status_code == 201
    renewed_model = client.post(f"/api/projects/{project['id']}/finance/calculate", json={}).json()["model"]
    month = renewed_model["vendor_months"][12]
    assert month["active_sites"] == MONTH_13_RENEW_ACTIVE
    assert Decimal(month["subscription_receipts_gbp"]) == MONTH_13_RENEW_RECEIPTS
    assert Decimal(month["subscription_revenue_gbp"]) == MONTH_13_RENEW_EARNED
    assert Decimal(month["deferred_revenue_gbp"]) == MONTH_13_RENEW_DEFERRED
    expired = client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": _customer(), "vendor": _vendor(horizon_months=13, renew_expiring=False)},
    )
    assert expired.status_code == 201
    expired_model = client.post(f"/api/projects/{project['id']}/finance/calculate", json={}).json()["model"]
    month = expired_model["vendor_months"][12]
    assert month["active_sites"] == MONTH_13_EXPIRE_ACTIVE
    assert Decimal(month["subscription_receipts_gbp"]) == MONTH_13_EXPIRE_RECEIPTS
    assert Decimal(month["subscription_revenue_gbp"]) == MONTH_13_EXPIRE_EARNED
    assert Decimal(month["deferred_revenue_gbp"]) == MONTH_13_EXPIRE_DEFERRED


def test_api_rejects_a_percentage_point_and_reports_no_payback(client) -> None:
    project = client.post("/api/projects", json={"name": "Edges"}).json()
    rejected = client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": _customer(addressable_share="20"), "vendor": _vendor()},
    )
    assert rejected.status_code == 422
    zero = client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": _customer(reduction_on_addressable="0"), "vendor": _vendor()},
    )
    assert zero.status_code == 201
    zero_model = client.post(f"/api/projects/{project['id']}/finance/calculate", json={}).json()["model"][
        "customer"
    ]
    assert Decimal(zero_model["gross_annual_saving_gbp"]) == ZERO_SAVINGS_GROSS
    assert Decimal(zero_model["recurring_annual_net_saving_gbp"]) == ZERO_SAVINGS_RECURRING
    assert Decimal(zero_model["first_year_net_benefit_gbp"]) == ZERO_SAVINGS_BENEFIT
    assert zero_model["simple_payback_months"] is None
    assert zero_model["payback_status"] == "no_payback"
    negative = client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": _customer(reduction_on_addressable=str(NEGATIVE_REDUCTION)), "vendor": _vendor()},
    )
    assert negative.status_code == 201
    negative_model = client.post(f"/api/projects/{project['id']}/finance/calculate", json={}).json()["model"][
        "customer"
    ]
    assert Decimal(negative_model["gross_annual_saving_gbp"]) == NEGATIVE_GROSS
    assert Decimal(negative_model["recurring_annual_net_saving_gbp"]) == NEGATIVE_RECURRING
    assert Decimal(negative_model["first_year_net_benefit_gbp"]) == NEGATIVE_BENEFIT
    assert negative_model["payback_status"] == "no_payback"
