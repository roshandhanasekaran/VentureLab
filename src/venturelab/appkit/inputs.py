"""Dashboard form inputs. These are not Astra's wire contracts.

Percentages are decimal fractions. 20 is rejected; 0.20 is twenty percent.
Money is decimal GBP. Floats are rejected so binary rounding cannot enter
the golden fixtures.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, localcontext
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from venturelab.errors import AppError, FractionOutOfRange, MissingInput
from venturelab.finance._units import FINANCE_CONTEXT, allocation, amount


def _as_decimal(value: Any) -> Decimal:
    if value is None:
        raise MissingInput("value")
    if isinstance(value, float):
        raise ValueError("Use a decimal string or Decimal, not a float.")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Expected a decimal number.") from exc
    if not result.is_finite():
        raise ValueError("Expected a finite decimal number.")
    return result


def _fraction(name: str, value: Any) -> Decimal:
    if value is None:
        raise MissingInput(name)
    number = _as_decimal(value)
    if number < 0 or number > 1:
        raise FractionOutOfRange(name, number)
    return amount(number, name, fraction=True)


class CustomerAssumptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_energy_bill_gbp: Decimal
    addressable_share: Decimal
    reduction_on_addressable: Decimal
    annual_subscription_gbp: Decimal
    annual_maintenance_gbp: Decimal
    installation_gbp: Decimal
    currency: Literal["GBP"] = "GBP"
    fictional: bool = True

    @field_validator(
        "total_energy_bill_gbp",
        "annual_subscription_gbp",
        "annual_maintenance_gbp",
        "installation_gbp",
        mode="before",
    )
    @classmethod
    def _money(cls, value: Any, info) -> Decimal:
        return amount(_as_decimal(value), info.field_name)

    @field_validator("addressable_share", "reduction_on_addressable", mode="before")
    @classmethod
    def _shares(cls, value: Any, info) -> Decimal:
        return _fraction(info.field_name, value)


class VendorAssumptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_sites_per_month: int = Field(ge=0, le=10**9, strict=True)
    horizon_months: int = Field(default=12, ge=1, le=120)
    prepaid_subscription_gbp: Decimal
    monthly_earn_gbp: Decimal | None = Field(
        default=None,
        description="Optional first month of recognition per site. Derived from annual prepaid fee.",
    )
    installation_fee_gbp: Decimal
    installation_direct_cost_gbp: Decimal
    recurring_direct_cost_gbp: Decimal
    cac_per_new_site_gbp: Decimal
    fixed_opex_per_month_gbp: Decimal
    opening_cash_gbp: Decimal
    renew_expiring: bool = False
    term_months: Literal[12] = 12
    currency: Literal["GBP"] = "GBP"
    fictional: bool = True

    @field_validator(
        "prepaid_subscription_gbp",
        "installation_fee_gbp",
        "installation_direct_cost_gbp",
        "recurring_direct_cost_gbp",
        "cac_per_new_site_gbp",
        "fixed_opex_per_month_gbp",
        "opening_cash_gbp",
        mode="before",
    )
    @classmethod
    def _money(cls, value: Any, info) -> Decimal:
        return amount(_as_decimal(value), info.field_name)

    @field_validator("monthly_earn_gbp", mode="before")
    @classmethod
    def _optional_monthly(cls, value: Any) -> Decimal | None:
        return None if value is None else amount(_as_decimal(value), "monthly_earn_gbp")

    @model_validator(mode="after")
    def _check_monthly_recognition(self) -> Self:
        with localcontext(FINANCE_CONTEXT):
            first_month = allocation(self.prepaid_subscription_gbp, 1)
        if self.monthly_earn_gbp is not None and self.monthly_earn_gbp != first_month:
            raise ValueError(
                f"monthly_earn_gbp must equal the annual fee divided by 12, rounded to £{first_month:.2f}."
            )
        self.monthly_earn_gbp = first_month
        return self


def validated_finance_assumptions(
    customer: dict, vendor: dict
) -> tuple[CustomerAssumptions, VendorAssumptions]:
    """Reject unsupported inputs before using saved assumptions or writing a new version."""
    try:
        return CustomerAssumptions.model_validate(customer), VendorAssumptions.model_validate(vendor)
    except ValidationError as exc:
        error = exc.errors(include_input=False, include_url=False)[0]
        field = ".".join(map(str, error["loc"])) or "vendor"
        raise AppError(
            "invalid_finance_assumptions",
            f"{field}: {error['msg']}. Save a corrected assumption version to calculate.",
            422,
            resource=field,
        ) from exc
