"""Switches, the pinned model, and the default spending caps.

The API key is not a field of these settings. Callers read ``TYPESAFE_API_KEY``
from the environment at the moment of a live call.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

PINNED_MODEL = "jev-1.14.0"
PRICE_USD_PER_MILLION_INPUT_TOKENS = Decimal("0.042")
TICKS_PER_INPUT_TOKEN = 420
YES_AT = 0.70
NO_AT = 0.30
CHOICE_MIN_TOP = 0.80
DEFAULT_RUN_BUDGET_USD = Decimal("0.25")
DEFAULT_MONTH_BUDGET_USD = Decimal("5")
PUBLISH_BATCH = 25

_OFF = {"", "off", "false", "0", "no"}


def _text(env: Mapping[str, str], name: str) -> str:
    return env.get(name, "").strip()


def _usd(env: Mapping[str, str], name: str, default: Decimal) -> Decimal:
    raw = _text(env, name)
    if raw == "":
        return default
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw):
        raise ValueError(f"{name} must be a nonnegative decimal")
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"{name} must be a nonnegative decimal") from exc
    if not value.is_finite() or value < 0:
        raise ValueError(f"{name} must be a nonnegative decimal")
    return value


def _number(env: Mapping[str, str], name: str, default: float) -> float:
    raw = _text(env, name)
    if raw == "":
        return default
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw):
        raise ValueError(f"{name} must be a positive number")
    value = float(raw)
    if not 0 < value <= 120:
        raise ValueError(f"{name} must be between 0 and 120 seconds")
    return value


def _count(env: Mapping[str, str], name: str, default: int, *, upper: int) -> int:
    raw = _text(env, name)
    if raw == "":
        return default
    if not re.fullmatch(r"[0-9]+", raw):
        raise ValueError(f"{name} must be a positive integer")
    value = int(raw)
    if not 1 <= value <= upper:
        raise ValueError(f"{name} must be from 1 to {upper}")
    return value


@dataclass(frozen=True)
class JudgmentSettings:
    """Process settings for one judgments client. The API key is not stored here."""

    mode: str
    model: str
    run_budget_usd: Decimal
    month_budget_usd: Decimal
    timeout_seconds: float
    max_concurrent: int
    max_retries: int
    max_calls_per_task: int
    ledger_path: str
    log_path: str

    def __post_init__(self) -> None:
        if self.mode not in {"off", "demo", "jev"}:
            raise ValueError("mode must be off, demo, or jev")
        if self.model != PINNED_MODEL:
            raise ValueError(f"model must stay pinned to {PINNED_MODEL}")
        if self.run_budget_usd < 0 or self.month_budget_usd < 0:
            raise ValueError("budgets must be nonnegative")
        if not 0 < self.timeout_seconds <= 120:
            raise ValueError("timeout must be between 0 and 120 seconds")
        if not 1 <= self.max_concurrent <= 32:
            raise ValueError("max_concurrent must be from 1 to 32")
        if not 0 <= self.max_retries <= 5:
            raise ValueError("max_retries must be from 0 to 5")
        if self.max_calls_per_task < 1:
            raise ValueError("max_calls_per_task must be positive")
        if not self.ledger_path or not self.log_path:
            raise ValueError("ledger and log paths are required")

    @property
    def live(self) -> bool:
        return self.mode == "jev"

    @property
    def demo(self) -> bool:
        return self.mode == "demo"

    def __repr__(self) -> str:
        return (
            "JudgmentSettings("
            f"mode={self.mode!r}, model={self.model!r}, "
            f"run_budget_usd={self.run_budget_usd}, month_budget_usd={self.month_budget_usd})"
        )

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> JudgmentSettings:
        source = os.environ if env is None else env
        raw = _text(source, "VENTURELAB_JUDGMENTS").lower()
        if raw in _OFF:
            mode = "off"
        elif raw == "jev":
            mode = "jev"
        elif raw == "demo":
            mode = "demo"
        else:
            raise ValueError("VENTURELAB_JUDGMENTS must be off, demo, or jev")
        requested = _text(source, "VENTURELAB_JEV_MODEL")
        if requested and requested != PINNED_MODEL:
            raise ValueError(f"VENTURELAB_JEV_MODEL must stay pinned to {PINNED_MODEL}")
        retries = _text(source, "VENTURELAB_JEV_MAX_RETRIES")
        if retries in {"", "0"}:
            max_retries = 0 if retries == "0" else 2
        else:
            max_retries = _count(source, "VENTURELAB_JEV_MAX_RETRIES", 2, upper=5)
        return cls(
            mode=mode,
            model=PINNED_MODEL,
            run_budget_usd=_usd(source, "VENTURELAB_JEV_RUN_BUDGET_USD", DEFAULT_RUN_BUDGET_USD),
            month_budget_usd=_usd(source, "VENTURELAB_JEV_MONTH_BUDGET_USD", DEFAULT_MONTH_BUDGET_USD),
            timeout_seconds=_number(source, "VENTURELAB_JEV_TIMEOUT_SECONDS", 3),
            max_concurrent=_count(source, "VENTURELAB_JEV_MAX_CONCURRENT", 4, upper=32),
            max_retries=max_retries,
            max_calls_per_task=_count(source, "VENTURELAB_JEV_MAX_CALLS_PER_TASK", 20_000, upper=100_000),
            ledger_path=_text(source, "VENTURELAB_JUDGMENTS_LEDGER") or "data/judgments-ledger.sqlite",
            log_path=_text(source, "VENTURELAB_JUDGMENTS_LOG") or "data/judgments.sqlite",
        )
