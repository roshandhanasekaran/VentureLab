"""Deterministic comparisons. Jev does not do arithmetic, and this module does not invent figures."""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlparse

_NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s*(%|percent)?", re.IGNORECASE)
_SITES = re.compile(r"(?<![\w.])(\d{1,6})\s+sites?\b", re.IGNORECASE)
_BARE = re.compile(
    r"(?i)(?<![\w.])([$£€]\s*)?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*"
    r"(%|percent|gbp|usd|eur|k|m|bn|million|billion|midwives|people|persons|sites|"
    r"households|organisations|organizations|users|customers|months|years|units)?"
)
_GUARANTEE = re.compile(
    r"(?i)\b(?:guarantees|guaranteed|guarantee)\b(?:\s+\w+){0,8}\s+"
    r"\b(?:return|profit|profits|outcome|win|investment|success|grant|funding|clearance|eligibility|approval)\b"
)
_HIGHLY_PROFITABLE = re.compile(r"(?i)\bhighly profitable\b")
_CONDITIONAL = re.compile(r"(?i)\bin the base case\b|\bbreaks even\b")
_YEAR = re.compile(r"(?:19|20)\d{2}")


@dataclass(frozen=True)
class FigureScope:
    """Structured scope already parsed by code. Geography is never inferred by the model."""

    sites: int | None = None
    year: str | None = None
    geography: str | None = None


def number_tokens(text: str) -> set[tuple[Decimal, bool]]:
    """Exact numbers written in ``text``. The boolean is true when a percent sign is attached."""
    found: set[tuple[Decimal, bool]] = set()
    for match in _NUMBER.finditer(text):
        whole = match.group(1).replace(",", "")
        fraction = match.group(2)
        raw = whole if fraction is None else f"{whole}.{fraction}"
        found.add((Decimal(raw), bool(match.group(3))))
    return found


def claim_numbers_in_passage(claim: str, passage: str) -> bool:
    """Every number written in the claim is written in the passage. Derived counts do not match."""
    return number_tokens(claim) <= number_tokens(passage)


def stated_site_count(text: str) -> int | None:
    found = {int(item) for item in _SITES.findall(text)}
    if len(found) == 1:
        return next(iter(found))
    return None


def _norm(value: str) -> str:
    return " ".join(value.casefold().split())


def scope_conflict(sentence: str, sentence_scope: FigureScope, metric_scope: FigureScope) -> str | None:
    """Compare site counts, year, and geography in code. A mismatch is a publish block."""
    sites = sentence_scope.sites if sentence_scope.sites is not None else stated_site_count(sentence)
    if sites is not None and metric_scope.sites is not None and sites != metric_scope.sites:
        return f"sentence states {sites} sites and the metric states {metric_scope.sites} sites"
    if sentence_scope.year and metric_scope.year and sentence_scope.year != metric_scope.year:
        return f"sentence year {sentence_scope.year} does not match metric year {metric_scope.year}"
    if (
        sentence_scope.geography
        and metric_scope.geography
        and _norm(sentence_scope.geography) != _norm(metric_scope.geography)
    ):
        return "sentence geography does not match the metric geography"
    return None


def bare_figures(text: str) -> tuple[str, ...]:
    """Numbers with no currency, unit, percent, or count noun. Calendar years are not figures."""
    found: list[str] = []
    for match in _BARE.finditer(text):
        currency, whole, _fraction, unit = match.groups()
        if currency or unit:
            continue
        digits = whole.replace(",", "")
        if _YEAR.fullmatch(digits):
            continue
        found.append(digits if match.group(3) is None else digits + match.group(3))
    return tuple(found)


def explicit_guarantee(text: str) -> bool:
    """A guarantee of profit, a return, a grant, or clearance, written in the sentence."""
    return _GUARANTEE.search(text) is not None


def profit_keyword(text: str) -> bool:
    """Code-side wording screen. A conditional base-case sentence is not treated as a promise."""
    if explicit_guarantee(text):
        return True
    return _HIGHLY_PROFITABLE.search(text) is not None and _CONDITIONAL.search(text) is None


def host_name(value: str) -> str:
    if "://" in value:
        return (urlparse(value).hostname or "").lower().rstrip(".")
    return value.lower().rstrip(".").split(":", 1)[0]


def _matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def host_source_rule(host: str | None, vendor_domains: Collection[str] = ()) -> str | None:
    """URL rules win over a Jev source-type suggestion. Vendor domains come from the caller."""
    if not host:
        return None
    name = host_name(host)
    if not name:
        return None
    if _matches(name, "gov.uk"):
        return "government_or_regulator"
    if _matches(name, "doi.org"):
        return "peer_reviewed_paper"
    for domain in vendor_domains:
        cleaned = host_name(domain)
        if cleaned and _matches(name, cleaned):
            return "vendor_marketing"
    return None
