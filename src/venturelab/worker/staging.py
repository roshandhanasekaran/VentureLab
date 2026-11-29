"""Publish files before their SQLite references and reconcile interrupted Office packs."""

import logging
import re
import secrets
import shutil
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from sqlalchemy.exc import OperationalError as DatabaseUnavailable

from venturelab.services.project_runtime import transaction
from venturelab.util import new_id

MARKER = ".venturelab-pending"
LOGGER = logging.getLogger(__name__)


@contextmanager
def _guard(settings, *, cleanup):
    # A separate rollback-journal SQLite file supplies OS-released cross-process
    # locks. Any number of publishers may hold a read transaction. The sweeper
    # never waits for a live publisher or renders while holding the business lock.
    root = Path(settings.data_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / ".publication-guard.sqlite", timeout=0 if cleanup else 10)) as db:
        try:
            # WAL does not exclude existing readers during BEGIN EXCLUSIVE.
            # Refuse an externally changed guard rather than reclaim active work.
            if db.execute("PRAGMA journal_mode").fetchone()[0] == "wal":
                if cleanup:
                    yield False
                    return
                raise ValueError("The publication guard requires SQLite rollback-journal mode")
            db.execute("BEGIN EXCLUSIVE" if cleanup else "BEGIN")
            db.execute("SELECT count(*) FROM sqlite_master").fetchone()
        except sqlite3.OperationalError as exc:
            if cleanup and getattr(exc, "sqlite_errorcode", 0) & 255 in (
                sqlite3.SQLITE_BUSY,
                sqlite3.SQLITE_LOCKED,
            ):
                yield False
                return
            raise
        yield True


def _directory(settings, project, pack):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", project) or not re.fullmatch(
        r"pack_[a-f0-9]{16}", pack
    ):
        raise ValueError("Invalid staged publication identity")
    path = Path(settings.data_root).resolve() / "projects" / project / "artifacts" / pack
    if path != path.resolve():
        raise ValueError("Refusing a symlinked publication path")
    return path


def _finish(factory, settings, pack):
    with factory.begin() as session, transaction(session, write=True) as (db, _):
        row = db.execute(
            "SELECT project_id,marker FROM app_pending_packs WHERE pack_id=?", (pack,)
        ).fetchone()
        if row is None:
            return
        project, nonce = row
        path = _directory(settings, project, pack)
        prefix = f"projects/{project}/artifacts/{pack}/"
        referenced = db.execute(
            "SELECT 1 FROM artifacts WHERE substr(storage_key,1,?)=? LIMIT 1", (len(prefix), prefix)
        ).fetchone()
        marker = path / MARKER
        if (
            marker.is_file()
            and not marker.is_symlink()
            and marker.stat().st_size == len(nonce)
            and marker.read_text() == nonce
        ):
            if referenced:
                marker.unlink()
            else:
                # We created this unique directory for this attempt, including its private marker.
                # No already-committed artifact anywhere in the catalog refers to its prefix.
                # Retain the ownership marker until the last byte has been removed:
                # a killed sweeper can safely resume partially finished cleanup.
                for entry in path.iterdir():
                    if entry == marker:
                        continue
                    if entry.is_dir() and not entry.is_symlink():
                        shutil.rmtree(entry)
                    else:
                        entry.unlink()
                marker.unlink()
                path.rmdir()
        elif path.is_dir() and not referenced and not any(path.iterdir()):
            # Death after mkdir but before writing the ownership marker.
            path.rmdir()
        # An unmarked nonempty or previously published directory is outside the sweeper's ownership.
        db.execute("DELETE FROM app_pending_packs WHERE pack_id=?", (pack,))


@contextmanager
def publication_pack(factory, settings, lease):
    with _guard(settings, cleanup=False):
        pack = new_id("pack")
        path = _directory(settings, lease.project_id, pack)
        nonce = secrets.token_hex(16)
        with factory.begin() as session, transaction(session, write=True) as (db, engine):
            engine.heartbeat(lease, lease_seconds=600)
            if path.exists():
                raise FileExistsError("A generated publication pack already exists")
            db.execute(
                "INSERT INTO app_pending_packs VALUES(?,?,?,?)",
                (pack, lease.project_id, lease.task_id, nonce),
            )
        try:
            path.mkdir(parents=True, exist_ok=False)
            with (path / MARKER).open("x") as marker:
                marker.write(nonce)
            yield pack
        finally:
            try:
                _finish(factory, settings, pack)
            except (OSError, ValueError, sqlite3.OperationalError, DatabaseUnavailable):
                # Filesystem trouble cannot reverse a committed publication.
                # Its durable registration stays available for the next tick.
                LOGGER.warning("Publication cleanup deferred; the staged pack remains journalled.")


def reconcile_publications(factory, settings):
    """Only inspect generated, explicitly journalled packs after every publisher releases its lock."""
    with factory() as session:
        candidates = (
            session.connection()
            .exec_driver_sql("SELECT pack_id FROM app_pending_packs ORDER BY rowid LIMIT 32")
            .all()
        )
    if not candidates:
        return
    with _guard(settings, cleanup=True) as acquired:
        if acquired:
            for (pack,) in candidates:
                try:
                    _finish(factory, settings, pack)
                except (ValueError, OSError, sqlite3.OperationalError, DatabaseUnavailable):
                    LOGGER.warning("Staged publication could not be reconciled; its files were retained.")
