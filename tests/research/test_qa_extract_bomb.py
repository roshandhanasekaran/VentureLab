"""QA-proposed: PDF FlateDecode must not expand without a cap."""

from __future__ import annotations

import zlib

from venturelab.research.extract import extract_visible_evidence


def _flate_pdf(uncompressed: bytes) -> bytes:
    stream = zlib.compress(uncompressed, 9)
    header = f"<< /Length {len(stream)} /Filter /FlateDecode >>".encode()
    return (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Count 1 /Kids [3 0 R] >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>\nendobj\n"
        b"4 0 obj\n" + header + b"\nstream\n" + stream + b"\nendstream\nendobj\n%%EOF\n"
    )


def test_flate_decompress_is_called_with_a_size_cap(monkeypatch):
    """A 65 KiB zeros stream currently inflates to 64 MiB via zlib.decompress(raw).

    decompress must be called with max_length (or an equivalent cap) at or below
    the default fetch limit of 2_000_000 bytes.
    """
    calls: list[tuple] = []
    real = zlib.decompress

    def wrapped(*args, **kwargs):
        calls.append((args, kwargs))
        return real(*args, **kwargs)

    monkeypatch.setattr(zlib, "decompress", wrapped)
    pdf = _flate_pdf(b"\x00" * (1 * 1024 * 1024))
    extract_visible_evidence(pdf, "application/pdf")
    assert calls, "FlateDecode stream was not decompressed"
    for args, kwargs in calls:
        cap = kwargs.get("max_length")
        if cap is None and len(args) >= 2:
            cap = args[1]
        assert cap is not None and 0 < cap <= 2_000_000, (
            f"uncapped zlib.decompress args={args} kwargs={kwargs}"
        )
