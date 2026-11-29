"""Fixtures shared by VentureLab tests in this directory."""

import importlib.util
from pathlib import Path

import pytest


def _network_block():
    path = Path(__file__).resolve().parent / "network_block.py"
    spec = importlib.util.spec_from_file_location("venturelab_test_network_block", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("network block helper is missing")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def block_network(monkeypatch):
    """Refuse socket connections, including direct connect and create_connection."""
    _network_block().install_network_block(monkeypatch)
