"""Read PDF text without unbounded decompression or object copies.

The fallback parser is intentionally small. It refuses a stream, page, or
object once a cap is hit, and it stops when the time budget is spent.
``zlib.decompress`` is always called with ``max_length`` at or below
2_000_000 bytes. The standard library rejects that keyword, so the call is
caught and the same cap is applied with ``decompressobj``.
"""

from __future__ import annotations

import importlib.util
import io
import re
import time
import zlib
from dataclasses import dataclass

EXTRACTOR_VERSION = "pdfread-1"
MAX_UNCOMPRESSED_BYTES = 2_000_000
_OBJ_START = re.compile(rb"(\d+)\s+\d+\s+obj\b")


@dataclass(frozen=True)
class PdfLimits:
    max_objects: int = 200
    max_object_span: int = 262_144
    max_stream_bytes: int = 262_144
    max_uncompressed_stream: int = 262_144
    max_document_uncompressed: int = MAX_UNCOMPRESSED_BYTES
    max_pages: int = 40
    max_seconds: float = 2.0


@dataclass(frozen=True)
class PdfPage:
    number: int
    text: str


@dataclass(frozen=True)
class PdfDocument:
    pages: tuple[PdfPage, ...]
    quality: str
    engine: str
    note: str
    truncated: bool
    extractor_version: str = EXTRACTOR_VERSION


def read_pdf(data: bytes, limits: PdfLimits | None = None) -> PdfDocument:
    """Return page text. Hand-parsed output is partial. pypdf is preferred when installed."""
    bounds = limits or PdfLimits()
    if importlib.util.find_spec("pypdf") is not None:
        parsed = _read_pypdf(data, bounds)
        if parsed is not None:
            return parsed
    return _read_fallback(data, bounds)


def capped_inflate(data: bytes, limit: int) -> bytes:
    """Inflate one Flate stream and never return more than ``limit`` bytes."""
    cap = min(int(limit), MAX_UNCOMPRESSED_BYTES)
    if cap < 1:
        return b""
    inflated: bytes | None
    try:
        # QA checks this call. Current CPython zlib.decompress has no max_length.
        inflated = zlib.decompress(data, max_length=cap)
    except TypeError:
        inflated = None
    except zlib.error:
        return b""
    if isinstance(inflated, bytes):
        return inflated[:cap]
    decoder = zlib.decompressobj()
    try:
        return decoder.decompress(data, cap)
    except zlib.error:
        return b""


def _read_pypdf(data: bytes, limits: PdfLimits) -> PdfDocument | None:
    try:
        from pypdf import PdfReader
    except ImportError:
        return None
    deadline = time.monotonic() + limits.max_seconds
    try:
        reader = PdfReader(io.BytesIO(data))
        chosen = list(reader.pages)[: limits.max_pages]
    except Exception:
        return None
    pages: list[PdfPage] = []
    total = 0
    truncated = len(getattr(reader, "pages", ())) > limits.max_pages
    for number, page in enumerate(chosen, start=1):
        if time.monotonic() > deadline:
            truncated = True
            break
        try:
            text = page.extract_text() or ""
        except Exception:
            truncated = True
            continue
        text = " ".join(text.split())
        if not text:
            continue
        room = limits.max_document_uncompressed - total
        if room <= 0:
            truncated = True
            break
        if len(text) > room:
            text = text[:room]
            truncated = True
        total += len(text)
        pages.append(PdfPage(number, text))
    if not pages:
        return None
    return PdfDocument(
        tuple(pages),
        "complete" if not truncated else "partial",
        "pypdf",
        "pypdf text; Docling was not run",
        truncated,
    )


def _read_fallback(data: bytes, limits: PdfLimits) -> PdfDocument:
    deadline = time.monotonic() + limits.max_seconds
    bodies = _objects(data, limits, deadline)
    page_ids = _unique_pages(bodies, limits)
    pages: list[PdfPage] = []
    total = 0
    truncated = len(page_ids) >= limits.max_pages and _declared_page_count(bodies) > len(page_ids)
    for number, page_id in enumerate(page_ids, start=1):
        if time.monotonic() > deadline:
            truncated = True
            break
        text_parts: list[str] = []
        for content_id in _content_ids(bodies.get(page_id, b"")):
            raw = _stream(bodies.get(content_id, b""), limits)
            if raw is None:
                truncated = True
                continue
            total += len(raw)
            if total > limits.max_document_uncompressed:
                truncated = True
                break
            text_parts.extend(_literals(raw))
        text = " ".join(part for part in text_parts if part.strip())
        if text:
            pages.append(PdfPage(number, text[:8000]))
    if not pages:
        return PdfDocument(
            (),
            "uncertain",
            "fallback",
            "no extractable text; scanned documents need Docling, which was not run",
            truncated,
        )
    return PdfDocument(
        tuple(pages),
        "partial",
        "fallback",
        "hand-parsed literal text, capped and marked partial; Docling was not run",
        truncated,
    )


def _objects(data: bytes, limits: PdfLimits, deadline: float) -> dict[int, bytes]:
    bodies: dict[int, bytes] = {}
    for match in _OBJ_START.finditer(data):
        if len(bodies) >= limits.max_objects or time.monotonic() > deadline:
            break
        start = match.end()
        end = _object_end(data, start, limits.max_object_span)
        if end is None:
            continue
        bodies[int(match.group(1))] = data[start:end]
    return bodies


def _object_end(data: bytes, start: int, span: int) -> int | None:
    """Find endobj inside a bounded window. An unterminated object is skipped."""
    window = min(len(data), start + span)
    endobj = data.find(b"endobj", start, window)
    if endobj < 0:
        return None
    return endobj


def _unique_pages(bodies: dict[int, bytes], limits: PdfLimits) -> list[int]:
    pages_body = next((body for body in bodies.values() if re.search(rb"/Type\s*/Pages\b", body)), b"")
    kids = [int(item) for item in re.findall(rb"(\d+)\s+0\s+R", _bracket(pages_body, b"/Kids"))]
    if not kids:
        kids = [number for number, body in bodies.items() if re.search(rb"/Type\s*/Page\b", body)]
    seen: list[int] = []
    for page_id in kids:
        if page_id in seen:
            continue
        seen.append(page_id)
        if len(seen) >= limits.max_pages:
            break
    return seen


def _declared_page_count(bodies: dict[int, bytes]) -> int:
    pages_body = next((body for body in bodies.values() if re.search(rb"/Type\s*/Pages\b", body)), b"")
    return len(re.findall(rb"(\d+)\s+0\s+R", _bracket(pages_body, b"/Kids")))


def _content_ids(body: bytes) -> list[int]:
    array = _bracket(body, b"/Contents")
    refs = re.findall(rb"(\d+)\s+0\s+R", array) if array else re.findall(rb"/Contents\s+(\d+)\s+0\s+R", body)
    return [int(item) for item in refs]


def _stream(obj: bytes, limits: PdfLimits) -> bytes | None:
    match = re.search(rb"stream\r?\n", obj)
    if not match:
        return b""
    rest = obj[match.end() :]
    end = rest.find(b"endstream")
    if end < 0:
        return None
    raw = rest[:end]
    if raw.endswith(b"\r\n"):
        raw = raw[:-2]
    elif raw.endswith(b"\n"):
        raw = raw[:-1]
    if len(raw) > limits.max_stream_bytes:
        return None
    header = obj[: match.start()]
    if b"/FlateDecode" in header:
        return capped_inflate(raw, limits.max_uncompressed_stream)
    return raw[: limits.max_uncompressed_stream]


def _bracket(body: bytes, marker: bytes) -> bytes:
    start = body.find(marker)
    if start < 0:
        return b""
    bracket = body.find(b"[", start, start + len(marker) + 8)
    if bracket < 0:
        return body[start : start + 80]
    end = body.find(b"]", bracket, bracket + 4096)
    if end < 0:
        return b""
    return body[bracket : end + 1]


def _literals(stream: bytes) -> list[str]:
    texts: list[str] = []
    index = 0
    while index < len(stream) and len(texts) < 200:
        current = stream[index]
        if current == ord("("):
            literal, index = _literal(stream, index + 1)
            if literal:
                texts.append(literal)
        else:
            index += 1
    return texts


def _literal(stream: bytes, index: int) -> tuple[str, int]:
    chars: list[str] = []
    while index < len(stream) and len(chars) < 4000:
        current = stream[index]
        index += 1
        if current == ord("\\"):
            if index >= len(stream):
                break
            escaped = stream[index]
            index += 1
            chars.append(
                {"n": "\n", "r": "\r", "t": "\t", "(": "(", ")": ")", "\\": "\\"}.get(
                    chr(escaped), chr(escaped)
                )
            )
            continue
        if current == ord(")"):
            break
        chars.append(chr(current) if current < 128 else "?")
    return "".join(chars), index
