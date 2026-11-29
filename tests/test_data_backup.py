import pytest

from venturelab.backup import transfer


def test_restore_checks_artifacts_before_publishing_a_new_directory(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "report.pdf").write_bytes(b"original")
    (source / "session.secret").write_text("fixture")
    target = tmp_path / "snap"
    assert transfer(source, target)["verified_files"] == 1
    with pytest.raises(ValueError):
        transfer(source, target)
    (target / "report.pdf").write_bytes(b"changed")
    out = tmp_path / "restored"
    with pytest.raises(ValueError, match="checksum"):
        transfer(target, out, restore=True)
    assert not out.exists()


def test_restored_workbench_reopens_and_recomputes_the_golden_case(settings, tmp_path):
    import hashlib
    from decimal import Decimal
    from pathlib import Path

    from fastapi.testclient import TestClient

    from venturelab.api.app import create_app

    origin = {"Origin": "http://127.0.0.1:5173"}
    host = "http://127.0.0.1"
    with TestClient(create_app(settings, serve_frontend=False), base_url=host, headers=origin) as old:
        old.get("/api/session").raise_for_status()
        project = old.post("/api/demo/seed").json()["project_id"]
        route = f"/api/projects/{project}"
        detail = old.get(route).json()
        original = next(a for a in detail["artifacts"] if a["kind"] == "model_results")
        model = old.get(original["download_path"]).json()
    source = Path(settings.data_root)
    snapshot = tmp_path / "offline-backup"
    restored = tmp_path / "new-install"
    transfer(source, snapshot)
    source.rename(tmp_path / "retired-data")
    transfer(snapshot, restored, restore=True)
    new_settings = settings.model_copy(
        update={
            "data_root": str(restored),
            "app_db": str(restored / Path(settings.app_db).name),
            "session_secret_file": str(restored / "session.secret"),
        }
    )
    with TestClient(create_app(new_settings, serve_frontend=False), base_url=host, headers=origin) as new:
        new.get("/api/session").raise_for_status()
        assert new.get(route).json()["assumptions"] == detail["assumptions"]
        for artifact in detail["artifacts"]:
            downloaded = new.get(artifact["download_path"])
            downloaded.raise_for_status()
            assert hashlib.sha256(downloaded.content).hexdigest() == artifact["content_hash"]
        generated = new.post(route + "/finance/calculate", json={})
        generated.raise_for_status()
        latest = next(a for a in generated.json()["artifacts"] if a["kind"] == "model_results")
        recovered = new.get(latest["download_path"]).json()
        assert recovered["customer"] == model["customer"]
        assert recovered["vendor"] == model["vendor"]
        assert Decimal(recovered["customer"]["first_year_net_benefit_gbp"]) == Decimal("2400")
