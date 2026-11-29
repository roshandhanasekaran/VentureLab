"""LangGraph fixture checkpoint. Skipped unless the optional api extra is installed."""

from __future__ import annotations

import pytest

from venturelab.finance.presentation import DEMO_LABEL


def test_fixture_checkpoint_survives_a_new_connection_and_does_not_duplicate(tmp_path) -> None:
    pytest.importorskip("langgraph")
    pytest.importorskip("langgraph.checkpoint.sqlite")
    from venturelab.worker.graph import read_fixture_checkpoint, run_fixture_checkpoint

    database = tmp_path / "checkpoints.sqlite"
    first = run_fixture_checkpoint(database, "thread-1")
    assert first["data_class"] == "fixture"
    assert first["demo_label"] == DEMO_LABEL
    assert first["presented_as_research"] is False
    assert first["gross"] == "14400"
    assert first["executions"] == 1
    second = run_fixture_checkpoint(database, "thread-1")
    assert second["executions"] == 1
    assert second["gross"] == "14400"
    reread = read_fixture_checkpoint(database, "thread-1")
    assert reread["demo_label"] == DEMO_LABEL
    assert reread["executions"] == 1
