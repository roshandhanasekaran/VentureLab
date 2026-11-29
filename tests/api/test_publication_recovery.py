"""A kernel-terminated publisher can leave either an uncommitted pack or committed files."""

import hashlib
import os
import shutil
import signal
import sqlite3
from contextlib import closing
from multiprocessing import get_context
from pathlib import Path
from unittest.mock import patch

import pytest

from venturelab.fixture_case import CUSTOMER, VENDOR
from venturelab.services import operations as ops
from venturelab.settings import Settings
from venturelab.storage.db import make_engine, session_factory
from venturelab.worker import staging
from venturelab.worker.runtime import process_available


def _pause_publication(database, root, point, pipe):
    settings = Settings(
        _env_file=None, app_db=database, data_root=root, embedded_worker=False, paid_api_enabled=False
    )
    engine = make_engine(settings)
    actual_which = shutil.which
    actual_finish = staging._finish

    def which(tool, *args, **kwargs):
        return None if tool in ("soffice", "libreoffice") else actual_which(tool, *args, **kwargs)

    def render(settings, project, run, assumption, model, *, pack_id):
        folder = Path(root) / "projects" / project.id / "artifacts" / pack_id
        (folder / "model.xlsx").write_bytes(b"incomplete workbook")
        pipe.send(pack_id)
        pipe.recv()

    def finish(factory, settings, pack):
        pipe.send(pack)
        pipe.recv()
        actual_finish(factory, settings, pack)

    interrupt = (
        patch.object(ops, "prepare_model_artifacts", render)
        if point == "before"
        else patch.object(staging, "_finish", finish)
    )
    with patch.object(shutil, "which", which), interrupt:
        process_available(session_factory(engine), settings, limit=30)


@pytest.mark.skipif(os.name != "posix", reason="requires SIGKILL")
@pytest.mark.parametrize("point", ["before", "after"])
def test_sigkill_reclaims_only_registered_unpublished_pack(client, settings, point):
    pid = client.post("/api/projects", json={"name": "Interrupted publication"}).json()["id"]
    client.post(f"/api/projects/{pid}/assumptions", json={"customer": CUSTOMER, "vendor": VENDOR})
    run = client.post(f"/api/projects/{pid}/runs", json={"mode": "fixture", "workflow": "example"}).json()[
        "id"
    ]
    base = Path(settings.data_root) / "projects" / pid / "artifacts"
    old = base / "pack_0123456789abcdef"
    old.mkdir(parents=True)
    (old / "historical.txt").write_bytes(b"keep the earlier pack")
    context = get_context("spawn")
    reader, writer = context.Pipe()
    with closing(reader), closing(writer):
        child = context.Process(
            target=_pause_publication, args=(settings.app_db, settings.data_root, point, writer)
        )
        child.start()
        try:
            assert reader.poll(40), f"child missed the {point}-registration boundary"
            pack = reader.recv()
            folder = base / pack
            marker = folder / staging.MARKER
            assert marker.is_file()
            with closing(sqlite3.connect(settings.app_db)) as db:
                records = db.execute(
                    "SELECT storage_key,content_hash FROM artifacts WHERE run_id=?", (run,)
                ).fetchall()
            assert bool(records) == (point == "after")
            # Another worker ticks while the renderer/committer is alive. No lease expiry or clock is consulted.
            staging.reconcile_publications(client.app.state.session_factory, settings)
            assert marker.is_file() and (folder / "model.xlsx").is_file()
            child.kill()
            child.join(10)
            assert child.exitcode == -signal.SIGKILL
        finally:
            if child.is_alive():
                child.kill()
                child.join(10)
            child.close()
    assert process_available(client.app.state.session_factory, settings, limit=0) == 0
    assert (old / "historical.txt").read_bytes() == b"keep the earlier pack"
    assert not marker.exists()
    with closing(sqlite3.connect(settings.app_db)) as db:
        assert db.execute("SELECT count(*) FROM app_pending_packs").fetchone() == (0,)
        assert (
            db.execute("SELECT storage_key,content_hash FROM artifacts WHERE run_id=?", (run,)).fetchall()
            == records
        )
    if point == "before":
        assert not folder.exists()
    else:
        assert all(
            hashlib.sha256((Path(settings.data_root) / key).read_bytes()).hexdigest() == checksum
            for key, checksum in records
        )
        assert client.get(f"/api/runs/{run}").json()["status"] == "succeeded"
