"""The shipped dashboard must display the figures actually produced by the CLI."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from venturelab.benchmarks.comparison import compare


def test_dashboard_snapshot_reproduces_all_real_product_runs():
    executable = Path(sys.executable).with_name("venturelab.exe" if sys.platform == "win32" else "venturelab")
    run = subprocess.run([executable, "--log-json", "benchmarks"], capture_output=True, text=True, check=True)
    result = json.loads(run.stdout)
    snapshot = Path(__file__).resolve().parents[1] / "dashboard/public/benchmarks.json"
    assert result == json.loads(snapshot.read_text(encoding="utf-8"))
    assert len({case["id"] for case in result["cases"]}) == result["summary"]["review_skill_runs"] == 15
    assert result["summary"]["trials_passed"] == len(result["blind_tests"]) > 0
    assert len([json.loads(line) for line in run.stderr.splitlines()]) == 15
    for case in result["cases"]:
        sources = {src["id"] for src in case["sources"]}
        assert all(src["url"].startswith("https://") and src["locator"] for src in case["sources"])
        assert all(row["source_ids"] and set(row["source_ids"]) <= sources for row in case["comparisons"])
        assert case["numeric_review"]["input_manifest_hash"]
    chosen = subprocess.run(
        [executable, "benchmarks", "--case", "nintendo"], capture_output=True, text=True, check=True
    )
    assert [case["id"] for case in json.loads(chosen.stdout)["cases"]] == ["nintendo"]


def test_absent_target_and_rounding_boundaries_are_distinct():
    assert compare("Outcome", "4", None, "units")["delta"] is None
    assert compare("Outcome", None, "0", "units")["status"] == "unknown"
    assert (
        compare("Rate", "1.10", "1.12", "rate", quantum="0.01", input_bounds=("1.08", "1.116"))["status"]
        == "consistent_with_rounding"
    )
    assert (
        compare("Rate", "1.10", "1.12", "rate", quantum="0.01", input_bounds=("1.08", "1.114"))["status"]
        == "different"
    )
    with pytest.raises(ValueError):
        compare("Rate", "100", "0", "rate", input_bounds=("0", "1"))
