"""Ensure a traced host cannot send the local fixture to a telemetry service."""

import json
import os
import socket
import subprocess
import sys
from pathlib import Path


def _run_instrumented_fixture(folder):
    # Keep the hook in force through interpreter shutdown, including background
    # tracer flushes. Persist an event before denying it so a swallowed transport
    # error cannot make the parent observe a false pass.
    audit_fd = os.open(folder / "audit.log", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)

    def observe(event, args):
        if event == "socket.getaddrinfo" or (
            event == "socket.connect" and args[0].family in (socket.AF_INET, socket.AF_INET6)
        ):
            os.write(audit_fd, event.encode("ascii") + b"\n")
            raise PermissionError("Network disabled for the local graph privacy check")

    sys.addaudithook(observe)
    import asyncio

    from venturelab.graph_worker import run_graph_fixture

    result = asyncio.run(run_graph_fixture(folder / "app.sqlite", folder / "cursor.sqlite"))
    print(
        json.dumps(
            {
                "status": result["status"],
                "completed": [task["stage"] for task in result["tasks"] if task["status"] == "succeeded"],
            }
        )
    )


def test_fixture_remains_offline_when_host_enables_langsmith_tracing(tmp_path):
    import pytest

    pytest.importorskip("langgraph.checkpoint.sqlite.aio")
    env = {
        "PATH": os.environ.get("PATH", ""),
        "LANGSMITH_TRACING": "true",
        "LANGSMITH_API_KEY": "lsv2_pt_fixture_dummy_unused",
        "LANGSMITH_ENDPOINT": "https://venturelab-telemetry.invalid",
    }
    executed = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), str(tmp_path)],
        env=env,
        capture_output=True,
        text=True,
        timeout=45,
        check=True,
    )
    result = json.loads(executed.stdout)
    assert result["status"] == "succeeded" and "publish" in result["completed"]
    assert (tmp_path / "audit.log").read_text() == ""


if __name__ == "__main__":
    _run_instrumented_fixture(Path(sys.argv[1]))
