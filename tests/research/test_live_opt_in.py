"""Opt-in live checks. The default suite skips this module and does not contact the network."""

from __future__ import annotations

import os

import pytest

from venturelab.research.catalog import execute, read_json
from venturelab.research.config import ResearchConfig
from venturelab.research.http import UrllibTransport
from venturelab.research.safety import socket_resolver
from venturelab.research.social import parse_hackernews

pytestmark = pytest.mark.skipif(
    os.environ.get("VENTURELAB_RESEARCH_LIVE_TESTS") != "true",
    reason="Live research tests are opt-in via VENTURELAB_RESEARCH_LIVE_TESTS=true and were not run.",
)


def test_hackernews_live_search_returns_json():
    config = ResearchConfig.from_env({**os.environ, "VENTURELAB_RESEARCH_LIVE": "true"})
    transport = UrllibTransport(
        timeout=config.timeout_seconds, max_bytes=config.max_bytes, resolver=socket_resolver
    )
    exchange = execute("hackernews", "heating controls", config, transport, socket_resolver)
    payload = read_json("hackernews", exchange)
    assert "hits" in payload
    assert isinstance(parse_hackernews(payload), tuple)
