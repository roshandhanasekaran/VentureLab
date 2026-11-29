"""One real query for each free research provider.

Opt-in. Default tests do not run this script.

    VENTURELAB_RESEARCH_SMOKE=true VENTURELAB_RESEARCH_LIVE=true uv run python scripts/research_smoke.py
"""

from __future__ import annotations

import json
import os
import sys
from urllib.parse import urlsplit

from venturelab.research.config import ResearchConfig
from venturelab.research.http import UrllibTransport
from venturelab.research.safety import socket_resolver, validate_destination
from venturelab.research.searching import jina_reader_for_public_url, provider_status, search


def main() -> int:
    if os.environ.get("VENTURELAB_RESEARCH_SMOKE") != "true":
        print(
            json.dumps(
                {"ran": False, "reason": "Set VENTURELAB_RESEARCH_SMOKE=true to query live providers."}
            )
        )
        return 0
    config = ResearchConfig.from_env()
    if not config.live:
        print(json.dumps({"ran": False, "reason": "VENTURELAB_RESEARCH_LIVE is false."}))
        return 0
    host = urlsplit(config.searxng_url).hostname or ""
    transport = UrllibTransport(
        timeout=20,
        max_bytes=config.max_bytes,
        resolver=socket_resolver,
        trusted_hosts=frozenset({host}) if host else frozenset(),
    )
    merged, calls = search("heating controls", config, transport, socket_resolver)
    called = {item.provider_id for item in calls}
    reader = {"called": False}
    public = next((item for item in merged if item.url.startswith("https://")), None)
    if public is not None:
        try:
            request = jina_reader_for_public_url(public.url, config, socket_resolver)
            validate_destination(request.url, resolver=socket_resolver, api_hosts=frozenset({"r.jina.ai"}))
            exchange = transport.exchange(request)
            reader = {"called": True, "http_status": exchange.status, "bytes": len(exchange.body)}
        except Exception as exc:
            reader = {"called": False, "error": type(exc).__name__}
    print(
        json.dumps(
            {
                "ran": True,
                "merged": len(merged),
                "providers": [call.__dict__ for call in calls],
                "not_called": [
                    {"provider_id": item.provider_id, "reason": item.failure_reason}
                    for item in provider_status(config)
                    if item.provider_id not in called and item.provider_id != "jina_reader"
                ],
                "jina_reader": reader,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
