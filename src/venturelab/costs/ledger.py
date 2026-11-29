"""Atomic budget reservations.

A positive reservation is refused while paid APIs are disabled or either budget
is zero. Unknown charges stay reserved. They are not recorded as zero.
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.engine import Engine

from venturelab.errors import BudgetRejected, PaidApiDisabled
from venturelab.settings import Settings
from venturelab.util import new_id, utcnow


def reserve(engine: Engine, settings: Settings, amount: Decimal, run_id: str | None = None) -> str:
    if amount < 0:
        raise BudgetRejected("A reservation cannot be negative.")
    if amount > 0 and not settings.paid_api_enabled:
        raise PaidApiDisabled()
    if amount > 0 and (settings.api_run_budget_usd <= 0 or settings.api_month_budget_usd <= 0):
        raise BudgetRejected("Paid budgets are 0, so the reservation was refused.")

    raw = engine.raw_connection()
    try:
        cursor = raw.cursor()
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute(
            "SELECT amount_usd FROM cost_reservations WHERE state IN ('reserved', 'unknown')"
        )
        used = sum((Decimal(row[0]) for row in cursor.fetchall()), Decimal("0"))
        if amount > 0 and used + amount > settings.api_month_budget_usd:
            cursor.execute("ROLLBACK")
            raise BudgetRejected("The month budget would be exceeded.")
        if amount > 0 and amount > settings.api_run_budget_usd:
            cursor.execute("ROLLBACK")
            raise BudgetRejected("The run budget would be exceeded.")
        reservation_id = new_id("cost")
        state = "reconciled" if amount == 0 else "reserved"
        cursor.execute(
            "INSERT INTO cost_reservations "
            "(id, run_id, provider_request_id, amount_usd, state, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (reservation_id, run_id, None, format(amount, "f"), state, utcnow()),
        )
        cursor.execute("COMMIT")
        return reservation_id
    except Exception:
        try:
            raw.rollback()
        except Exception:
            pass
        raise
    finally:
        raw.close()


def mark_unknown(engine: Engine, reservation_id: str) -> None:
    """Keep the reservation after a dispatch that may have been billed."""
    raw = engine.raw_connection()
    try:
        cursor = raw.cursor()
        cursor.execute(
            "UPDATE cost_reservations SET state = 'unknown' WHERE id = ? AND state = 'reserved'",
            (reservation_id,),
        )
        cursor.execute("COMMIT")
    finally:
        raw.close()


def totals(engine: Engine) -> dict[str, str | None]:
    raw = engine.raw_connection()
    try:
        cursor = raw.cursor()
        cursor.execute("SELECT state, amount_usd FROM cost_reservations")
        known = Decimal("0")
        unknown_count = 0
        for state, amount in cursor.fetchall():
            if state == "reconciled":
                known += Decimal(amount)
            elif state == "unknown":
                unknown_count += 1
        return {
            "api_known_usd": format(known, "f"),
            "api_estimated_usd": "0",
            "api_unknown_usd": None,
            "unknown_reservation_count": unknown_count,
        }
    finally:
        raw.close()
