"""Command-line entry points for the local VentureLab core."""

import argparse
import json
import platform
import shutil
import sqlite3
from pathlib import Path

from .contracts import schema_catalog
from .demo import DEFAULT_RUN, fixture_stage, run_demo
from .workflow import Workflow


def doctor() -> dict:
    """Report local capabilities without querying accounts or reading secrets."""
    return {
        "runtime": "Codex Astra core",
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "fixture": True,
        "paid_transport_enabled": False,
        "grok_account_capabilities": "unverified",
        "office_executable_found": bool(shutil.which("soffice")),
    }


def main():
    parser = argparse.ArgumentParser(prog="venturelab")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="Show local runtime capabilities")
    commands.add_parser("schemas", help="Print the v1 wire schemas as JSON")
    for name in ("demo", "history"):
        command = commands.add_parser(
            name, help="Run the offline fixture" if name == "demo" else "Read a persisted run"
        )
        command.add_argument("--db", type=Path, default=Path("data/venturelab.sqlite"))
        command.add_argument("--run-id", default=DEFAULT_RUN)
        if name == "history":
            command.add_argument(
                "--stage", help="Read the saved output for a fictional case stage, such as finance"
            )
    args = parser.parse_args()
    if args.command == "doctor":
        result = doctor()
    elif args.command == "schemas":
        result = schema_catalog()
    elif args.command == "demo":
        result = run_demo(args.db, args.run_id)
    else:
        if not args.db.is_file():
            parser.error("Run database does not exist")
        try:
            result = (
                fixture_stage(args.db, args.run_id, args.stage)
                if args.stage
                else Workflow(args.db).snapshot(args.run_id)
            )
        except KeyError:
            parser.error("No saved result for the requested run or stage")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if args.command == "demo" and result["status"] != "succeeded":
        return 1
    return 0
