"""One live Jev call on fictional text. Exits 0 without a key and does not touch the network."""

from __future__ import annotations

import os
from collections.abc import Mapping

from venturelab.judgments import JudgmentService, JudgmentSettings
from venturelab.judgments.questions import RESEARCH_TRIAGE


def main(env: Mapping[str, str] | None = None) -> int:
    source = os.environ if env is None else env
    key = source.get("TYPESAFE_API_KEY", "").strip()
    if not key:
        print("SKIP live Jev check: TYPESAFE_API_KEY is not set")
        return 0
    settings = JudgmentSettings.from_env(source)
    if not settings.live:
        print("SKIP live Jev check: enable VENTURELAB_JUDGMENTS=jev")
        return 0
    service = JudgmentService(settings, key_provider=lambda: key)
    result = service.judge(
        entity_ref="smoke",
        project_id="smoke",
        run_id="smoke",
        task_id="smoke",
        permissions=(("typesafe",),),
        compiled=RESEARCH_TRIAGE,
        state={
            "task_objective": "UK community-midwife portable ultrasound demand",
            "project_geography": "United Kingdom",
            "passage": "A clinic in Leeds wrote that two portable ultrasound probes are already in use.",
            "url_host": "example.test",
        },
    )
    print(
        f"status={result.status} model={result.model} latency_ms={result.latency_ms} "
        f"input_tokens={result.input_tokens} cost_usd={result.cost_usd}"
    )
    return 0 if result.status == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
