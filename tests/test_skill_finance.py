"""Finance behaviour against the section 16 fixture and its failure cases."""

from decimal import Decimal, localcontext

import pytest

from tests.procedure_support import load_script
from venturelab.skill_tools import execute_skill, skill_input_example


def _finance():
    return skill_input_example("venturelab-finance")


def _thirteen(renewals):
    rows = [{"eligible_starts": 5, "deployment_capacity": 5, "renewals": None} for _ in range(13)]
    rows[12]["renewals"] = renewals
    data = _finance()
    data["sales_months"] = rows
    return data


def test_sixty_site_fixture_and_twelve_site_plan_stay_separate():
    """The section 16 vendor year and the strategy cap are different fictional cases."""
    from venturelab.skill_tools import run_fixture_stage

    previous = {}
    for stage in (
        "intake",
        "scope",
        "technology",
        "market",
        "signals",
        "evidence_review",
        "strategy",
        "finance",
        "funding",
    ):
        previous[stage] = run_fixture_stage(stage, previous)
    vendor = previous["finance"]["vendor_years"][0]["closing"]
    assert vendor["active_sites"] == 60
    assert Decimal(vendor["cash"]) == Decimal("198700")
    plan = previous["finance"]["commercial_forecast"]
    assert plan["plan"]["first_year_starts"] == 12
    assert plan["plan"]["channel"] == previous["strategy"]["provisional_route"] == "direct"
    assert Decimal(plan["months"][-1]["closing"]["cash"]) == Decimal("-89630")
    assert plan["months"][-1]["closing"]["active_sites"] == 12
    funding = previous["funding"]
    assert Decimal(funding["peak_unfunded_need"]) == Decimal("89630")
    assert Decimal(funding["capital_to_maintain_buffer"]) == Decimal("119630")
    toy = execute_skill("venturelab-funding", skill_input_example("venturelab-funding"))
    assert Decimal(toy["capital_to_maintain_buffer"]) == Decimal("9000")
    assert Decimal(toy["peak_unfunded_need"]) == Decimal("0")
    assert Decimal(toy["unverified_committed"]) == Decimal("1000")
    assert Decimal(toy["schedule"][-1]["closing_cash"]) == Decimal("21000")


def test_a_negative_operating_result_is_not_profitable():
    guards = load_script("venturelab-finance", "guards.py")
    output = execute_skill("venturelab-finance", _finance())
    assert (
        guards.may_call_profitable(Decimal(output["vendor_years"][0]["flows"]["operating_result"])) is False
    )
    assert output["workbook_recalculation"] == "not_run"


def test_golden_customer_and_vendor_cases_reconcile_through_the_skill():
    guards = load_script("venturelab-finance", "guards.py")
    output = execute_skill("venturelab-finance", _finance())
    customer = output["customer"]
    assert output["fixture"] is True and output["currency"] == "GBP"
    assert output["workbook_recalculation"] == "not_run"
    assert guards.claim_recalculation(output["workbook_recalculation"], True) == "not_run"
    assert Decimal(customer["addressable_spend"]) == Decimal("72000.00")
    assert Decimal(customer["gross_annual_saving"]) == Decimal("14400.00")
    assert Decimal(customer["recurring_annual_net_saving"]) == Decimal("8400.00")
    assert Decimal(customer["first_year_net_benefit"]) == Decimal("2400.00")
    assert Decimal(customer["first_year_roi"]) == Decimal("0.20")
    assert Decimal(customer["five_year_net_benefit"]) == Decimal("36000.00")
    with localcontext() as ctx:
        ctx.prec = 64
        expected_payback = Decimal(6000) * 12 / Decimal(8400)
    assert Decimal(customer["simple_payback_months"]) == expected_payback
    assert customer["cash_payback_status"] == "achieved" and customer["cash_payback_month"] == 9
    year = output["vendor_years"][0]
    assert Decimal(year["flows"]["operating_result"]) == Decimal("-33300.00")
    assert Decimal(year["flows"]["operating_cash_movement"]) == Decimal("98700")
    assert Decimal(year["flows"]["earned_revenue"]) == Decimal("516000.00")
    assert year["closing"]["active_sites"] == 60
    assert Decimal(year["closing"]["cash"]) == Decimal("198700")
    assert Decimal(year["closing"]["deferred_revenue"]) == Decimal("132000.00")
    assert Decimal(year["closing"]["equity"]) == Decimal("66700.00")
    assert guards.may_call_profitable(Decimal(year["flows"]["operating_result"])) is False
    assert Decimal(output["scenarios"]["downside"]["first_year_net_benefit"]) == Decimal("-4800.00")
    assert Decimal(output["scenarios"]["base"]["first_year_net_benefit"]) == Decimal("2400.00")
    assert Decimal(output["scenarios"]["upside"]["first_year_net_benefit"]) == Decimal("6000.00")
    assert guards.scenario_values_differ(output["scenarios"], "first_year_net_benefit") is True


def test_month_13_renewal_and_expiry_follow_the_cohort_rule():
    renewed = execute_skill("venturelab-finance", _thirteen(None))["vendor_months"][12]
    assert renewed["closing"]["active_sites"] == 65
    assert Decimal(renewed["flows"]["subscription_receipts"]) == Decimal("48000")
    assert Decimal(renewed["flows"]["subscription_revenue"]) == Decimal("26000.00")
    assert Decimal(renewed["closing"]["deferred_revenue"]) == Decimal("154000.00")
    expired = execute_skill("venturelab-finance", _thirteen(0))["vendor_months"][12]
    assert expired["closing"]["active_sites"] == 60
    assert expired["flows"]["expired_sites"] == 5 and expired["flows"]["renewed_sites"] == 0
    assert Decimal(expired["flows"]["subscription_receipts"]) == Decimal("24000")
    assert Decimal(expired["flows"]["subscription_revenue"]) == Decimal("24000.00")
    assert Decimal(expired["closing"]["deferred_revenue"]) == Decimal("132000.00")


def test_whole_bill_zero_saving_prepay_and_label_only_scenarios():
    guards = load_script("venturelab-finance", "guards.py")
    whole = _finance()
    whole["customer"]["addressable_share"] = "1"
    benefit = execute_skill("venturelab-finance", whole)["customer"]["first_year_net_benefit"]
    assert Decimal(benefit) != Decimal("2400.00")

    zero = _finance()
    zero["customer"]["cost_reduction"] = "0"
    customer = execute_skill("venturelab-finance", zero)["customer"]
    assert Decimal(customer["recurring_annual_net_saving"]) == Decimal("-6000.00")
    assert customer["simple_payback_months"] is None
    assert (
        guards.payback_label(customer["cash_payback_status"], customer["simple_payback_months"])
        == "no_payback"
    )

    prepaid = _finance()
    prepaid["prepaid_subscription"] = True
    customer = execute_skill("venturelab-finance", prepaid)["customer"]
    assert customer["simple_payback_months"] is None
    assert customer["cash_payback_status"] == "achieved" and customer["cash_payback_month"] == 10
    assert Decimal(customer["first_year_net_benefit"]) == Decimal("2400.00")

    labelled = _finance()
    labelled["reduction_scenarios"] = {"downside": "0.20", "base": "0.20"}
    scenarios = execute_skill("venturelab-finance", labelled)["scenarios"]
    assert guards.scenario_values_differ(scenarios, "first_year_net_benefit") is False


def test_invalid_fractions_and_over_renewal_fail_instead_of_inventing_numbers():
    guards = load_script("venturelab-finance", "guards.py")
    with pytest.raises(ValueError):
        guards.payback_label("no_payback", "8.57")
    percent = _finance()
    percent["customer"]["cost_reduction"] = "20"
    with pytest.raises(ValueError):
        execute_skill("venturelab-finance", percent)
    missing = _finance()
    del missing["customer"]["addressable_share"]
    with pytest.raises(ValueError):
        execute_skill("venturelab-finance", missing)
    negative = _finance()
    negative["customer"]["annual_energy_bill"] = "-1"
    with pytest.raises(ValueError):
        execute_skill("venturelab-finance", negative)
    overrun = _thirteen(0)
    overrun["sales_months"][0]["renewals"] = 5
    with pytest.raises(ValueError):
        execute_skill("venturelab-finance", overrun)
