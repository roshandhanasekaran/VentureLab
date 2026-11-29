"""The research doctor lists providers and does not print secrets."""

from __future__ import annotations

import json

from venturelab.cli import main


def test_research_doctor_omits_secrets(monkeypatch, capsys):
    monkeypatch.setenv("BRAVE_API_KEY", "brave-secret")
    monkeypatch.setenv("TYPESAFE_API_KEY", "ts-secret")
    monkeypatch.setenv("VENTURELAB_RESEARCH_LIVE", "true")
    monkeypatch.setattr("sys.argv", ["venturelab", "research", "doctor"])
    assert main() == 0
    text = capsys.readouterr().out
    assert "brave-secret" not in text
    assert "ts-secret" not in text
    report = json.loads(text)
    assert report["library_only"] is True
    assert report["jev_module_present"] is False
    assert report["decision_scorer"] == "offline"
    assert any(item["provider_id"] == "hackernews" and item["enabled"] for item in report["providers"])
    assert any(item["provider_id"] == "jina_search" and not item["enabled"] for item in report["providers"])
