"""Workbook formulas store results and fail when a required sheet has none."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook, load_workbook

from tests.fixtures.golden_expectations import CUSTOMER_GROSS
from venturelab.artifacts.render import inspect_workbook_formulas, write_workbook


def _customer() -> dict:
    return {
        "total_energy_bill_gbp": "120000",
        "addressable_share": "0.60",
        "reduction_on_addressable": "0.20",
        "annual_subscription_gbp": "4800",
        "annual_maintenance_gbp": "1200",
        "installation_gbp": "6000",
    }


def _vendor() -> dict:
    return {
        "new_sites_per_month": 5,
        "prepaid_subscription_gbp": "4800",
        "monthly_earn_gbp": "400",
        "installation_fee_gbp": "6000",
        "installation_direct_cost_gbp": "4500",
        "recurring_direct_cost_gbp": "70",
        "cac_per_new_site_gbp": "1800",
        "fixed_opex_per_month_gbp": "12000",
        "opening_cash_gbp": "100000",
    }


def test_workbook_caches_formula_results_and_points_checks_at_customer_value(tmp_path: Path) -> None:
    path = tmp_path / "model.xlsx"
    assert write_workbook(path, _customer(), _vendor(), True) == "passed"
    formulas = load_workbook(path, data_only=False)
    assert formulas["Checks"]["A4"].value == '=IF(\'Customer Value\'!B4<=0,"no_payback","check")'
    assert formulas["Customer Value"]["B3"].value == "=ROUND(B2*Inputs!B5,2)"
    assert formulas["Sales"]["B5"].value.startswith("=")
    cached = load_workbook(path, data_only=True)
    assert cached["Customer Value"]["B3"].value == float(CUSTOMER_GROSS)
    assert cached["Checks"]["A4"].value == "check"
    assert cached["Sales"]["B5"].value not in (None, 0)


def test_workbook_rows_follow_a_24_month_vendor_forecast(tmp_path: Path) -> None:
    from venturelab.finance.presentation import vendor_forecast_for

    path = tmp_path / "horizon.xlsx"
    vendor = {**_vendor(), "horizon_months": 24, "renew_expiring": True}
    assert write_workbook(path, _customer(), vendor, True) == "passed"
    forecast = vendor_forecast_for(vendor)
    assert len(forecast.months) == 24
    formulas = load_workbook(path, data_only=False)
    assert formulas["Sales"]["A17"].value == "=A16+1"
    cached = load_workbook(path, data_only=True)
    assert cached["Sales"]["A17"].value == 13
    assert cached["Sales"]["D17"].value == forecast.months[12].closing.active_sites
    assert cached["Dashboard"]["B4"].value == float(forecast.months[-1].closing.cash)


def test_perturbing_an_input_leaves_the_dependent_formula(tmp_path: Path) -> None:
    path = tmp_path / "model.xlsx"
    write_workbook(path, _customer(), _vendor(), True)
    book = load_workbook(path)
    book["Inputs"]["B5"] = Decimal("0.10")
    book.save(path)
    again = load_workbook(path)
    assert again["Customer Value"]["B3"].value == "=ROUND(B2*Inputs!B5,2)"
    assert "14400" not in again["Customer Value"]["B3"].value


def test_inspection_fails_when_one_expected_cell_is_not_a_formula(tmp_path: Path) -> None:
    path = tmp_path / "model.xlsx"
    write_workbook(path, _customer(), _vendor(), True)
    book = load_workbook(path)
    book["Sales"]["B5"] = 5
    book.save(path)
    assert inspect_workbook_formulas(path) == "failed"


def test_formula_inspection_fails_when_a_required_sheet_has_no_formula(tmp_path: Path) -> None:
    path = tmp_path / "empty.xlsx"
    book = Workbook()
    names = (
        "Read Me",
        "Inputs",
        "Sources",
        "Customer Value",
        "Sales",
        "Revenue",
        "Costs",
        "Cash Flow",
        "Scenarios",
        "Dashboard",
        "Checks",
    )
    first = book.active
    first.title = names[0]
    for name in names[1:]:
        book.create_sheet(name)
    book["Customer Value"]["B2"] = "=Inputs!B3*Inputs!B4"
    book["Customer Value"]["B3"] = "=B2*Inputs!B5"
    book["Checks"]["A4"] = "='Customer Value'!B4"
    book.save(path)
    assert inspect_workbook_formulas(path) == "failed"
