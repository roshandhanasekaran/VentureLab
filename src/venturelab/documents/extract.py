"""Extract text and tables without claiming structure the parser did not see.

Plain text, Markdown, and CSV keep page, heading, and table-cell locators.
Uploads and fetched PDFs use extract_bounded_pdf. Offline callers of extract_document
can use an installed Docling or pypdf backend.
Neither library is downloaded here. The bounded FlateDecode reader is the fallback.
It does not recover PDF tables, scans, or encrypted files.
"""

import importlib.util
import re
import zlib
from dataclasses import dataclass
from typing import Literal

MAX_PDF_STREAM = 2_000_000
MAX_PDF_INFLATED_TOTAL = 8_000_000
MAX_PDF_STREAMS = 128
MAX_PDF_OBJECTS = 2_000
_OBJ_HEADER = re.compile(rb"(\d+)\s+\d+\s+obj\b")

Category = Literal[
    "course_requirements",
    "academic_methods",
    "project_inventor",
    "external_intelligence",
    "working_assumptions",
]
Quality = Literal["complete", "partial", "uncertain"]


class DocumentRejected(ValueError):
    """The bytes are unusable. Nothing from them should be treated as read."""


@dataclass(frozen=True)
class ChunkDraft:
    locator: str
    page: int
    section: str | None
    heading: str | None
    table_id: str | None
    row_index: int | None
    column: str | None
    unit: str | None
    text: str
    extraction_quality: Quality


@dataclass(frozen=True)
class Extraction:
    media_type: str
    status: Literal["extracted", "unsupported"]
    capability_note: str
    chunks: tuple[ChunkDraft, ...]


def extraction_capability() -> dict[str, object]:
    """What this process can actually extract. Import checks do not download models."""
    docling = _pdf_backend_installed("docling")
    pypdf = _pdf_backend_installed("pypdf")
    return {
        "pypdf_installed": pypdf,
        "docling_installed": docling,
        "active_pdf_extractor": "limited_text",
        "pdf_fallback": "limited_text",
        "plain_text": True,
        "markdown_tables": True,
        "csv_tables": True,
        "pdf_tables": False,
        "scanned_documents": False,
        "embeddings": False,
        "index": "sqlite_fts5",
        "network_used": False,
    }


def _pdf_backend_installed(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _active_pdf_backend() -> str:
    for name in ("docling", "pypdf"):
        if _pdf_backend_installed(name):
            return name
    return "limited_text"


def extract_document(data: bytes, media_type: str) -> Extraction:
    """Extract chunks from one in-memory document. The caller stores the original bytes."""
    if not isinstance(data, bytes) or not data:
        raise DocumentRejected("document bytes are required")
    if media_type == "application/pdf":
        return _extract_pdf(data)
    if media_type not in ("text/plain", "text/markdown", "text/csv"):
        raise DocumentRejected("media type must be text/plain, text/markdown, text/csv, or application/pdf")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DocumentRejected("text documents must be UTF-8") from exc
    if media_type == "text/csv":
        chunks = _csv_chunks(text)
        note = "CSV table cells keep their header, row, and optional unit."
    else:
        chunks = _marked_chunks(text)
        note = "Form-feed characters separate pages. Markdown tables keep cell locators."
    if not chunks:
        raise DocumentRejected("document has no extractable text")
    return Extraction(media_type, "extracted", note, tuple(chunks))


def _locator(
    page: int,
    *,
    section: str | None = None,
    heading: str | None = None,
    table_id: str | None = None,
    row_index: int | None = None,
    column: str | None = None,
    unit: str | None = None,
    part: int | None = None,
) -> str:
    pieces = [f"page:{page}"]
    if section:
        pieces.append(f"section:{_token(section)}")
    if heading:
        pieces.append(f"heading:{_token(heading)}")
    if table_id is not None:
        pieces.append(f"table:{table_id}")
        pieces.append(f"row:{row_index}")
        pieces.append(f"col:{_token(column or '')}")
        if unit:
            pieces.append(f"unit:{_token(unit)}")
    if part is not None:
        pieces.append(f"part:{part}")
    return "/".join(pieces)


def _token(value: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned or "/" in cleaned:
        raise DocumentRejected("a heading, section, unit, or column cannot be empty or contain '/'")
    return cleaned


def _marked_chunks(text: str) -> list[ChunkDraft]:
    chunks: list[ChunkDraft] = []
    for page_number, page in enumerate(text.split("\f"), start=1):
        heading: str | None = None
        paragraph: list[str] = []
        lines = page.splitlines()
        index = 0
        while index < len(lines):
            line = lines[index]
            if line.startswith(":::table "):
                _flush(chunks, paragraph, page_number, heading)
                table_lines = [line]
                index += 1
                while index < len(lines) and lines[index].strip() != ":::":
                    table_lines.append(lines[index])
                    index += 1
                if index >= len(lines):
                    raise DocumentRejected("a table directive is missing its closing :::")
                chunks.extend(_markdown_table(page_number, heading, table_lines))
            elif line.startswith("#"):
                _flush(chunks, paragraph, page_number, heading)
                heading = line.lstrip("#").strip()
                if not heading:
                    raise DocumentRejected("a heading cannot be empty")
            elif line.strip() == "":
                _flush(chunks, paragraph, page_number, heading)
            else:
                paragraph.append(line)
            index += 1
        _flush(chunks, paragraph, page_number, heading)
    return chunks


def _flush(chunks: list[ChunkDraft], paragraph: list[str], page_number: int, heading: str | None) -> None:
    if not paragraph:
        return
    body = "\n".join(paragraph).strip()
    paragraph.clear()
    if body:
        chunks.extend(_prose(page_number, heading, body))


def _prose(page: int, heading: str | None, body: str) -> list[ChunkDraft]:
    parts = _split_text(body, 800)
    drafts = []
    for number, part in enumerate(parts, start=1):
        drafts.append(
            ChunkDraft(
                _locator(page, section=heading, heading=heading, part=number if len(parts) > 1 else None),
                page,
                heading,
                heading,
                None,
                None,
                None,
                None,
                part,
                "complete",
            )
        )
    return drafts


def _split_text(body: str, limit: int) -> list[str]:
    if len(body) <= limit:
        return [body]
    parts: list[str] = []
    remaining = body
    while remaining:
        if len(remaining) <= limit:
            parts.append(remaining)
            break
        cut = remaining.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    return [part for part in parts if part]


def _markdown_table(page: int, heading: str | None, lines: list[str]) -> list[ChunkDraft]:
    match = re.fullmatch(r":::table\s+([A-Za-z0-9_-]+)(?:\s+unit=([A-Za-z0-9_%.-]+))?", lines[0].strip())
    if match is None:
        raise DocumentRejected("a table directive needs an id and an optional unit= token")
    table_id, unit = match.group(1), match.group(2)
    rows = [line for line in lines[1:] if line.strip()]
    if len(rows) < 2:
        raise DocumentRejected("a table needs a header and one data row")
    header = _split_row(rows[0])
    if len(header) != len(set(header)):
        raise DocumentRejected("table columns must be unique")
    drafts = []
    for row_number, raw in enumerate(rows[1:], start=1):
        cells = _split_row(raw)
        if len(cells) != len(header):
            raise DocumentRejected("a table row does not match its header")
        for column, cell in zip(header, cells, strict=True):
            if not cell:
                continue
            drafts.append(
                ChunkDraft(
                    _locator(
                        page,
                        section=heading,
                        heading=heading,
                        table_id=table_id,
                        row_index=row_number,
                        column=column,
                        unit=unit,
                    ),
                    page,
                    heading,
                    heading,
                    table_id,
                    row_number,
                    column,
                    unit,
                    cell,
                    "complete",
                )
            )
    if not drafts:
        raise DocumentRejected("table has no cell text")
    return drafts


def _split_row(line: str) -> list[str]:
    return [cell.strip() for cell in line.split("|")]


def _csv_chunks(text: str) -> list[ChunkDraft]:
    import csv
    from io import StringIO

    unit = None
    body = text
    first, _, rest = text.partition("\n")
    unit_match = re.fullmatch(r"#\s*unit:\s*([A-Za-z0-9_%.-]+)\s*", first)
    if unit_match:
        unit = unit_match.group(1)
        body = rest
    reader = csv.reader(StringIO(body))
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if len(rows) < 2:
        raise DocumentRejected("CSV needs a header and one data row")
    header = [cell.strip() for cell in rows[0]]
    if not header or any(not cell for cell in header) or len(header) != len(set(header)):
        raise DocumentRejected("CSV columns must be named and unique")
    drafts = []
    for row_number, row in enumerate(rows[1:], start=1):
        if len(row) != len(header):
            raise DocumentRejected("a CSV row does not match its header")
        for column, cell in zip(header, row, strict=True):
            value = cell.strip()
            if not value:
                continue
            drafts.append(
                ChunkDraft(
                    _locator(1, table_id="csv", row_index=row_number, column=column, unit=unit),
                    1,
                    None,
                    None,
                    "csv",
                    row_number,
                    column,
                    unit,
                    value,
                    "complete",
                )
            )
    return drafts


_LIMITED_PDF_NOTE = (
    "Limited PDF text reader. Tables, scans, and encrypted files are not extracted. "
    "This is the fallback when pypdf and Docling are absent or return no text."
)


def extract_bounded_pdf(data: bytes) -> Extraction:
    """Read untrusted uploads using the bounded local parser, without external engines."""
    if not data.startswith(b"%PDF-") or len(data) > 8 * 1024 * 1024:
        raise DocumentRejected("Expected a PDF of at most 8 MiB")
    if b"/Encrypt" in data:
        return Extraction("application/pdf", "unsupported", "Encrypted PDF content is unavailable.", ())
    return _read_pdf_limited(data)


def _extract_pdf(data: bytes) -> Extraction:
    if not data.startswith(b"%PDF-"):
        raise DocumentRejected("PDF bytes do not start with a PDF marker")
    if b"/Encrypt" in data:
        return Extraction(
            "application/pdf", "unsupported", _LIMITED_PDF_NOTE + " Encryption was detected.", ()
        )
    readers = (
        ("docling", _read_pdf_docling),
        ("pypdf", _read_pdf_pypdf),
        ("limited_text", _read_pdf_limited),
    )
    last = Extraction("application/pdf", "unsupported", _LIMITED_PDF_NOTE, ())
    for name, reader in readers:
        if name != "limited_text" and not _pdf_backend_installed(name):
            continue
        try:
            result = reader(data)
        except Exception as exc:
            last = Extraction("application/pdf", "unsupported", f"{name} failed ({exc}).", ())
            continue
        last = result
        if result.status == "extracted" and result.chunks:
            return result
    return last


def _read_pdf_pypdf(data: bytes) -> Extraction:
    from io import BytesIO

    from pypdf import PdfReader

    # Without an object terminator or a trailer there is no object for this reader
    # to resolve. Let the bounded recovery reader handle the incomplete input.
    if b"endobj" not in data and b"startxref" not in data and b"%%EOF" not in data:
        return Extraction("application/pdf", "unsupported", "Incomplete PDF structure.", ())
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted:
        return Extraction("application/pdf", "unsupported", "pypdf found encryption.", ())
    chunks: list[ChunkDraft] = []
    for number, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if not text:
            continue
        for part in _prose(number, None, text):
            chunks.append(
                ChunkDraft(part.locator, part.page, None, None, None, None, None, None, part.text, "partial")
            )
    note = "Extracted with pypdf. PDF table structure is not recovered. The limited reader is the fallback."
    if not chunks:
        return Extraction("application/pdf", "unsupported", note + " No text was recovered.", ())
    return Extraction("application/pdf", "extracted", note, tuple(chunks))


def _read_pdf_docling(data: bytes) -> Extraction:
    import tempfile
    from pathlib import Path

    from docling.document_converter import DocumentConverter

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "upload.pdf"
        path.write_bytes(data)
        converted = DocumentConverter().convert(str(path))
    markdown = converted.document.export_to_markdown()
    chunks = tuple(_marked_chunks(markdown or ""))
    note = (
        "Extracted with Docling. Page breaks are kept only when the markdown contains form feeds. "
        "No models are downloaded by this call. The limited reader is the fallback."
    )
    if not chunks:
        return Extraction("application/pdf", "unsupported", note + " No text was recovered.", ())
    return Extraction("application/pdf", "extracted", note, chunks)


def _read_pdf_limited(data: bytes) -> Extraction:
    note = _LIMITED_PDF_NOTE
    try:
        objects = _pdf_objects(data)
        pages = _pdf_pages(objects)
    except DocumentRejected as exc:
        return Extraction("application/pdf", "unsupported", f"{note} {exc}", ())
    chunks: list[ChunkDraft] = []
    for number, text in pages:
        body = text.strip()
        if not body:
            continue
        for part in _prose(number, None, body):
            chunks.append(
                ChunkDraft(
                    part.locator,
                    part.page,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    part.text,
                    "partial",
                )
            )
    if not chunks:
        return Extraction("application/pdf", "unsupported", note + " No text operators were recovered.", ())
    return Extraction("application/pdf", "extracted", note, tuple(chunks))


class _InflateBudget:
    """Shared cap so many small streams cannot expand without a limit."""

    def __init__(self) -> None:
        self.streams = 0
        self.inflated = 0


def _pdf_objects(data: bytes) -> dict[int, tuple[bytes, bytes | None]]:
    """Scan each object only up to the next header so a missing endobj stays linear."""
    matches = list(_OBJ_HEADER.finditer(data))
    if not matches:
        raise DocumentRejected("PDF has no objects")
    if len(matches) > MAX_PDF_OBJECTS:
        raise DocumentRejected("PDF object count exceeds the scan limit")
    found: dict[int, tuple[bytes, bytes | None]] = {}
    budget = _InflateBudget()
    for index, match in enumerate(matches):
        number = int(match.group(1))
        start = match.end()
        stop = matches[index + 1].start() if index + 1 < len(matches) else len(data)
        region = data[start:stop]
        stream_at = region.find(b"stream")
        endobj = region.find(b"endobj")
        if stream_at < 0 or (endobj >= 0 and stream_at > endobj):
            found[number] = (region[:endobj] if endobj >= 0 else region, None)
            continue
        dictionary = region[:stream_at]
        payload_at = stream_at + len(b"stream")
        if region[payload_at : payload_at + 2] == b"\r\n":
            payload_at += 2
        elif region[payload_at : payload_at + 1] == b"\n":
            payload_at += 1
        end_stream = region.find(b"endstream", payload_at)
        if end_stream < 0:
            raise DocumentRejected("PDF stream is truncated")
        raw = region[payload_at:end_stream]
        if raw.endswith(b"\r\n"):
            raw = raw[:-2]
        elif raw.endswith(b"\n"):
            raw = raw[:-1]
        found[number] = (dictionary, _inflate(dictionary, raw, budget))
    return found


def _inflate(dictionary: bytes, raw: bytes, budget: _InflateBudget) -> bytes | None:
    filters = re.findall(
        rb"/(?:FlateDecode|ASCIIHexDecode|ASCII85Decode|LZWDecode|RunLengthDecode|CCITTFaxDecode|JBIG2Decode|DCTDecode|JPXDecode|Crypt)\b",
        dictionary,
    )
    if not filters:
        return raw
    if filters != [b"/FlateDecode"]:
        return None
    budget.streams += 1
    if budget.streams > MAX_PDF_STREAMS:
        raise DocumentRejected("PDF stream count exceeds the decompression limit")
    remaining = MAX_PDF_INFLATED_TOTAL - budget.inflated
    if remaining <= 0:
        raise DocumentRejected("PDF decompression budget exceeded")
    try:
        decompressor = zlib.decompressobj()
        inflated = decompressor.decompress(raw, min(MAX_PDF_STREAM, remaining))
    except zlib.error:
        return None
    budget.inflated += len(inflated)
    if decompressor.unconsumed_tail or not decompressor.eof:
        if budget.inflated >= MAX_PDF_INFLATED_TOTAL:
            raise DocumentRejected("PDF decompression budget exceeded")
        return None
    return inflated


def _pdf_pages(objects: dict[int, tuple[bytes, bytes | None]]) -> list[tuple[int, str]]:
    kids: list[int] | None = None
    for dictionary, _stream in objects.values():
        if re.search(rb"/Type\s*/Pages\b", dictionary):
            kids = _references(_field(dictionary, b"Kids"))
            break
    if not kids:
        raise DocumentRejected("PDF page tree was not found")
    pages = []
    for index, kid in enumerate(kids, start=1):
        if kid not in objects:
            raise DocumentRejected("PDF page reference is missing")
        dictionary, _stream = objects[kid]
        if not re.search(rb"/Type\s*/Page(?!s)\b", dictionary):
            raise DocumentRejected("PDF page tree contains a node this reader does not flatten")
        contents = _field(dictionary, b"Contents")
        pieces: list[str] = []
        readable = True
        for ref in _references(contents):
            if ref not in objects or objects[ref][1] is None:
                readable = False
                break
            pieces.extend(_pdf_text(objects[ref][1]))
        if readable:
            pages.append((index, "\n".join(pieces)))
    return pages


def _field(dictionary: bytes, name: bytes) -> bytes:
    match = re.search(name + rb"\s*(\[[^\]]*\]|\d+\s+\d+\s+R)", dictionary)
    return b"" if match is None else match.group(1)


def _references(field: bytes) -> list[int]:
    return [int(value) for value in re.findall(rb"(\d+)\s+\d+\s+R", field)]


def _pdf_text(content: bytes) -> list[str]:
    pieces: list[str] = []
    index = 0
    length = len(content)
    while index < length:
        current = content[index]
        if current == ord("("):
            text, index = _literal(content, index)
            operator, index = _operator(content, index)
            if operator == "Tj":
                pieces.append(text)
        elif current == ord("["):
            strings, index = _array_strings(content, index)
            operator, index = _operator(content, index)
            if operator == "TJ":
                pieces.append("".join(strings))
        elif current == ord("<") and index + 1 < length and content[index + 1] != ord("<"):
            text, index = _hex_string(content, index)
            operator, index = _operator(content, index)
            if operator == "Tj":
                pieces.append(text)
        else:
            index += 1
    return pieces


def _literal(content: bytes, index: int) -> tuple[str, int]:
    index += 1
    chars = bytearray()
    while index < len(content):
        current = content[index]
        index += 1
        if current == ord("\\"):
            if index >= len(content):
                break
            escaped = content[index]
            index += 1
            mapping = {ord("n"): "\n", ord("r"): "\r", ord("t"): "\t", ord("b"): "\b", ord("f"): "\f"}
            if escaped in mapping:
                chars.append(ord(mapping[escaped]))
            elif escaped in b"()\\":
                chars.append(escaped)
            elif 48 <= escaped <= 55:
                digits = bytes([escaped])
                for _ in range(2):
                    if index < len(content) and 48 <= content[index] <= 55:
                        digits += bytes([content[index]])
                        index += 1
                chars.append(int(digits, 8) & 0xFF)
            continue
        if current == ord(")"):
            return chars.decode("latin-1"), index
        chars.append(current)
    raise DocumentRejected("PDF literal string is truncated")


def _hex_string(content: bytes, index: int) -> tuple[str, int]:
    end = content.find(b">", index + 1)
    if end < 0:
        raise DocumentRejected("PDF hex string is truncated")
    raw = bytes(byte for byte in content[index + 1 : end] if byte not in b" \t\r\n")
    if len(raw) % 2:
        raw += b"0"
    try:
        return bytes.fromhex(raw.decode("ascii")).decode("latin-1"), end + 1
    except ValueError as exc:
        raise DocumentRejected("PDF hex string is invalid") from exc


def _array_strings(content: bytes, index: int) -> tuple[list[str], int]:
    index += 1
    strings: list[str] = []
    while index < len(content):
        current = content[index]
        if current == ord("]"):
            return strings, index + 1
        if current == ord("("):
            text, index = _literal(content, index)
            strings.append(text)
            continue
        if current == ord("<"):
            text, index = _hex_string(content, index)
            strings.append(text)
            continue
        index += 1
    raise DocumentRejected("PDF text array is truncated")


def _operator(content: bytes, index: int) -> tuple[str, int]:
    while index < len(content) and content[index] in b" \t\r\n":
        index += 1
    start = index
    while index < len(content) and content[index] not in b" \t\r\n<([]":
        index += 1
    return content[start:index].decode("latin-1"), index
