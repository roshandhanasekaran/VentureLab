"""Check exact source, assumption and model lineage through the public project API."""

import hashlib
import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from tests.api.test_golden_http import _customer, _vendor
from tests.api.test_project_evidence import post_source, project
from venturelab.review.history import RevisionRef, RevisionStore
from venturelab.services import project_revisions
from venturelab.storage import db as database
from venturelab.storage.orm import ArtifactRow, AssumptionRow, ProjectRow


def revision(client, base, ref):
    return client.get(f"{base}/revisions/{ref['record_id']}/{ref['version']}")


def test_captured_source_update_invalidates_original_model_and_deliverables(client):
    pid = project(client, "Finance")
    base = f"/api/projects/{pid}"
    pin = post_source(client, pid, "First meter bill.")["passages"][0]
    body = {"customer": _customer(), "vendor": _vendor(), "expected_version": 0, "evidence": [pin]}
    saved = client.post(base + "/assumptions", json=body)
    assert saved.status_code == 201, saved.text
    initial = saved.json()
    assert initial["evidence"] == [pin]
    aref = initial["revision_ref"]
    (source_ref,) = revision(client, base, aref).json()["dependencies"]
    assert source_ref["version"] == 1
    calc = client.post(base + "/finance/calculate", json={"assumption_version_id": initial["id"]})
    assert calc.status_code == 200, calc.text
    artifacts = {item["kind"]: item for item in calc.json()["artifacts"]}
    model_ref = artifacts["model_results"]["revision_ref"]
    model = revision(client, base, model_ref).json()
    assert model["dependencies"] == [aref]
    assert model["payload"]["model"] == calc.json()["model"]
    for kind in ("workbook", "report", "deck"):
        assert artifacts[kind]["dependencies"] == [model_ref]
        assert artifacts[kind]["freshness"] == "fresh"
    report = artifacts["report"]
    original_file = client.get(report["download_path"]).content
    assert hashlib.sha256(original_file).hexdigest() == report["content_hash"]
    updated = post_source(client, pid, "Corrected meter bill.")["passages"][0]
    historical = revision(client, base, report["revision_ref"]).json()
    assert historical["stale_inputs"] == [source_ref] and not historical["fresh"]
    assert revision(client, base, aref).json()["payload"]["evidence"] == [pin]
    other_base = "/api/projects/" + project(client, "Other")
    assert revision(client, other_base, model_ref).status_code == 404
    changed = {**body, "expected_version": 1}
    del changed["evidence"]
    assert client.post(base + "/assumptions", json=changed).status_code == 409
    assert len(client.get(base + "/assumptions").json()["assumptions"]) == 1
    new = client.post(base + "/assumptions", json={**changed, "evidence": [updated]})
    assert new.status_code == 201, new.text
    assert new.json()["revision_ref"] == {**aref, "version": 2}
    assert client.post(base + "/assumptions", json={**changed, "evidence": []}).status_code == 409
    assert client.post(base + "/assumptions", json={**changed, "expected_version": 2}).json()["evidence"] == [
        updated
    ]
    assert (
        client.post(base + "/assumptions", json={**changed, "expected_version": 3, "evidence": []}).json()[
            "evidence"
        ]
        == []
    )
    stale_calc = client.post(base + "/finance/calculate", json={"assumption_version_id": initial["id"]})
    assert stale_calc.status_code == 200, stale_calc.text
    assert all(row["freshness"] == "stale" for row in stale_calc.json()["artifacts"])
    assert client.get(report["download_path"]).content == original_file


def test_document_version_used_for_funding_assumption_remains_inspectable(client):
    base = "/api/projects/" + project(client, "Evidence")

    def upload(text):
        response = client.post(
            base + "/documents/text", json={"filename": "bill.md", "document_id": "meter", "text": text}
        )
        assert response.status_code == 201, response.text

    upload("The original bill.")
    pin = client.get(base + "/research/sources/meter/versions/1").json()["passages"][0]["source"]
    first = client.post(
        base + "/assumptions", json={"customer": _customer(), "vendor": _vendor(), "evidence": [pin]}
    )
    assert first.status_code == 201, first.text
    ref = first.json()["revision_ref"]
    upload("The amended bill.")
    old = revision(client, base, ref).json()
    assert old["stale_inputs"] == [{"record_id": "app:source:document:meter", "version": 1}]
    assert old["payload"]["evidence"] == [pin]


def test_failure_rolls_back_both_assumption_and_artifact_history(client, monkeypatch):
    base = "/api/projects/" + project(client, "Atomic")
    data = {"customer": _customer(), "vendor": _vendor()}
    original = project_revisions.store_assumption

    def fail_after_append(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("simulated interruption")

    monkeypatch.setattr(project_revisions, "store_assumption", fail_after_append)
    with pytest.raises(RuntimeError, match="simulated interruption"):
        client.post(base + "/assumptions", json=data)
    assert client.get(base + "/assumptions").json()["assumptions"] == []
    monkeypatch.setattr(project_revisions, "store_assumption", original)
    saved = client.post(base + "/assumptions", json=data)
    assert saved.json()["revision_ref"]["version"] == 1
    actual = project_revisions.store_artifact_batch

    def fail_after_pack(*args, **kwargs):
        actual(*args, **kwargs)
        raise RuntimeError("interrupted publication")

    monkeypatch.setattr(project_revisions, "store_artifact_batch", fail_after_pack)
    with pytest.raises(RuntimeError, match="interrupted publication"):
        client.post(base + "/finance/calculate", json={})
    with sqlite3.connect(client.app.state.settings.app_db) as db:
        assert db.execute("SELECT count(*) FROM artifacts").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM runs").fetchone()[0] == 0
        assert (
            db.execute(
                "SELECT count(*) FROM review_revisions WHERE record_id LIKE 'app:artifact:%'"
            ).fetchone()[0]
            == 0
        )


def test_v6_backfill_preserves_existing_calculations_and_artifact_hashes(settings):
    migrations = Path(database.__file__).parent / "migrations"
    config = Config(str(migrations / "alembic.ini"))
    config.set_main_option("script_location", str(migrations))
    config.set_main_option("sqlalchemy.url", database.sqlite_url(Path(settings.app_db)))
    Path(settings.app_db).parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(config, "0006")
    engine = database.make_engine(settings)
    with database.session_factory(engine)() as session:
        session.add(ProjectRow(id="project", name="Migrated", created_at="2025", updated_at="2025"))
        session.flush()
        for v in (1, 2):
            session.add(
                AssumptionRow(
                    id=f"input{v}",
                    project_id="project",
                    family_id="family",
                    version=v,
                    definition="Legacy",
                    customer_json={"price": v},
                    vendor_json={},
                    created_at="2025",
                )
            )
        for kind in ("model_results", "deck"):
            session.add(
                ArtifactRow(
                    id=kind,
                    project_id="project",
                    kind=kind,
                    filename=kind,
                    mime="text/plain",
                    storage_key=f"projects/project/old/{kind}",
                    content_hash="a" * 64,
                    assumption_version_id="input1",
                    created_at="2025",
                )
            )
        session.commit()
    command.upgrade(config, "head")
    store = RevisionStore(settings.app_db)
    assumed = RevisionRef("app:assumptions:family", 1)
    assert store.inspect("project", assumed)["payload"]["customer"] == {"price": 1}
    deck = store.inspect("project", RevisionRef("app:artifact:deck", 1))
    assert deck["payload"]["content_hash"] == "a" * 64
    assert deck["dependencies"] == (RevisionRef("app:artifact:model_results", 1),)
    assert deck["stale_inputs"] == [assumed]
    engine.dispose()


def test_calculation_and_workbook_follow_frozen_inputs_if_an_index_is_corrupt(client):
    import io
    import json

    from openpyxl import load_workbook

    pid = project(client, "Immutable source of numbers")
    base = f"/api/projects/{pid}"
    data = {"customer": _customer(), "vendor": _vendor()}
    initial = client.post(base + "/assumptions", json=data).json()
    # An out-of-band change to a read index must not reinterpret an admitted calculation.
    with sqlite3.connect(client.app.state.settings.app_db) as db:
        db.execute(
            "UPDATE assumptions SET customer_json=? WHERE id=?",
            (json.dumps(_customer(total_energy_bill_gbp="1000")), initial["id"]),
        )
    listed = client.get(base + "/assumptions").json()["assumptions"][0]
    assert listed["customer"]["total_energy_bill_gbp"] == "120000"
    calc = client.post(base + "/finance/calculate", json={"assumption_version_id": initial["id"]})
    assert calc.status_code == 200, calc.text
    pack = calc.json()
    assert float(pack["model"]["customer"]["gross_annual_saving_gbp"]) == 14400
    workbook = next(a for a in pack["artifacts"] if a["kind"] == "workbook")
    sheet = load_workbook(io.BytesIO(client.get(workbook["download_path"]).content), data_only=True)
    try:
        assert any(cell.value == 120000 for row in sheet["Inputs"] for cell in row)
    finally:
        sheet.close()


def test_fictional_source_marks_otherwise_unlabelled_inputs_and_exports(client, settings):
    from datetime import UTC, datetime

    from venturelab.research.capture import capture_fetched
    from venturelab.research.http import FetchedPage
    from venturelab.research.store import ResearchStore

    pid = project(client, "Mixed evidence")
    base = f"/api/projects/{pid}"
    url = "https://example.org/synthetic-meter"
    with ResearchStore(settings.app_db) as store:
        capture = capture_fetched(
            store,
            Path(settings.data_root),
            project_id=pid,
            fetched=FetchedPage(
                url, url, None, b"Simulated energy use.", "text/plain", "accessible", "Synthetic.", ()
            ),
            retrieved_at=datetime.now(UTC),
            source_type="curated_import",
            data_label="fixture",
        )
    pin = capture.chunks[0].source.model_dump(mode="json")
    data = {"customer": _customer(fictional=False), "vendor": _vendor(fictional=False), "evidence": [pin]}
    initial = client.post(base + "/assumptions", json=data)
    assert initial.status_code == 201, initial.text
    assert initial.json()["fictional"] and initial.json()["data_class"] == "fixture"
    calc = client.post(base + "/finance/calculate", json={})
    assert calc.status_code == 200, calc.text
    assert calc.json()["model"]["fictional"] and all(a["fictional"] for a in calc.json()["artifacts"])


def test_draining_older_queued_finance_run_keeps_the_admitted_price(client, settings):
    from venturelab.services import operations as ops
    from venturelab.storage.orm import JobRow, TaskRow
    from venturelab.util import utcnow

    pid = project(client, "Migrated worker")
    base = f"/api/projects/{pid}"
    original = client.post(base + "/assumptions", json={"customer": _customer(), "vendor": _vendor()}).json()
    with client.app.state.session_factory() as session:
        parent = ops.get_project(session, pid)
        run = ops._open_run(
            session,
            settings,
            parent,
            mode="fixture",
            workflow="example",
            title="Historical",
            assumption_id=original["id"],
        )
        session.flush()
        now = utcnow()
        task = TaskRow(
            id="old-finance",
            project_id=pid,
            run_id=run.id,
            role="Financial Analyst",
            skill="customer-and-venture-finance",
            objective="Calculate the frozen model.",
            status="queued",
            input_manifest_hash="f" * 64,
            created_at=now,
            updated_at=now,
        )
        session.add(task)
        session.flush()
        session.add(
            JobRow(
                id="legacy-finance-job",
                kind="execute_task",
                payload_json={"task_id": task.id},
                status="queued",
                run_id=run.id,
                task_id=task.id,
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()
    edit = client.post(
        base + "/assumptions", json={"customer": _customer(total_energy_bill_gbp="1000"), "vendor": _vendor()}
    )
    assert edit.status_code == 201, edit.text
    tick = client.post("/api/worker/tick")
    assert tick.status_code == 200, tick.text
    records = client.get(base).json()["artifacts"]
    model = next(a for a in records if a["kind"] == "model_results")
    assert model["assumption_version_id"] == original["id"] and model["freshness"] == "stale"
    assert float(client.get(model["download_path"]).json()["customer"]["gross_annual_saving_gbp"]) == 14400
