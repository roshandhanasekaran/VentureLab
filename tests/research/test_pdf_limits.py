"""Regression tests for the three PDF expansion bombs."""

from __future__ import annotations

import time
import zlib

from venturelab.pdfread import read_pdf


def _wrap(objects: dict[int, bytes]) -> bytes:
    pieces = [b"%PDF-1.4\n"]
    for number in sorted(objects):
        pieces.append(f"{number} 0 obj\n".encode() + objects[number] + b"\nendobj\n")
    pieces.append(b"%%EOF\n")
    return b"".join(pieces)


def test_flate_stream_stays_under_the_cap():
    stream = zlib.compress(b"\x00" * (4 * 1024 * 1024), 9)
    header = f"<< /Length {len(stream)} /Filter /FlateDecode >>".encode()
    document = _wrap(
        {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
            3: b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>",
            4: header + b"\nstream\n" + stream + b"\nendstream",
        }
    )
    started = time.monotonic()
    parsed = read_pdf(document)
    assert time.monotonic() - started < 2
    assert sum(len(page.text) for page in parsed.pages) < 2_000_000
    assert parsed.quality in {"partial", "uncertain"}


def test_repeated_page_references_are_read_once():
    kids = " ".join(["3 0 R"] * 500)
    document = _wrap(
        {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: f"<< /Type /Pages /Count 500 /Kids [{kids}] >>".encode(),
            3: b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>",
            4: b"<< /Length 44 >>\nstream\nBT (Heating demand fell at one site.) Tj ET\nendstream",
        }
    )
    started = time.monotonic()
    parsed = read_pdf(document)
    assert time.monotonic() - started < 2
    assert len(parsed.pages) == 1
    assert parsed.pages[0].text == "Heating demand fell at one site."


def test_unterminated_objects_are_not_copied_to_eof():
    blob = b"1 0 obj\n" * 300 + b"A" * 200_000
    started = time.monotonic()
    parsed = read_pdf(blob)
    assert time.monotonic() - started < 2
    assert parsed.pages == ()
    assert parsed.quality == "uncertain"
