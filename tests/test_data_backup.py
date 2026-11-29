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
