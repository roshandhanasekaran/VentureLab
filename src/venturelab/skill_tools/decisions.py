"""Deterministic finance, funding, review, publication and teaching exercises."""

from dataclasses import asdict
from decimal import Decimal
from typing import Literal

from pydantic import Field

from venturelab.contracts.base import Amount, DecimalString, Id, StrictModel, Text
from venturelab.finance import (
    CustomerInputs,
    SalesMonth,
    VendorInputs,
    customer_scenarios,
    customer_value,
    vendor_forecast,
)

from .research import Exercise


class CommercialPlan(StrictModel):
    segment: Text
    channel: Text
    first_year_starts: int = Field(ge=0, le=10**8)
    sale_months: int = Field(ge=1, le=120)

    def schedule(self, months: int) -> list[SalesMonth]:
        """Spread one forecast pipeline over eligible months of the first year.

        Renew every accepted site at term. No new starts are assumed for a
        subsequent sales cycle when no second pipeline has been supplied.
        """
        window = max(0, 13 - self.sale_months)
        schedule = []
        for m in range(1, months + 1):
            elapsed = m - self.sale_months + 1
            starts = 0
            if 1 <= elapsed <= window:
                starts = (
                    self.first_year_starts * elapsed // window
                    - self.first_year_starts * (elapsed - 1) // window
                )
            schedule.append(SalesMonth(starts, starts))
        return schedule


class Finance(Exercise):
    assumptions_version: Id
    currency: Literal["GBP", "USD", "EUR"] = "GBP"
    customer: dict[str, str]
    vendor: dict[str, str | int]
    sales_months: list[dict[str, int | None]] = Field(min_length=1, max_length=600)
    prepaid_subscription: bool = False
    reduction_scenarios: dict[Id, Amount] = Field(default_factory=dict, max_length=12)
    commercial_plan: CommercialPlan | None = None

    def evaluate(self):
        try:
            customer = CustomerInputs(**self.customer)
            result = customer_value(customer, prepaid_subscription=self.prepaid_subscription)
            scenarios = customer_scenarios(
                customer, self.reduction_scenarios, prepaid_subscription=self.prepaid_subscription
            )
            terms = VendorInputs(**self.vendor)
            vendor = vendor_forecast(terms, [SalesMonth(**item) for item in self.sales_months])
        except TypeError as exc:
            raise ValueError(f"Invalid financial input fields: {exc}") from exc
        periods = []
        for p in vendor.years:
            years = asdict(p)
            years["flows"].update(
                {
                    "operating_result": p.flows.operating_result,
                    "operating_cash_movement": p.flows.operating_cash_movement,
                    "earned_revenue": p.flows.earned_revenue,
                }
            )
            periods.append(years)
        output = {
            "assumptions_version": self.assumptions_version,
            "currency": self.currency,
            "customer": asdict(result),
            "vendor_years": periods,
            "cash_shortfall": vendor.peak_funding_shortfall,
            "scenarios": {name: asdict(value) for name, value in scenarios.items()},
            "vendor_months": [asdict(p) for p in vendor.months],
            "workbook_recalculation": "not_run",
        }
        if self.commercial_plan is not None:
            commercial = vendor_forecast(terms, self.commercial_plan.schedule(len(self.sales_months)))
            output["commercial_forecast"] = {
                "plan": self.commercial_plan.model_dump(),
                "months": [asdict(p) for p in commercial.months],
                "cash_shortfall": commercial.peak_funding_shortfall,
                "basis": "One qualified pipeline allocated across the remainder of year one. Existing clients renew annually.",
            }
        return output


class Milestone(StrictModel):
    month: int = Field(ge=1, le=600)
    objective: Text
    cost: Amount
    committed_receipts: Amount = Decimal(0)
    scenario_receipts: Amount = Decimal(0)


class Programme(StrictModel):
    name: Text
    status: Text
    amount: Text | None = None
    evidence_id: Text | None = None
    access_status: Text | None = None
    project_id: Text | None = None
    version: Text | None = None
    received_on: Text | None = None


class Funding(Exercise):
    currency: Id
    opening_cash: Amount
    minimum_buffer: Amount = Decimal(0)
    milestones: list[Milestone]
    programmes: list[Programme] = Field(default_factory=list)

    def evaluate(self):
        from venturelab.skill_tools.gates import evidenced_receipt_total

        evidenced = evidenced_receipt_total([programme.model_dump() for programme in self.programmes])
        remaining = evidenced
        unverified_total = Decimal(0)
        by_month = {}
        for milestone in self.milestones:
            backed = min(milestone.committed_receipts, remaining)
            remaining -= backed
            unverified = milestone.committed_receipts - backed
            unverified_total += unverified
            entry = by_month.setdefault(
                milestone.month,
                {
                    "milestones": [],
                    "uses": Decimal(0),
                    "receipts": Decimal(0),
                    "unverified_committed": Decimal(0),
                },
            )
            entry["uses"] += milestone.cost
            entry["receipts"] += backed + milestone.scenario_receipts
            entry["unverified_committed"] += unverified
            entry["milestones"].append(milestone.objective)
        cash, lowest, rows = self.opening_cash, self.opening_cash, []
        for month in sorted(by_month):
            entry = by_month[month]
            cash += entry["receipts"] - entry["uses"]
            lowest = min(lowest, cash)
            rows.append({"month": month, **entry, "closing_cash": cash})
        if any(milestone.scenario_receipts for milestone in self.milestones):
            basis = "scenario"
        elif unverified_total:
            basis = "unverified"
        else:
            basis = "committed"
        return {
            "currency": self.currency,
            "schedule": rows,
            "peak_unfunded_need": max(0, -lowest),
            "minimum_buffer": self.minimum_buffer,
            "capital_to_maintain_buffer": max(0, self.minimum_buffer - lowest),
            "unverified_committed": unverified_total,
            "receipt_basis": basis,
            "timing": "Month-end cash balances.",
        }


class NumericCheck(StrictModel):
    label: Text
    actual: DecimalString
    expected: DecimalString
    tolerance: Amount = Decimal(0)
    unit: Text


class CitedAssertion(StrictModel):
    assertion: Text
    provenance: Literal["observed", "calculated", "assumed", "inferred"]
    locator: Text | None = None
    calculation_check: Text | None = None


class Review(Exercise):
    target_version: Id
    checks: list[NumericCheck]
    assertions: list[CitedAssertion]

    def evaluate(self):
        findings = []
        for c in self.checks:
            if abs(c.actual - c.expected) > c.tolerance:
                findings.append(
                    {"severity": "critical", "reason": "numeric mismatch", "check": c.model_dump(mode="json")}
                )
        for a in self.assertions:
            if a.provenance in ("observed", "inferred"):
                reason = (
                    "Claim has a locator and requires trusted passage adjudication"
                    if a.locator
                    else "claim missing citation"
                )
                findings.append(
                    {
                        "severity": "critical",
                        "reason": reason,
                        "assertion": a.assertion,
                    }
                )
            elif a.provenance == "calculated" and not any(
                c.label == a.calculation_check for c in self.checks
            ):
                findings.append(
                    {
                        "severity": "critical",
                        "reason": "calculated assertion missing a linked check",
                        "assertion": a.assertion,
                    }
                )
        if not self.checks and not self.assertions:
            findings.append({"severity": "critical", "reason": "no checks or assertions supplied"})
        return {
            "target_version": self.target_version,
            "checks": [c.model_dump(mode="json") for c in self.checks],
            "findings": findings,
            "decision": "repair" if findings else "accept",
            "review_scope": "Numeric comparisons and explicit assumptions. Factual assertions require a trusted review of the cited passage.",
        }


class Figure(StrictModel):
    metric_id: Id
    name: Text
    value: DecimalString
    unit: Text
    model_version: Id


_OPERATING_CLAIMS = ("operating profit", "operating surplus", "in the black")
_GROSS_CLAIMS = ("gross profit", "gross surplus")
_DENIALS = (
    "not an operating profit",
    "not operating profit",
    "no operating profit",
    "not profit",
    "not a profit",
    "no profit",
    "is not profit",
)


def profit_claim_kind(text: str) -> str:
    """Classify profit wording as operating, gross, ambiguous, or none.

    A denial is none. Bare profit or surplus, or both a gross and an operating
    claim in one caption, is ambiguous and goes to review. An earlier loss in
    the same caption does not cancel an operating-profit claim.
    """
    lowered = " ".join(text.lower().split())
    if any(denial in lowered for denial in _DENIALS):
        return "none"
    operating = any(phrase in lowered for phrase in _OPERATING_CLAIMS)
    gross = any(phrase in lowered for phrase in _GROSS_CLAIMS)
    stripped = lowered
    for phrase in (*_OPERATING_CLAIMS, *_GROSS_CLAIMS):
        stripped = stripped.replace(phrase, " ")
    bare = "profit" in stripped or "surplus" in stripped
    if (operating and gross) or (operating and bare) or (gross and bare) or bare:
        return "ambiguous"
    if operating:
        return "operating"
    if gross:
        return "gross"
    return "none"


def negative_result_called_profit(operating_result: Decimal | None, texts: list[str]) -> bool:
    """Block only an operating-profit claim against a negative operating result.

    Gross profit beside an operating loss is a different metric and is not
    blocked here. Ambiguous wording is left for the gate to send to review.
    """
    if operating_result is None or operating_result >= 0:
        return False
    return any(profit_claim_kind(text) == "operating" for text in texts)


class Publish(Exercise):
    title: Text
    model_version: Id
    figures: list[Figure]
    model_metrics: dict[Id, DecimalString]
    model_units: dict[Id, Text] = Field(default_factory=dict)
    critical_findings: list[Text]
    limitations: list[Text]
    recommendation: Text
    operating_result: DecimalString | None = None

    def evaluate(self):
        mismatches = [f.name for f in self.figures if f.model_version != self.model_version]
        blocks = self.critical_findings + [f"Model version mismatch in {m}" for m in mismatches]
        wording = [self.recommendation, *self.limitations, *(figure.name for figure in self.figures)]
        if negative_result_called_profit(self.operating_result, wording):
            blocks.append("Negative operating result described as profit")
        unverified_units = set()
        mismatched_units = set()
        for figure in self.figures:
            if self.model_metrics.get(figure.metric_id) != figure.value:
                blocks.append(f"Figure differs from the supplied model metric {figure.metric_id}")
            model_unit = self.model_units.get(figure.metric_id)
            if model_unit is None:
                unverified_units.add(figure.metric_id)
                if "model_units" in self.model_fields_set:
                    blocks.append(f"Missing model unit for {figure.metric_id}")
            elif model_unit != figure.unit:
                mismatched_units.add(figure.metric_id)
                blocks.append(
                    f"{figure.metric_id} has model unit {model_unit!r} and figure unit {figure.unit!r}"
                )
        unit_check = {
            "status": "mismatch" if mismatched_units else "unverified" if unverified_units else "verified",
            "unverified_metric_ids": sorted(unverified_units),
            "mismatched_metric_ids": sorted(mismatched_units),
        }
        packet = (
            None
            if blocks
            else {
                "title": self.title,
                "model_version": self.model_version,
                "figures": [f.model_dump(mode="json") for f in self.figures],
                "unit_check": unit_check,
                "limitations": self.limitations,
                "recommendation": self.recommendation,
                "operating_result": self.operating_result,
            }
        )
        return {
            "operating_result": self.operating_result,
            "status": "blocked" if blocks else "draft",
            "unit_check": unit_check,
            "blocking_issues": blocks,
            "decision_packet": packet,
        }


class Learning(Exercise):
    concept: Literal["roi", "prepaid_service"] = "roi"
    annual_cost: Amount | None = None
    annual_benefit: Amount | None = None
    prepaid_contracts: int | None = Field(default=None, ge=0, le=10**9)
    annual_fee: Amount | None = None
    explanation: Text | None = None

    def evaluate(self):
        if self.concept == "prepaid_service":
            if self.prepaid_contracts is None or self.annual_fee is None:
                raise ValueError("Provide prepaid_contracts and annual_fee for the prepayment exercise")
            terms = VendorInputs(self.annual_fee, 0, 0, 0, 0, 0, 0)
            p = vendor_forecast(terms, [SalesMonth(self.prepaid_contracts, self.prepaid_contracts)]).months[0]
            lesson = {
                "concept": "Prepaid service",
                "method": "Collect twelve months at acceptance and earn service as provided.",
                "first_month_cash_receipts": p.flows.subscription_receipts,
                "first_month_service_revenue": p.flows.subscription_revenue,
                "closing_deferred": p.closing.deferred_revenue,
                "question": "How would collecting monthly change cash, service revenue and deferred revenue?",
            }
        else:
            cost, benefit = self.annual_cost, self.annual_benefit
            if cost is None or benefit is None:
                raise ValueError("Provide annual_cost and annual_benefit for the ROI exercise")
            lesson = {
                "concept": "First-year ROI",
                "method": "(benefit minus cost) divided by cost",
                "annual_cost": cost,
                "annual_benefit": benefit,
                "roi_fraction": (benefit - cost) / cost if cost else None,
                "question": "Which cost belongs in the denominator, and what assumption would reverse your recommendation?",
            }
        return {
            **lesson,
            "learner_explanation": self.explanation,
            "progress": "awaiting_review" if self.explanation else "awaiting_explanation",
        }
