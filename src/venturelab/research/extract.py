"""Extract visible text with stable locators.

HTML script and style contents are omitted. PDF support reads literal strings
from page content streams, including a simple FlateDecode stream. Docling is
not installed and is not run. Nothing in the document is executed.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Literal

_MAX_PASSAGES = 40
_MAX_PASSAGE_CHARS = 8_000
_SKIP_TAGS = {"script", "style", "noscript", "template"}
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_CHARSETS = {"utf-8", "utf8", "iso-8859-1", "latin-1", "us-ascii"}


@dataclass(frozen=True)
class ExtractedPassage:
    locator: str
    text: str
    quality: Literal["complete", "partial", "uncertain"]


@dataclass(frozen=True)
class ExtractedLink:
    href: str
    anchor: str


@dataclass(frozen=True)
class Extraction:
    title: str | None
    passages: tuple[ExtractedPassage, ...]
    links: tuple[ExtractedLink, ...]
    quality: Literal["complete", "partial", "uncertain"]
    note: str


def extraction_capabilities() -> dict[str, str]:
    """Report extractors that this process can actually run."""
    return {
        "html": "available",
        "plain_text": "available",
        "pdf_literal": "available",
        "pypdf": "unverified",
        "docling": "unverified",
    }


def extract_visible_evidence(body: bytes, content_type: str = "") -> Extraction:
    """Extract passages from a document. The bytes are not executed."""
    media = _media(content_type)
    if body.startswith(b"%PDF") or media == "application/pdf":
        return _extract_pdf(body)
    if media in {"text/html", "application/xhtml+xml"} or body.lstrip().startswith((b"<", b"<!")):
        return _extract_html(body, content_type)
    if media.startswith("text/") or media == "application/json":
        return _extract_text(_decode(body, content_type))
    if b"\x00" in body[:1024]:
        return Extraction(
            None, (), (), "uncertain", "no text extractor for this file type; Docling was not run"
        )
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return Extraction(
            None, (), (), "uncertain", "no text extractor for this file type; Docling was not run"
        )
    return _extract_text(text)


def _media(content_type: str) -> str:
    return content_type.split(";", 1)[0].strip().lower()


def _decode(body: bytes, content_type: str) -> str:
    match = re.search(r"charset=([A-Za-z0-9._-]+)", content_type, re.IGNORECASE)
    charset = "utf-8"
    if match and match.group(1).lower() in _CHARSETS:
        charset = match.group(1)
    return body.decode(charset, errors="replace")


def _finish(
    blocks: list[tuple[str, str]], links: tuple[ExtractedLink, ...], title: str | None, note: str
) -> Extraction:
    counts: dict[str, int] = {}
    passages: list[ExtractedPassage] = []
    truncated = False
    for locator, text in blocks:
        cleaned = " ".join(text.split())
        if not cleaned:
            continue
        if len(passages) >= _MAX_PASSAGES:
            truncated = True
            break
        quality: Literal["complete", "partial"] = "complete"
        if len(cleaned) > _MAX_PASSAGE_CHARS:
            cleaned = cleaned[:_MAX_PASSAGE_CHARS]
            truncated = True
            quality = "partial"
        counts[locator] = counts.get(locator, 0) + 1
        passages.append(ExtractedPassage(f"{locator}#{counts[locator]}", cleaned, quality))
    if not passages:
        return Extraction(title, (), links, "uncertain", note or "no visible text extracted")
    if truncated or any(item.quality != "complete" for item in passages):
        return Extraction(
            title,
            tuple(passages),
            links,
            "partial",
            note or "response text was truncated to the passage limit",
        )
    return Extraction(title, tuple(passages), links, "complete", note)


class _HTMLEvidence(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: str | None = None
        self.blocks: list[tuple[str, str]] = []
        self.links: list[ExtractedLink] = []
        self._skip = 0
        self._in_title = False
        self._title_parts: list[str] = []
        self._stack: list[tuple[int, str]] = []
        self._pending_level: int | None = None
        self._buffer: list[str] = []
        self._href: str | None = None
        self._anchor: list[str] | None = None
        self._table = 0
        self._cell: list[str] | None = None
        self._row: list[str] = []
        self._rows: list[str] = []
        self._table_index = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        name = tag.lower()
        attributes = {key.lower(): (value or "") for key, value in attrs if key}
        if name in _SKIP_TAGS:
            self._skip += 1
            return
        if self._skip:
            return
        if name == "title":
            self._in_title = True
            self._title_parts = []
        if name in _HEADINGS:
            self._flush()
            level = int(name[1])
            while self._stack and self._stack[-1][0] >= level:
                self._stack.pop()
            self._pending_level = level
        if name == "table":
            self._flush()
            self._table += 1
            self._rows = []
        if name == "tr" and self._table:
            self._row = []
        if name in {"td", "th"} and self._table:
            self._cell = []
        if name == "a":
            href = attributes.get("href", "")
            scheme = href.split(":", 1)[0].lower() if ":" in href else ""
            if href and scheme not in {"javascript", "data", "mailto"}:
                self._href = href
                self._anchor = []

    def handle_endtag(self, tag: str) -> None:
        name = tag.lower()
        if name in _SKIP_TAGS and self._skip:
            self._skip -= 1
            return
        if self._skip:
            return
        if name == "title":
            self._in_title = False
            self.title = " ".join("".join(self._title_parts).split()) or None
        if name in _HEADINGS:
            self._pending_level = None
            self._flush()
        if name in {"p", "li", "blockquote"}:
            self._flush()
        if name in {"td", "th"} and self._cell is not None:
            cell = " ".join("".join(self._cell).split())
            if cell:
                self._row.append(cell)
            self._cell = None
        if name == "tr" and self._table and self._row:
            self._rows.append(" | ".join(self._row))
            self._row = []
        if name == "table" and self._table:
            self._table_index += 1
            text = " ".join(row for row in self._rows if row)
            if text:
                self.blocks.append((f"table: {self._table_index}", text))
            self._table -= 1
            self._rows = []
        if name == "a" and self._href is not None and self._anchor is not None:
            self.links.append(ExtractedLink(self._href, " ".join("".join(self._anchor).split())))
            self._href = None
            self._anchor = None

    def handle_data(self, data: str) -> None:
        if self._skip or not data:
            return
        if self._in_title:
            self._title_parts.append(data)
        if self._pending_level is not None and data.strip():
            self._stack.append((self._pending_level, " ".join(data.split())))
            self._pending_level = None
        if self._cell is not None:
            self._cell.append(data)
        elif self._table == 0:
            self._buffer.append(data)
        if self._anchor is not None:
            self._anchor.append(data)

    def handle_startendtag(self, tag: str, attrs) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def _section(self) -> str:
        if not self._stack:
            return "section: document"
        return "section: " + " > ".join(text for _, text in self._stack)

    def _flush(self) -> None:
        cleaned = " ".join("".join(self._buffer).split())
        self._buffer = []
        if cleaned:
            self.blocks.append((self._section(), cleaned))

    def close_document(self) -> None:
        self._flush()


def _extract_html(body: bytes, content_type: str) -> Extraction:
    parser = _HTMLEvidence()
    parser.feed(_decode(body, content_type))
    parser.close()
    parser.close_document()
    return _finish(parser.blocks, tuple(parser.links), parser.title, "visible HTML text")


def _extract_text(text: str) -> Extraction:
    blocks = [
        (f"text: {index}", paragraph)
        for index, paragraph in enumerate(re.split(r"\n\s*\n", text), start=1)
        if paragraph.strip()
    ]
    return _finish(blocks, (), None, "plain text")


_OBJ_START = re.compile(rb"(\d+)\s+\d+\s+obj\b")


def _object_bodies(data: bytes) -> dict[int, bytes]:
    bodies: dict[int, bytes] = {}
    for match in _OBJ_START.finditer(data):
        cursor = match.end()
        bodies[int(match.group(1))] = data[cursor : _object_end(data, cursor)]
    return bodies


def _object_end(data: bytes, cursor: int) -> int:
    while cursor < len(data):
        stream_at = data.find(b"stream", cursor)
        endobj_at = data.find(b"endobj", cursor)
        if endobj_at < 0:
            return len(data)
        if stream_at < 0 or endobj_at < stream_at:
            return endobj_at
        line_end = data.find(b"\n", stream_at)
        if line_end < 0:
            return len(data)
        end_stream = data.find(b"endstream", line_end + 1)
        if end_stream < 0:
            return len(data)
        cursor = end_stream + len(b"endstream")
    return len(data)


def _stream_bytes(obj: bytes) -> bytes | None:
    match = re.search(rb"stream\r?\n(.*)endstream", obj, re.DOTALL)
    if not match:
        return b""
    raw = match.group(1)
    if raw.endswith(b"\r\n"):
        raw = raw[:-2]
    elif raw.endswith(b"\n"):
        raw = raw[:-1]
    if b"/FlateDecode" in obj.split(b"stream", 1)[0]:
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return None
    return raw


def _pdf_literals(stream: bytes) -> list[str]:
    texts: list[str] = []
    index = 0
    while index < len(stream):
        current = stream[index]
        if current == ord("("):
            literal, index = _read_literal(stream, index + 1)
            if literal:
                texts.append(literal)
        elif current == ord("<") and (index + 1 >= len(stream) or stream[index + 1] != ord("<")):
            literal, index = _read_hex(stream, index + 1)
            if literal:
                texts.append(literal)
        else:
            index += 1
    return texts


def _read_literal(stream: bytes, index: int) -> tuple[str, int]:
    chars: list[str] = []
    while index < len(stream):
        current = stream[index]
        index += 1
        if current == ord("\\"):
            if index >= len(stream):
                break
            escaped = stream[index]
            index += 1
            mapping = {
                ord("n"): "\n",
                ord("r"): "\r",
                ord("t"): "\t",
                ord("("): "(",
                ord(")"): ")",
                ord("\\"): "\\",
            }
            chars.append(mapping.get(escaped, chr(escaped)))
            continue
        if current == ord(")"):
            break
        chars.append(chr(current) if current < 128 else "?")
    return "".join(chars), index


def _read_hex(stream: bytes, index: int) -> tuple[str, int]:
    start = index
    while index < len(stream) and stream[index] != ord(">"):
        index += 1
    raw = stream[start:index]
    index += 1
    try:
        return bytes.fromhex(raw.decode("ascii")).decode("latin-1"), index
    except ValueError:
        return "", index


def _bracket(body: bytes, marker: bytes) -> bytes:
    start = body.find(marker)
    if start < 0:
        return b""
    bracket = body.find(b"[", start)
    if bracket < 0 or bracket > start + len(marker) + 8:
        return body[start : start + 80]
    end = body.find(b"]", bracket)
    return body[bracket : end + 1 if end >= 0 else bracket + 1]


def _page_content_ids(bodies: dict[int, bytes]) -> list[list[int]]:
    pages_body = next((body for body in bodies.values() if re.search(rb"/Type\s*/Pages\b", body)), b"")
    kids = [int(item) for item in re.findall(rb"(\d+)\s+0\s+R", _bracket(pages_body, b"/Kids"))]
    page_ids = kids or [number for number, body in bodies.items() if re.search(rb"/Type\s*/Page\b", body)]
    contents: list[list[int]] = []
    for page_id in page_ids:
        body = bodies.get(page_id, b"")
        array = _bracket(body, b"/Contents")
        refs = (
            re.findall(rb"(\d+)\s+0\s+R", array) if array else re.findall(rb"/Contents\s+(\d+)\s+0\s+R", body)
        )
        contents.append([int(item) for item in refs])
    return contents


def _extract_pdf(body: bytes) -> Extraction:
    bodies = _object_bodies(body)
    pages = _page_content_ids(bodies)
    blocks: list[tuple[str, str]] = []
    failed = False
    for number, content_ids in enumerate(pages, start=1):
        literals: list[str] = []
        for content_id in content_ids:
            stream = _stream_bytes(bodies.get(content_id, b""))
            if stream is None:
                failed = True
                continue
            literals.extend(_pdf_literals(stream))
        text = " ".join(item for item in literals if item.strip())
        if text.strip():
            blocks.append((f"p. {number}", text))
    note = (
        "a PDF stream could not be decoded; Docling was not run"
        if failed
        else ("literal text from the PDF content stream; Docling was not run")
    )
    extraction = _finish(blocks, (), None, note)
    if failed and extraction.passages:
        partial = tuple(ExtractedPassage(item.locator, item.text, "partial") for item in extraction.passages)
        return Extraction(None, partial, (), "partial", note)
    if not extraction.passages:
        return Extraction(
            None,
            (),
            (),
            "uncertain",
            "no extractable text; scanned documents need Docling, which was not run",
        )
    return extraction
