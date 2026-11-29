"""Redact secret-looking fields before they reach logs, events or exports."""

from __future__ import annotations

from typing import Any

SENSITIVE = {
    "api_key",
    "apikey",
    "authorization",
    "secret",
    "token",
    "password",
    "xai_api_key",
    "webhook_secret",
    "github_token",
    "access_token",
    "client_secret",
}


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            if str(key).lower() in SENSITIVE:
                cleaned[key] = "[redacted]"
            else:
                cleaned[key] = redact(item)
        return cleaned
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value
