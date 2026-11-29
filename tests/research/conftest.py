"""Default research tests must not open a socket."""

from __future__ import annotations

import socket

import pytest


@pytest.fixture(autouse=True)
def block_network(request, monkeypatch):
    name = request.module.__name__
    if name.endswith("test_live_opt_in") or name.endswith("test_qa_ssrf_timeout"):
        yield
        return

    def fail(*_args, **_kwargs):
        raise AssertionError("a default research test tried to use the network")

    monkeypatch.setattr(socket, "create_connection", fail)
    monkeypatch.setattr(socket, "getaddrinfo", fail)
    monkeypatch.setattr(socket, "socket", fail)
    yield
