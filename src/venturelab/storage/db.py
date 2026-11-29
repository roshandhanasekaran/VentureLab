"""Engine, sessions and Alembic upgrades."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from venturelab.settings import Settings


def sqlite_url(path: Path) -> str:
    return f"sqlite:///{path.resolve()}"


def make_engine(settings: Settings) -> Engine:
    database = Path(settings.app_db)
    database.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(sqlite_url(database), connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    return engine


def session_factory(engine: Engine):
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


def upgrade_database(settings: Settings) -> None:
    database = Path(settings.app_db)
    database.parent.mkdir(parents=True, exist_ok=True)
    ini = Path(__file__).resolve().parent / "migrations" / "alembic.ini"
    config = Config(str(ini))
    config.set_main_option("script_location", str(ini.parent))
    config.set_main_option("sqlalchemy.url", sqlite_url(database))
    command.upgrade(config, "head")
    from venturelab.workflow import Workflow

    Workflow(database)
