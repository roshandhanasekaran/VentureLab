"""Release-blocking scan for secrets in exports and the frontend bundle."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CANARIES = (
    "vl-canary-xai-secret-value",
    "vl-canary-webhook-secret",
    "sk-live-",
)
SECRET_MARKERS = ("XAI_API_KEY=", "GROK_ROUTINE_WEBHOOK_SECRET=", "VITE_API_KEY", "VITE_SECRET")


def test_frontend_source_has_no_vite_secrets() -> None:
    source = ROOT / "apps" / "web" / "src"
    offenders: list[str] = []
    for path in source.rglob("*"):
        if not path.is_file() or "schema.ts" in path.name:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for marker in SECRET_MARKERS + CANARIES:
            if marker in text:
                offenders.append(f"{path.relative_to(ROOT)} contains {marker}")
    assert offenders == []


def test_built_frontend_has_no_secrets() -> None:
    dist = ROOT / "apps" / "web" / "dist"
    if not dist.exists():
        raise AssertionError("apps/web/dist is missing. Build the frontend before this release check.")
    blob = "\n".join(
        path.read_text(encoding="utf-8", errors="ignore")
        for path in dist.rglob("*")
        if path.is_file() and path.suffix in {".js", ".css", ".html", ".json"}
    )
    for marker in SECRET_MARKERS + CANARIES:
        assert marker not in blob
    assert "VITE_" not in blob
