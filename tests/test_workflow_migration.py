import sqlite3
from contextlib import closing

import pytest

from venturelab.demo import run_demo
from venturelab.workflow import Workflow


def test_populated_v1_preserved_and_second_run_can_commit(tmp_path):
    path = tmp_path / "pilot.sqlite"
    before = run_demo(path, "first")
    with closing(sqlite3.connect(path)) as db, db:
        # Reproduce the earlier pilot layout, retaining all actual result/event rows.
        db.execute("ALTER TABLE wf_events DROP COLUMN actor")
        db.execute("ALTER TABLE wf_results DROP COLUMN producer_token")
        db.execute("UPDATE wf_version SET version=1")
    assert run_demo(path, "first") == before
    upgraded = Workflow(path)
    assert {e["actor"] for e in upgraded.events("first")} == {"unknown"}
    assert run_demo(path, "second")["status"] == "succeeded"
    assert upgraded.snapshot("first")["sequence"] == before["sequence"]


def test_unknown_schema_version_rejected_without_downgrade(tmp_path):
    path = tmp_path / "future.sqlite"
    Workflow(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE wf_version SET version=10")
    with pytest.raises(ValueError, match="unsupported workflow"):
        Workflow(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT version FROM wf_version").fetchone() == (10,)


def test_v2_populated_fixture_keeps_its_original_topology(tmp_path):
    path = tmp_path / "v2.sqlite"
    initial = run_demo(path, "original")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("ALTER TABLE wf_runs DROP COLUMN profile")
        db.execute("UPDATE wf_version SET version=2")
    restored = Workflow(path).snapshot("original")
    assert restored["profile"] == "core-v1"
    assert {task["stage"] for task in restored["tasks"]}.isdisjoint(
        {"ip", "learning", "discovery", "funding"}
    )
    assert run_demo(path, "original") == initial
