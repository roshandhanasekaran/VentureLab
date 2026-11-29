"""Block outbound sockets for tests that must stay on the machine."""

import socket


class BlockedSocket(socket.socket):
    def connect(self, address):
        raise AssertionError(f"network blocked: connect {address}")

    def connect_ex(self, address):
        raise AssertionError(f"network blocked: connect_ex {address}")

    def sendto(self, data, *args):
        raise AssertionError("network blocked: sendto")


def install_network_block(monkeypatch) -> None:
    """Replace the socket class and the create_connection helper."""
    monkeypatch.setattr(socket, "socket", BlockedSocket)

    def blocked_create_connection(*_args, **_kwargs):
        raise AssertionError("network blocked: create_connection")

    monkeypatch.setattr(socket, "create_connection", blocked_create_connection)
