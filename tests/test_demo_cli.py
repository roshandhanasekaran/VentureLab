import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


def test_installed_cli_restart_and_financial_record(tmp_path):
    db = tmp_path / "data" / "app.sqlite"

    def call(command, *options):
        executable = Path(sys.executable).with_name(
            "venturelab.exe" if sys.platform == "win32" else "venturelab"
        )
        result = subprocess.run(
            [executable, command, "--db", str(db), *options], text=True, capture_output=True, check=True
        )
        return json.loads(result.stdout)

    first = call("demo")
    assert first["status"] == "succeeded"
    assert first["decision_packet"]["customer"] == "2400.00"
    assert first["decision_packet"]["checks"]["failures"] == []
    assert call("demo") == first
    history = call("history")
    assert history["sequence"] == first["sequence"]
    assert all(task["attempts"] == 1 for task in history["tasks"])
    with closing(sqlite3.connect(db)) as conn:
        (raw,) = conn.execute("SELECT payload FROM fixture_outputs WHERE stage='finance'").fetchone()
    record = json.loads(raw)
    assert call("history", "--stage", "finance") == record
    assert record["assumptions"]["customer"]["addressable_share"] == "0.60"
    assert record["model"]["year_one_vendor"]["flows"]["operating_result"] == "-33300.00"


def test_sqlite_backup_reopens_original_case(tmp_path):
    from venturelab.demo import DEFAULT_RUN, fixture_stage, run_demo

    source = tmp_path / "source.sqlite"
    target = tmp_path / "restored.sqlite"
    first = run_demo(source)
    with closing(sqlite3.connect(source)) as db, closing(sqlite3.connect(target)) as backup:
        db.backup(backup)
    assert run_demo(target) == first
    assert fixture_stage(target, DEFAULT_RUN, "finance") == fixture_stage(source, DEFAULT_RUN, "finance")
