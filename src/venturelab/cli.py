"""Command-line entry points for the local VentureLab core."""

import argparse
import asyncio
import json
import platform
import shutil
import sqlite3
import sys
from dataclasses import asdict
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .contracts import schema_catalog
from .demo import DEFAULT_RUN, fixture_stage, run_demo
from .workflow import Workflow


def _installed(package: str) -> str | None:
    try:
        return version(package)
    except PackageNotFoundError:
        return None


def doctor() -> dict:
    """Report local capabilities without querying accounts or reading secrets."""
    return {
        "runtime": "Codex Astra core",
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "fixture": True,
        "paid_transport_enabled": False,
        "grok_account_capabilities": "unverified",
        "assisted_handoff_target": "native Grok Bot (Nico), reported by Roshan; account not verified here",
        "office_executable_found": bool(shutil.which("soffice")),
        "langgraph_version": _installed("langgraph"),
        "sqlite_checkpointer_version": _installed("langgraph-checkpoint-sqlite"),
    }


def _skill_command(args, parser, operations):
    from .skill_tools import run_local_skill, skill_input_example
    from .skills import SkillRegistry

    registry = SkillRegistry.load()
    if args.skill_action == "list":
        return [asdict(pin) for pin in registry.pins]
    try:
        skill = registry.describe(args.skill_id)
    except (KeyError, ValueError):
        parser.error("Unknown skill. Run 'venturelab skills list' to see the catalog.")
    if args.skill_action == "show":
        return {
            **asdict(skill.pin),
            "description": skill.description,
            "instructions": skill.instructions,
            "allowed_tools": sorted(skill.allowed_tools),
            "example_input": skill_input_example(args.skill_id),
        }
    if args.expected_hash is not None and args.expected_hash != skill.pin.content_hash:
        parser.error("Installed skill differs from the requested content hash")
    if args.example:
        payload = skill_input_example(args.skill_id)
    else:
        try:
            with args.input.open("rb") as stream:
                data = stream.read(1024 * 1024 + 1)
            if len(data) > 1024 * 1024:
                parser.error("Skill input exceeds 1 MiB")
            payload = json.loads(data.decode("utf-8"))
        except (OSError, ValueError, RecursionError):
            parser.error("Could not read the input as a UTF-8 JSON document")
        if not isinstance(payload, dict):
            parser.error("Skill input must be a JSON object")
    receipt_ledger = None
    if args.receipt_ledger:
        if args.skill_id != "venturelab-funding":
            parser.error("--receipt-ledger is available for the funding skill")
        from .skill_tools.decisions import ReceiptLedger

        try:
            with args.receipt_ledger.open("rb") as stream:
                records = stream.read(1024 * 1024 + 1)
            if len(records) > 1024 * 1024:
                parser.error("Receipt ledger exceeds 1 MiB")
            receipt_ledger = ReceiptLedger.model_validate_json(records)
        except (OSError, ValueError, RecursionError):
            parser.error("Receipt ledger must contain valid current payment records with unique identities")
    try:
        record = run_local_skill(registry, skill.pin, payload, receipt_ledger=receipt_ledger)
    except (ValueError, KeyError, ArithmeticError, TypeError):
        if operations:
            operations.skill_run(skill.pin.skill_id, skill.pin.content_hash, "failed")
        parser.error("Skill input failed validation. See 'venturelab skills show' for an example.")
    if operations:
        status = record["result"]["status"]
        operations.skill_run(
            skill.pin.skill_id, skill.pin.content_hash, "success" if status == "succeeded" else status
        )
    return record


def main():
    parser = argparse.ArgumentParser(prog="venturelab")
    parser.add_argument("--log-json", action="store_true", help="Write operational events to standard error")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="Show local runtime capabilities")
    commands.add_parser("schemas", help="Print the v1 wire schemas as JSON")
    benchmarks = commands.add_parser(
        "benchmarks", help="Run the published product cases and validation trials"
    )
    benchmarks.add_argument("--case", dest="case_id", help="Run a single product case by ID")
    dashboard = commands.add_parser(
        "dashboard", help="Serve the local product workbench with saved run history"
    )
    dashboard.add_argument("--db", type=Path, default=Path("data/benchmarks.sqlite"))
    dashboard.add_argument(
        "--frontend", type=Path, default=Path("dashboard/dist"), help="Built Vite dashboard directory"
    )
    dashboard.add_argument("--port", type=int, default=8765)
    skills = commands.add_parser("skills", help="Inspect or run a versioned local skill")
    actions = skills.add_subparsers(dest="skill_action", required=True)
    actions.add_parser("list")
    actions.add_parser("show").add_argument("skill_id")
    run_skill = actions.add_parser("run")
    run_skill.add_argument("skill_id")
    run_skill.add_argument(
        "--receipt-ledger", type=Path, help="Operator-approved local receipt snapshot for the funding skill"
    )
    run_skill.add_argument("--expected-hash", help="Require these exact skill instructions and metadata")
    inputs = run_skill.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--input", type=Path, help="Read a JSON object from disk")
    inputs.add_argument("--example", action="store_true", help="Run the supplied fictional example")
    graph = commands.add_parser("graph-demo", help="Run or reopen the offline LangGraph skills fixture")
    graph.add_argument("--db", type=Path, default=Path("data/venturelab.sqlite"))
    graph.add_argument("--checkpoints", type=Path, default=Path("data/checkpoints.sqlite"))
    graph.add_argument("--run-id", default="building-controls-graph-v1")
    graph.add_argument("--require-human", action="store_true", help="Pin a run that pauses for human input")
    graph.add_argument(
        "--answer-stdin", action="store_true", help="Resume the pending question using one line from stdin"
    )
    commands.add_parser("serve", help="Start the local dashboard API on loopback")
    export = commands.add_parser("export-openapi", help="Write the dashboard OpenAPI document")
    export.add_argument("path", nargs="?", default="apps/web/openapi.json")
    research = commands.add_parser("research", help="Inspect research providers or purge expired social text")
    research_actions = research.add_subparsers(dest="research_action", required=True)
    research_actions.add_parser("doctor", help="List which research providers are configured")
    purge = research_actions.add_parser(
        "purge-social", help="Expire social handles and excerpts past retention"
    )
    purge.add_argument("--db", type=Path, required=True)
    for name in ("demo", "history"):
        command = commands.add_parser(
            name, help="Run the offline fixture" if name == "demo" else "Read a persisted run"
        )
        command.add_argument("--db", type=Path, default=Path("data/venturelab.sqlite"))
        command.add_argument("--run-id", default=DEFAULT_RUN)
        if name == "history":
            selection = command.add_mutually_exclusive_group()
            selection.add_argument(
                "--stage", help="Read the saved output for a fictional case stage, such as finance"
            )
            selection.add_argument("--task-id", help="Read the accepted result envelope for an exact task ID")
    for action in ("backup", "restore"):
        transfer = commands.add_parser(action, help="Copy and verify a stopped local data directory")
        transfer.add_argument("source", type=Path)
        transfer.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.command in {"backup", "restore"}:
        from .backup import transfer as copy_data
        from .settings import get_settings

        try:
            print(
                json.dumps(
                    copy_data(
                        args.source,
                        args.destination,
                        restore=args.command == "restore",
                        session_secret=Path(get_settings().session_secret_file).resolve(),
                    )
                )
            )
        except (ValueError, OSError, KeyError, sqlite3.Error) as exc:
            parser.error(str(exc))
        return 0
    if args.command == "serve":
        import uvicorn

        from venturelab.api.app import app_factory
        from venturelab.settings import get_settings

        settings = get_settings()
        settings.assert_safe_bind()
        uvicorn.run(
            app_factory,
            factory=True,
            host=settings.bind_host,
            port=settings.bind_port,
        )
        return 0
    if args.command == "export-openapi":
        from venturelab.api.app import create_app
        from venturelab.settings import Settings

        application = create_app(Settings(_env_file=None), serve_frontend=False)
        destination = Path(args.path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(application.openapi(), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(f"Wrote {destination}")
        return 0
    operations = None
    if args.log_json:
        from .observability import OperationalLog

        operations = OperationalLog.to_stream(sys.stderr)
    if args.command == "doctor":
        result = doctor()
    elif args.command == "benchmarks":
        from .benchmarks import run_benchmarks

        try:
            result = run_benchmarks(args.case_id, operations=operations)
        except ValueError as exc:
            parser.error(str(exc))
    elif args.command == "dashboard":
        if not _installed("fastapi") or not _installed("uvicorn"):
            parser.error("Install venturelab[dashboard] or run uv sync --locked --extra dashboard")
        if not (args.frontend / "index.html").is_file():
            parser.error("Build the dashboard with pnpm --dir dashboard build or supply --frontend DIRECTORY")
        if not 1 <= args.port <= 65535:
            parser.error("Choose a TCP port between 1 and 65535")
        import uvicorn

        from .benchmarks.service import create_app, ensure_initial_run

        ensure_initial_run(args.db)
        uvicorn.run(create_app(args.db, frontend=args.frontend), host="127.0.0.1", port=args.port)
        return 0
    elif args.command == "research":
        from datetime import UTC, datetime

        from .research.config import ResearchConfig
        from .research.retention import purge_expired_social
        from .research.scoring import load_shared_judge
        from .research.searching import provider_status
        from .research.store import ResearchStore

        if args.research_action == "doctor":
            config = ResearchConfig.from_env()
            result = {
                "library_only": True,
                "live": config.live,
                "social_retention_days": config.social_retention_days,
                "decision_scorer": config.decision_scorer or "offline",
                "jev_module_present": load_shared_judge() is not None,
                "search_run_budget_usd": config.search_run_budget_usd,
                "providers": [item.__dict__ for item in provider_status(config)],
            }
        else:
            store = ResearchStore(args.db)
            try:
                result = {"purged": purge_expired_social(store, now=datetime.now(UTC))}
            finally:
                store.close()
    elif args.command == "schemas":
        result = schema_catalog()
    elif args.command == "skills":
        result = _skill_command(args, parser, operations)
    elif args.command == "demo":
        result = run_demo(args.db, args.run_id, operations=operations)
    elif args.command == "graph-demo":
        if not _installed("langgraph") or not _installed("langgraph-checkpoint-sqlite"):
            parser.error("Install venturelab[graph] or run uv sync --locked --extra graph")
        from .graph_worker import run_graph_fixture

        answer = None
        if args.answer_stdin:
            answer = sys.stdin.readline(8193).strip()
            if not answer or len(answer) > 8192:
                parser.error("Provide a nonempty answer of at most 8192 characters")
        try:
            result = asyncio.run(
                run_graph_fixture(
                    args.db,
                    args.checkpoints,
                    args.run_id,
                    require_human=args.require_human,
                    answer=answer,
                    operations=operations,
                )
            )
        except ValueError as exc:
            parser.error(str(exc))
    else:
        if not args.db.is_file():
            parser.error("Run database does not exist")
        try:
            if args.stage:
                result = fixture_stage(args.db, args.run_id, args.stage)
            elif args.task_id:
                result = Workflow(args.db).result(args.run_id, args.task_id)
            else:
                result = Workflow(args.db).snapshot(args.run_id)
        except KeyError:
            parser.error("No saved result for the requested run or stage")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if args.command == "benchmarks" and result["summary"]["trials_failed"]:
        return 1
    if args.command in {"demo", "graph-demo"} and result["status"] not in {"succeeded", "waiting_input"}:
        return 1
    return 0
