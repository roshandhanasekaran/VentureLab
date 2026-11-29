"""Strip contact details and secrets from state before it is hashed or sent."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# International, parenthesised, and grouped numbers. The last group allows six
# digits so "+44 7700 900123" is removed as one number.
_PHONE = re.compile(
    r"(?<![\w.])(?:"
    r"\+\d{1,3}(?:[\s.-]?\d{2,6}){2,3}"
    r"|\(\d{2,4}\)[\s.-]?\d{3,4}[\s.-]?\d{3,4}"
    r"|\b\d{3,5}[\s-]\d{3,4}[\s-]\d{3,4}\b"
    r")(?!\d)"
)
_E164 = re.compile(r"(?<![\w.])\+\d{10,15}(?!\d)")
_KEY = re.compile(r"\b(?:sk|xai|ts|key)_[A-Za-z0-9]{8,}\b", re.IGNORECASE)
_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._-]{8,}")


def redact_text(value: str, *, secret: str = "") -> str:
    cleaned = _EMAIL.sub("[redacted-email]", value)
    cleaned = _PHONE.sub("[redacted-phone]", cleaned)
    cleaned = _E164.sub("[redacted-phone]", cleaned)
    cleaned = _KEY.sub("[redacted-secret]", cleaned)
    cleaned = _BEARER.sub("[redacted-secret]", cleaned)
    if len(secret) >= 8 and secret in cleaned:
        cleaned = cleaned.replace(secret, "[redacted-secret]")
    return cleaned


def redact(value: object, *, secret: str = "") -> object:
    if isinstance(value, str):
        return redact_text(value, secret=secret)
    if isinstance(value, Mapping):
        return {str(key): redact(item, secret=secret) for key, item in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [redact(item, secret=secret) for item in value]
    return value
