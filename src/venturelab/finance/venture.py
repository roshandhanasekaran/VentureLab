"""Venture operating model at monthly frequency.

Cash collected in advance is not the same as revenue earned. The year-one
fixture is a case where cash rises while the operating result is a loss.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, ConfigDict

from venturelab.contracts.finance import VendorAssumptions
from venturelab.errors import AccountingError

CENT = Decimal("0.01")


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


class VentureMonth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: int
    new_sites: int
    renewed_sites: int
    expired_sites: int
    closing_active_sites: int
    subscription_receipts_gbp: Decimal
    earned_subscription_revenue_gbp: Decimal
    closing_deferred_gbp: Decimal
    installation_revenue_gbp: Decimal
    recurring_direct_cost_gbp: Decimal
    installation_direct_cost_gbp: Decimal
    acquisition_expense_gbp: Decimal
    fixed_opex_gbp: Decimal
    closing_cash_gbp: Decimal
    closing_equity_gbp: Decimal


class VentureResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    closing_active_sites: int
    service_site_months: int
    closing_mrr_gbp: Decimal
    closing_arr_run_rate_gbp: Decimal
    earned_subscription_revenue_gbp: Decimal
    subscription_receipts_gbp: Decimal
    closing_deferred_subscription_revenue_gbp: Decimal
    installation_revenue_gbp: Decimal
    installation_receipts_gbp: Decimal
    total_earned_revenue_gbp: Decimal
    total_cash_receipts_gbp: Decimal
    recurring_direct_cost_gbp: Decimal
    installation_direct_cost_gbp: Decimal
    gross_profit_gbp: Decimal
    acquisition_expense_gbp: Decimal
    fixed_operating_expenses_gbp: Decimal
    operating_result_gbp: Decimal
    operating_cash_movement_gbp: Decimal
    opening_cash_gbp: Decimal
    closing_cash_gbp: Decimal
    opening_equity_gbp: Decimal
    closing_equity_gbp: Decimal
    currency: str
    fictional_inputs: bool
    cash_increased_while_loss: bool
    months: list[VentureMonth]


def calculate_venture(assumptions: VendorAssumptions) -> VentureResult:
    """Simulate cohorts. Each new or renewing site prepays for ``term_months``.

    Service revenue is recognised monthly. A cohort leaves at the start of the
    month in which its prepaid term has ended, before that month's service.
    Renewals prepay again. New installations are not charged on a renewal.
    """
    cohorts: list[tuple[int, int]] = []
    deferred = Decimal("0")
    cash = assumptions.opening_cash_gbp
    equity = assumptions.opening_cash_gbp
    service_months = 0
    sub_receipts = Decimal("0")
    earned_sub = Decimal("0")
    inst_revenue = Decimal("0")
    rec_cost = Decimal("0")
    inst_cost = Decimal("0")
    cac_total = Decimal("0")
    opex_total = Decimal("0")
    months: list[VentureMonth] = []

    for month in range(1, assumptions.horizon_months + 1):
        expired = [
            (start, sites) for start, sites in cohorts if month - start >= assumptions.term_months
        ]
        cohorts = [
            (start, sites) for start, sites in cohorts if month - start < assumptions.term_months
        ]
        expired_sites = sum(sites for _, sites in expired)
        renewed = expired_sites if assumptions.renew_expiring else 0
        new_sites = assumptions.new_sites_per_month
        starters = new_sites + renewed
        if starters:
            cohorts.append((month, starters))
            prepay = Decimal(starters) * assumptions.prepaid_subscription_gbp
            deferred += prepay
            cash += prepay
            sub_receipts += prepay

        active = sum(sites for _, sites in cohorts)
        service_months += active
        earned = Decimal(active) * assumptions.monthly_earn_gbp
        if earned > deferred:
            raise AccountingError(
                "Earned subscription would exceed deferred revenue. "
                "Service was not recognised beyond the prepaid term."
            )
        deferred -= earned
        earned_sub += earned

        month_inst_rev = Decimal(new_sites) * assumptions.installation_fee_gbp
        month_inst_cost = Decimal(new_sites) * assumptions.installation_direct_cost_gbp
        month_rec = Decimal(active) * assumptions.recurring_direct_cost_gbp
        month_cac = Decimal(new_sites) * assumptions.cac_per_new_site_gbp
        month_opex = assumptions.fixed_opex_per_month_gbp

        inst_revenue += month_inst_rev
        inst_cost += month_inst_cost
        rec_cost += month_rec
        cac_total += month_cac
        opex_total += month_opex

        cash += month_inst_rev
        cash -= month_inst_cost + month_rec + month_cac + month_opex
        equity += earned + month_inst_rev - month_inst_cost - month_rec - month_cac - month_opex

        if deferred < 0:
            raise AccountingError("Deferred subscription revenue became negative.")

        months.append(
            VentureMonth(
                month=month,
                new_sites=new_sites,
                renewed_sites=renewed,
                expired_sites=expired_sites,
                closing_active_sites=active,
                subscription_receipts_gbp=_money(
                    Decimal(starters) * assumptions.prepaid_subscription_gbp
                ),
                earned_subscription_revenue_gbp=_money(earned),
                closing_deferred_gbp=_money(deferred),
                installation_revenue_gbp=_money(month_inst_rev),
                recurring_direct_cost_gbp=_money(month_rec),
                installation_direct_cost_gbp=_money(month_inst_cost),
                acquisition_expense_gbp=_money(month_cac),
                fixed_opex_gbp=_money(month_opex),
                closing_cash_gbp=_money(cash),
                closing_equity_gbp=_money(equity),
            )
        )

    closing_active = months[-1].closing_active_sites if months else 0
    closing_mrr = _money(Decimal(closing_active) * assumptions.monthly_earn_gbp)
    total_earned = _money(earned_sub + inst_revenue)
    direct = rec_cost + inst_cost
    gross_profit = _money(total_earned - direct)
    operating = _money(gross_profit - cac_total - opex_total)
    closing_cash = _money(cash)
    opening = _money(assumptions.opening_cash_gbp)
    movement = _money(closing_cash - opening)
    return VentureResult(
        closing_active_sites=closing_active,
        service_site_months=service_months,
        closing_mrr_gbp=closing_mrr,
        closing_arr_run_rate_gbp=_money(closing_mrr * Decimal(12)),
        earned_subscription_revenue_gbp=_money(earned_sub),
        subscription_receipts_gbp=_money(sub_receipts),
        closing_deferred_subscription_revenue_gbp=_money(deferred),
        installation_revenue_gbp=_money(inst_revenue),
        installation_receipts_gbp=_money(inst_revenue),
        total_earned_revenue_gbp=total_earned,
        total_cash_receipts_gbp=_money(sub_receipts + inst_revenue),
        recurring_direct_cost_gbp=_money(rec_cost),
        installation_direct_cost_gbp=_money(inst_cost),
        gross_profit_gbp=gross_profit,
        acquisition_expense_gbp=_money(cac_total),
        fixed_operating_expenses_gbp=_money(opex_total),
        operating_result_gbp=operating,
        operating_cash_movement_gbp=movement,
        opening_cash_gbp=opening,
        closing_cash_gbp=closing_cash,
        opening_equity_gbp=opening,
        closing_equity_gbp=_money(equity),
        currency=assumptions.currency,
        fictional_inputs=assumptions.fictional,
        cash_increased_while_loss=movement > 0 and operating < 0,
        months=months,
    )
