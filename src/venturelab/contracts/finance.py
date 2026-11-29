"""PROVISIONAL finance input contracts. Codex Astra owns schema design. See VL-001.

Percentages are decimal fractions. 20 is rejected; 0.20 is twenty percent.
Money is decimal GBP in this first model. Floats are rejected so binary
rounding cannot enter the golden fixtures.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from venturelab.errors import FractionOutOfRange, MissingInput


def _as_decimal(value: Any) -> Decimal:
    if value is None:
        raise MissingInput("value")
    if isinstance(value, float):
        raise ValueError("Use a decimal string or Decimal, not a float.")
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _fraction(name: str, value: Any) -> Decimal:
    if value is None:
        raise MissingInput(name)
    number = _as_decimal(value)
    if number < 0 or number > 1:
        raise FractionOutOfRange(name, number)
    return number


class CustomerAssumptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_energy_bill_gbp: Decimal
    addressable_share: Decimal
    reduction_on_addressable: Decimal
    annual_subscription_gbp: Decimal
    annual_maintenance_gbp: Decimal
    installation_gbp: Decimal
    currency: str = "GBP"
    fictional: bool = True

    @field_validator(
        "total_energy_bill_gbp",
        "annual_subscription_gbp",
        "annual_maintenance_gbp",
        "installation_gbp",
        mode="before",
    )
    @classmethod
    def _money(cls, value: Any) -> Decimal:
        return _as_decimal(value)

    @field_validator("addressable_share", "reduction_on_addressable", mode="before")
    @classmethod
    def _shares(cls, value: Any, info) -> Decimal:
        return _fraction(info.field_name, value)


class VendorAssumptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_sites_per_month: int = Field(ge=0)
    horizon_months: int = Field(default=12, ge=1, le=120)
    prepaid_subscription_gbp: Decimal
    monthly_earn_gbp: Decimal
    installation_fee_gbp: Decimal
    installation_direct_cost_gbp: Decimal
    recurring_direct_cost_gbp: Decimal
    cac_per_new_site_gbp: Decimal
    fixed_opex_per_month_gbp: Decimal
    opening_cash_gbp: Decimal
    renew_expiring: bool = False
    term_months: int = Field(default=12, ge=1)
    currency: str = "GBP"
    fictional: bool = True

    @field_validator(
        "prepaid_subscription_gbp",
        "monthly_earn_gbp",
        "installation_fee_gbp",
        "installation_direct_cost_gbp",
        "recurring_direct_cost_gbp",
        "cac_per_new_site_gbp",
        "fixed_opex_per_month_gbp",
        "opening_cash_gbp",
        mode="before",
    )
    @classmethod
    def _money(cls, value: Any) -> Decimal:
        return _as_decimal(value)
