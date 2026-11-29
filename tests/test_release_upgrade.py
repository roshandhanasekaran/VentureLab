"""Reopen fixtures created by the wheel from main, without continuing unfinished work."""

import asyncio
import os
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from venturelab.graph_worker import run_graph_fixture
from venturelab.workflow import Conflict

pytest.importorskip("langgraph.checkpoint.sqlite.aio")

ROOT = Path(__file__).resolve().parents[1]
MAIN = "367b547"
RUN = "building-controls-graph-v1"


def _events(database):
    with sqlite3.connect(database) as db:
        return db.execute(
            "SELECT seq, kind, task_id FROM wf_events WHERE run_id=? ORDER BY seq", (RUN,)
        ).fetchall()


def _main_package(tmp_path):
    source = tmp_path / "main"
    source.mkdir()
    archive = subprocess.run(["git", "archive", MAIN], cwd=ROOT, check=True, capture_output=True)
    subprocess.run(["tar", "-x", "-C", str(source)], input=archive.stdout, check=True)
    wheel_dir = tmp_path / "wheels"
    uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
    built = subprocess.run(
        [uv, "build", "--wheel", "--offline", "--out-dir", str(wheel_dir)],
        cwd=source,
        check=False,
        capture_output=True,
        text=True,
    )
    assert built.returncode == 0, built.stderr
    extracted = tmp_path / "pkg"
    with zipfile.ZipFile(next(wheel_dir.glob("*.whl"))) as wheel:
        wheel.extractall(extracted)
    return extracted


def _graph_demo(package, database, checkpoints, *extra):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(package)
    completed = subprocess.run(
        [
            str(Path(sys.executable).with_name("venturelab")),
            "graph-demo",
            "--db",
            str(database),
            "--checkpoints",
            str(checkpoints),
            *extra,
        ],
        cwd=ROOT,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr


def test_completed_main_fixture_reopens_without_rewriting_results(tmp_path):
    package = _main_package(tmp_path)
    database, checkpoints = tmp_path / "app.sqlite", tmp_path / "checkpoints.sqlite"
    _graph_demo(package, database, checkpoints)
    before = _events(database)
    reopened = asyncio.run(run_graph_fixture(database, checkpoints))
    assert reopened["status"] == "succeeded"
    assert reopened["run_id"] == RUN
    assert reopened["sequence"] == before[-1][0]
    assert _events(database) == before


def test_unfinished_main_fixture_stays_on_its_original_policy(tmp_path):
    package = _main_package(tmp_path)
    database, checkpoints = tmp_path / "app.sqlite", tmp_path / "checkpoints.sqlite"
    _graph_demo(package, database, checkpoints, "--require-human")
    before = _events(database)
    with pytest.raises(Conflict, match="original pinned inputs and skills"):
        asyncio.run(run_graph_fixture(database, checkpoints, require_human=True))
    assert _events(database) == before
