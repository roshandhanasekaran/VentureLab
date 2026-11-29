"""Offline backups of the local data directory, including SQLite WAL commits."""

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

MANIFEST = "venturelab-backup.json"


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _files(root):
    files = {}
    for path in root.rglob("*"):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Backup directories must contain only regular files and directories")
        if path.is_file():
            files[path.relative_to(root).as_posix()] = path
    return files


def transfer(source: Path, destination: Path, *, restore=False, session_secret: Path | None = None):
    """Publish a verified snapshot in a new directory. Stop application writers first."""
    source = source.resolve(strict=True)
    dest = destination.absolute()
    if not source.is_dir() or dest.exists() or dest.is_symlink() or dest.resolve().is_relative_to(source):
        raise ValueError("Choose an existing data directory and a new destination outside it")
    files = _files(source)
    manifest = {}
    if restore:
        metadata = json.loads(files.pop(MANIFEST).read_text())
        manifest = metadata["files"]
        if metadata["schema_version"] != 1 or not isinstance(manifest, dict) or set(files) != set(manifest):
            raise ValueError("Backup manifest does not match its files")
    elif MANIFEST in files:
        raise ValueError("The source already contains a backup manifest")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        stage = Path(folder) / "snapshot"
        stage.mkdir(mode=0o700)
        for name, path in sorted(files.items()):
            if not restore and (path == session_secret or path.name in {"session.secret", ".env"}):
                continue
            if not restore and any(
                name.endswith(suffix) and name[: -len(suffix)] in files
                for suffix in ("-wal", "-shm", "-journal")
            ):
                continue
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with path.open("rb") as handle:
                database = handle.read(16) == b"SQLite format 3\x00"
            if database and not restore:
                with (
                    closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as original,
                    closing(sqlite3.connect(target)) as copied,
                ):
                    original.backup(copied)
                    copied.execute("PRAGMA journal_mode=DELETE")
            else:
                shutil.copyfile(path, target)
            if database:
                with closing(sqlite3.connect(target.as_uri() + "?immutable=1", uri=True)) as copied:
                    if copied.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                        raise ValueError("Backup database failed its integrity check")
            checksum = _digest(target)
            if restore and checksum != manifest[name]:
                raise ValueError("Backup checksum mismatch")
            manifest[name] = checksum
        if not restore:
            (stage / MANIFEST).write_text(json.dumps({"schema_version": 1, "files": manifest}, indent=2))
        # Reserve the destination name before publishing so concurrent transfers cannot replace a snapshot.
        dest.mkdir(mode=0o700)
        try:
            os.replace(stage, dest)
        except OSError:
            dest.rmdir()
            raise
    return {"destination": str(dest), "verified_files": len(manifest)}
