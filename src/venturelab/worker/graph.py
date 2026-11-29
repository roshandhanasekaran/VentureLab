"""SQLite-checkpointed fixture graph.

PROVISIONAL. Codex Astra owns orchestration design. This graph does not call
a model. Paid API mode remains refused in api_mode.run_api_workflow.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import TypedDict

from venturelab.errors import AppError
from venturelab.finance.presentation import DEMO_LABEL


class FixtureState(TypedDict, total=False):
    gross: str
    data_class: str
    demo_label: str
    presented_as_research: bool
    executions: int


def run_fixture_checkpoint(database: Path, thread_id: str) -> dict:
    graph, closer = _compiled(database)
    try:
        config = {"configurable": {"thread_id": thread_id}}
        graph.invoke({}, config)
        return read_fixture_checkpoint(database, thread_id)
    finally:
        closer()


def read_fixture_checkpoint(database: Path, thread_id: str) -> dict:
    graph, closer = _compiled(database)
    try:
        snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
        values = dict(snapshot.values or {})
        values["executions"] = _execution_count(database, thread_id)
        return values
    finally:
        closer()


def _compiled(database: Path):
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
        from langgraph.graph import END, START, StateGraph
    except ImportError as exc:
        raise AppError(
            "api_extra_not_installed",
            "Install the optional api extra to run the LangGraph checkpoint scaffold.",
            409,
        ) from exc

    database.parent.mkdir(parents=True, exist_ok=True)
    builder = StateGraph(FixtureState)
    builder.add_node("fixture_finance", _node_for(database))
    builder.add_edge(START, "fixture_finance")
    builder.add_edge("fixture_finance", END)
    saver = SqliteSaver.from_conn_string(str(database))
    entered = saver if not hasattr(saver, "__enter__") else saver.__enter__()
    graph = builder.compile(checkpointer=entered)

    def close() -> None:
        if hasattr(saver, "__exit__"):
            saver.__exit__(None, None, None)

    return graph, close


def _node_for(database: Path):
    def fixture_finance(state: FixtureState, config) -> dict:
        thread_id = config["configurable"]["thread_id"]
        gross, executions = _remember_once(database, thread_id)
        return {
            "gross": gross,
            "data_class": "fixture",
            "demo_label": DEMO_LABEL,
            "presented_as_research": False,
            "executions": executions,
        }

    return fixture_finance


def _remember_once(database: Path, thread_id: str) -> tuple[str, int]:
    side = database.with_name(database.name + ".commits.sqlite")
    connection = sqlite3.connect(side)
    try:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS fixture_graph_commits (thread_id TEXT PRIMARY KEY, gross TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT OR IGNORE INTO fixture_graph_commits (thread_id, gross) VALUES (?, ?)",
            (thread_id, "14400"),
        )
        connection.commit()
        row = connection.execute(
            "SELECT gross FROM fixture_graph_commits WHERE thread_id = ?",
            (thread_id,),
        ).fetchone()
        count = connection.execute(
            "SELECT COUNT(*) FROM fixture_graph_commits WHERE thread_id = ?",
            (thread_id,),
        ).fetchone()[0]
    finally:
        connection.close()
    return str(row[0]), int(count)


def _execution_count(database: Path, thread_id: str) -> int:
    _gross, count = _remember_once(database, thread_id)
    return count
