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
    caps = []
    make_decoder = zlib.decompressobj

    class MeasuredDecoder:
        def __init__(self):
            self.decoder = make_decoder()

        def decompress(self, data, max_length=0):
            caps.append(max_length)
            return self.decoder.decompress(data, max_length)

        def __getattr__(self, field):
            return getattr(self.decoder, field)

    monkeypatch.setattr(zlib, "decompressobj", MeasuredDecoder)
    pdf = _flate_pdf(b"\x00" * (1024 * 1024))
    extract_visible_evidence(pdf, "application/pdf")
    assert caps and all(0 < cap <= 2_000_000 for cap in caps)
