"""Failures for the research adapters.

These are local to the research package. They are not the dashboard error types.
"""

from __future__ import annotations


class ResearchError(Exception):
    """Base for research failures that a caller can record."""


class ResearchDisabled(ResearchError):
    """A live adapter was called while its credential or opt-in gate is closed."""

    def __init__(self, adapter_id: str, reason: str) -> None:
        self.adapter_id = adapter_id
        self.reason = reason
        super().__init__(f"{adapter_id}: {reason}")


class DestinationRejected(ResearchError):
    """A URL, redirect or resolved address is not a permitted public destination."""

    def __init__(self, url: str, reason: str, *, status: str = "blocked") -> None:
        self.url = url
        self.reason = reason
        self.status = status
        super().__init__(reason)
