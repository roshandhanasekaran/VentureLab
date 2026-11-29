"""Project-scoped document bytes, chunks, and an FTS5 index.

Original bytes stay in this store under a generated key. Filenames are metadata.
A later version does not remove the earlier one. Retrieval defaults to the latest
version and withholds chunk text when the destination is outside the document's
processing grant.
"""

import hashlib
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

from venturelab.fixture_mark import fixture_mark
from venturelab.review.source_versions import register_source_version

from .extract import ChunkDraft, DocumentRejected, extract_bounded_pdf, extract_document

_SCHEMA = """
CREATE TABLE IF NOT EXISTS doc_schema(version INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS doc_documents(
    project_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    category TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    media_type TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    filename TEXT,
    fictional INTEGER NOT NULL,
    extraction_status TEXT NOT NULL,
    capability_note TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (project_id, document_id, version)
);
CREATE TABLE IF NOT EXISTS doc_originals(
    project_id TEXT NOT NULL, content_hash TEXT NOT NULL, original BLOB NOT NULL,
    PRIMARY KEY(project_id, content_hash)
);
CREATE TABLE IF NOT EXISTS doc_chunks(
    project_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    chunk_id TEXT NOT NULL,
    locator TEXT NOT NULL,
    page INTEGER NOT NULL,
    section TEXT,
    heading TEXT,
    table_id TEXT,
    row_index INTEGER,
    column_name TEXT,
    unit TEXT,
    text TEXT NOT NULL,
    extraction_quality TEXT NOT NULL,
    PRIMARY KEY (project_id, chunk_id),
    FOREIGN KEY (project_id, document_id, version)
        REFERENCES doc_documents(project_id, document_id, version)
);
CREATE TABLE IF NOT EXISTS doc_grants(
    project_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    destination TEXT NOT NULL,
    PRIMARY KEY (project_id, document_id, version, destination),
    FOREIGN KEY (project_id, document_id, version)
        REFERENCES doc_documents(project_id, document_id, version)
);
CREATE VIRTUAL TABLE IF NOT EXISTS doc_fts USING fts5(
    text,
    project_id UNINDEXED,
    chunk_id UNINDEXED,
    tokenize='unicode61 remove_diacritics 2'
);
"""

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
CATEGORIES = {
    "customer_interview",
    "paid_pilot",
    "course_requirements",
    "academic_methods",
    "project_inventor",
    "external_intelligence",
    "working_assumptions",
}
DESTINATIONS = {"local", "native_grok", "xai_api"}
_MAX_CHUNK_CHARS = 8_000


@dataclass(frozen=True)
class StoredDocument:
    project_id: str
    document_id: str
    version: int
    content_hash: str
    category: str
    media_type: str
    fictional: bool
    demo_label: str | None
    extraction_status: str
    capability_note: str
    chunk_count: int
    permitted_processing: tuple[str, ...]
    replayed: bool


@dataclass(frozen=True)
class Hit:
    project_id: str
    document_id: str
    version: int
    chunk_id: str
    locator: str
    page: int
    text: str
    category: str
    fictional: bool
    demo_label: str | None
    extraction_quality: str


@dataclass(frozen=True)
class WithheldHit:
    project_id: str
    document_id: str
    version: int
    locator: str
    category: str


@dataclass(frozen=True)
class SearchResult:
    allowed: tuple[Hit, ...]
    withheld: tuple[WithheldHit, ...]


class DocumentStore:
    """SQLite documents with a doc_ table prefix so other components can share the file."""

    def __init__(
        self,
        path: str | Path,
        *,
        max_bytes: int = 8 * 1024 * 1024,
        clock: Callable[[], datetime] | None = None,
    ):
        if type(max_bytes) is not int or max_bytes < 1:
            raise ValueError("max_bytes must be a positive integer")
        self.path = Path(path)
        self.max_bytes = max_bytes
        self._clock = clock or (lambda: datetime.now(UTC))
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)
        with self._transaction(write=True) as db:
            versions = [row[0] for row in db.execute("SELECT version FROM doc_schema")]
            if not versions:
                db.execute("INSERT INTO doc_schema(version) VALUES (1)")
            elif versions != [1]:
                raise DocumentRejected("unsupported document schema")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=5000")
        return db

    @contextmanager
    def _transaction(self, *, write: bool):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def upload(
        self,
        project_id: str,
        data: bytes,
        *,
        media_type: str,
        category: str,
        fictional: bool,
        permitted_processing: tuple[str, ...] | list[str],
        filename: str | None = None,
        document_id: str | None = None,
    ) -> StoredDocument:
        """Hash and index one document. Identical bytes and grants replay the current version."""
        _require_id(project_id, "project_id")
        if type(fictional) is not bool:
            raise DocumentRejected("fictional must be an explicit boolean")
        if category not in CATEGORIES:
            raise DocumentRejected("unknown source category")
        grants = tuple(permitted_processing)
        if len(grants) != len(set(grants)) or any(item not in DESTINATIONS for item in grants):
            raise DocumentRejected("permitted processing must be local, native_grok, and/or xai_api")
        grants = tuple(sorted(grants))
        if not isinstance(data, bytes) or not data:
            raise DocumentRejected("document bytes are required")
        if len(data) > self.max_bytes:
            raise DocumentRejected("document exceeds the size limit")
        _check_declared_bytes(data, media_type)
        fictional = _retain_fixture_label(data, fictional)
        digest = hashlib.sha256(data).hexdigest()
        identity = document_id or f"doc-{digest[:16]}"
        _require_id(identity, "document_id")
        safe_name = None if filename is None else _metadata_name(filename)
        extraction = (
            extract_bounded_pdf(data)
            if media_type == "application/pdf"
            else extract_document(data, media_type)
        )
        chunks = _cap_chunks(extraction.chunks, len(data))
        created = _stamp(self._clock)
        try:
            return self._store_upload(
                project_id,
                identity,
                digest,
                original=data,
                media_type=media_type,
                category=category,
                fictional=fictional,
                grants=grants,
                filename=safe_name,
                extraction_status=extraction.status,
                capability_note=extraction.capability_note,
                chunks=chunks,
                created=created,
            )
        except sqlite3.OperationalError as exc:
            raise DocumentRejected("The database is busy. Retry the upload.") from exc

    def _store_upload(
        self,
        project_id,
        identity,
        digest,
        *,
        original,
        media_type,
        category,
        fictional,
        grants,
        filename,
        extraction_status,
        capability_note,
        chunks,
        created,
    ) -> StoredDocument:
        with self._transaction(write=True) as db:
            db.execute("INSERT OR IGNORE INTO doc_originals VALUES (?,?,?)", (project_id, digest, original))
            current = db.execute(
                """SELECT version, content_hash, category, media_type, fictional, extraction_status, capability_note
                   FROM doc_documents
                   WHERE project_id=? AND document_id=?
                   ORDER BY version DESC LIMIT 1""",
                (project_id, identity),
            ).fetchone()
            if not fictional and _hash_was_fixture(db, project_id, digest):
                fictional = True
            if (
                current is not None
                and current["extraction_status"] != "indexing"
                and current["content_hash"] == digest
                and _same_policy(db, project_id, identity, current, category, media_type, fictional, grants)
            ):
                count = db.execute(
                    "SELECT COUNT(*) FROM doc_chunks WHERE project_id=? AND document_id=? AND version=?",
                    (project_id, identity, current["version"]),
                ).fetchone()[0]
                return StoredDocument(
                    project_id,
                    identity,
                    current["version"],
                    digest,
                    category,
                    media_type,
                    fictional,
                    fixture_mark(fictional),
                    current["extraction_status"],
                    current["capability_note"],
                    count,
                    grants,
                    True,
                )
            version = 1 if current is None else current["version"] + 1
            db.execute(
                """INSERT INTO doc_documents(
                    project_id, document_id, version, category, content_hash, media_type, byte_size,
                    filename, fictional, extraction_status, capability_note, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    project_id,
                    identity,
                    version,
                    category,
                    digest,
                    media_type,
                    len(original),
                    filename,
                    int(fictional),
                    extraction_status,
                    capability_note,
                    created,
                ),
            )
            register_source_version(db, project_id, "document", identity, version, digest)
            for grant in grants:
                db.execute(
                    "INSERT INTO doc_grants(project_id, document_id, version, destination) VALUES (?,?,?,?)",
                    (project_id, identity, version, grant),
                )
            for draft in chunks:
                _insert_chunk(
                    db, project_id, identity, version, _chunk_id(project_id, identity, version, draft), draft
                )
        return StoredDocument(
            project_id,
            identity,
            version,
            digest,
            category,
            media_type,
            fictional,
            fixture_mark(fictional),
            extraction_status,
            capability_note,
            len(chunks),
            grants,
            False,
        )

    def get(self, project_id: str, document_id: str, version: int | None = None) -> StoredDocument:
        with self._transaction(write=False) as db:
            row = _document_row(db, project_id, document_id, version)
            grants = _grants(db, project_id, document_id, row["version"])
            count = db.execute(
                "SELECT COUNT(*) FROM doc_chunks WHERE project_id=? AND document_id=? AND version=?",
                (project_id, document_id, row["version"]),
            ).fetchone()[0]
        return StoredDocument(
            project_id,
            document_id,
            row["version"],
            row["content_hash"],
            row["category"],
            row["media_type"],
            bool(row["fictional"]),
            fixture_mark(bool(row["fictional"])),
            row["extraction_status"],
            row["capability_note"],
            count,
            grants,
            False,
        )

    def chunks(self, project_id: str, document_id: str, version: int | None = None) -> tuple[Hit, ...]:
        with self._transaction(write=False) as db:
            row = _document_row(db, project_id, document_id, version)
            found = db.execute(
                """SELECT * FROM doc_chunks
                   WHERE project_id=? AND document_id=? AND version=?
                   ORDER BY page, locator""",
                (project_id, document_id, row["version"]),
            ).fetchall()
        return tuple(_hit(item, row) for item in found)

    def search(
        self,
        project_id: str,
        query: str,
        *,
        destination: str,
        k: int = 5,
        category: str | None = None,
        document_id: str | None = None,
        version: int | None = None,
    ) -> SearchResult:
        """Return granted chunk text and locators of matches that were withheld."""
        _require_id(project_id, "project_id")
        if destination not in DESTINATIONS:
            raise DocumentRejected("destination must be local, native_grok, or xai_api")
        if type(k) is not int or not 1 <= k <= 50:
            raise DocumentRejected("k must be an integer from 1 to 50")
        if category is not None and category not in CATEGORIES:
            raise DocumentRejected("unknown source category")
        match = _match_query(query)
        try:
            with self._transaction(write=False) as db:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                effective = {}
                if "app_passage_grants" in tables:
                    effective = {
                        (r["source_id"], r["version"]): set(json.loads(r["destinations"]))
                        for r in db.execute(
                            "SELECT source_id,version,destinations FROM app_passage_grants WHERE project_id=?",
                            (project_id,),
                        )
                    }
                project_destinations = DESTINATIONS
                if "projects" in tables:
                    project = db.execute(
                        "SELECT source_policy_json FROM projects WHERE id=?", (project_id,)
                    ).fetchone()
                    if project:
                        project_destinations = set(
                            json.loads(project[0] or "{}").get("permitted_processing", ["local"])
                        )
                rows = db.execute(
                    """SELECT c.project_id, c.document_id, c.version, c.chunk_id, c.locator, c.page,
                          c.text, c.extraction_quality, d.category, d.fictional,
                          EXISTS (
                            SELECT 1 FROM doc_grants g
                            WHERE g.project_id=c.project_id AND g.document_id=c.document_id
                              AND g.version=c.version AND g.destination=:destination
                          ) AS allowed,
                          bm25(doc_fts) AS rank
                   FROM doc_fts
                   JOIN doc_chunks c ON c.project_id=doc_fts.project_id AND c.chunk_id=doc_fts.chunk_id
                   JOIN doc_documents d
                     ON d.project_id=c.project_id AND d.document_id=c.document_id AND d.version=c.version
                   WHERE doc_fts MATCH :match
                     AND c.project_id=:project
                     AND d.extraction_status IN ('extracted', 'unsupported')
                     AND (:category IS NULL OR d.category=:category)
                     AND (:document IS NULL OR c.document_id=:document)
                     AND (
                        (:pinned IS NOT NULL AND c.version=:pinned)
                        OR (:pinned IS NULL AND c.version=(
                            SELECT MAX(m.version) FROM doc_documents m
                            WHERE m.project_id=c.project_id AND m.document_id=c.document_id
                        ))
                     )
                   ORDER BY rank
                   LIMIT 50""",
                    {
                        "destination": destination,
                        "match": match,
                        "project": project_id,
                        "category": category,
                        "document": document_id,
                        "pinned": version,
                    },
                ).fetchall()
        except sqlite3.OperationalError as exc:
            raise DocumentRejected("the search could not be parsed") from exc
        allowed: list[Hit] = []
        withheld: list[WithheldHit] = []
        for row in rows:
            override = effective.get((row["document_id"], row["version"]))
            permitted = row["allowed"] if override is None else destination in override
            if row["category"] in {"customer_interview", "paid_pilot"} and destination != "local":
                permitted = False
            if permitted and destination in project_destinations:
                if len(allowed) < k:
                    allowed.append(
                        Hit(
                            row["project_id"],
                            row["document_id"],
                            row["version"],
                            row["chunk_id"],
                            row["locator"],
                            row["page"],
                            row["text"],
                            row["category"],
                            bool(row["fictional"]),
                            fixture_mark(bool(row["fictional"])),
                            row["extraction_quality"],
                        )
                    )
            else:
                withheld.append(
                    WithheldHit(
                        row["project_id"],
                        row["document_id"],
                        row["version"],
                        row["locator"],
                        row["category"],
                    )
                )
        return SearchResult(tuple(allowed), tuple(withheld))

    def passage_keys(self, project_id: str):
        """Latest-version locators in one project, for a retrieval permitted-set."""
        from venturelab.review.retrieval import PassageKey

        keys = []
        with self._transaction(write=False) as db:
            rows = db.execute(
                """SELECT c.document_id, c.version, c.locator
                   FROM doc_chunks c
                   JOIN doc_documents d
                     ON d.project_id=c.project_id AND d.document_id=c.document_id AND d.version=c.version
                   WHERE c.project_id=?
                     AND c.version=(
                        SELECT MAX(m.version) FROM doc_documents m
                        WHERE m.project_id=c.project_id AND m.document_id=c.document_id
                     )
                   ORDER BY c.document_id, c.locator""",
                (project_id,),
            )
            for row in rows:
                keys.append(PassageKey(project_id, row["document_id"], row["version"], row["locator"]))
        return tuple(keys)


def _same_policy(db, project_id, document_id, current, category, media_type, fictional, grants) -> bool:
    if (current["category"], current["media_type"], bool(current["fictional"])) != (
        category,
        media_type,
        fictional,
    ):
        return False
    existing = _grants(db, project_id, document_id, current["version"])
    return existing == grants


def _grants(db, project_id, document_id, version) -> tuple[str, ...]:
    rows = db.execute(
        """SELECT destination FROM doc_grants
           WHERE project_id=? AND document_id=? AND version=? ORDER BY destination""",
        (project_id, document_id, version),
    )
    return tuple(row[0] for row in rows)


def _document_row(db, project_id, document_id, version):
    if version is None:
        row = db.execute(
            """SELECT * FROM doc_documents WHERE project_id=? AND document_id=?
               ORDER BY version DESC LIMIT 1""",
            (project_id, document_id),
        ).fetchone()
    else:
        row = db.execute(
            "SELECT * FROM doc_documents WHERE project_id=? AND document_id=? AND version=?",
            (project_id, document_id, version),
        ).fetchone()
    if row is None:
        raise DocumentRejected("document version was not found")
    return row


def _insert_chunk(db, project_id, document_id, version, chunk_id, draft: ChunkDraft) -> None:
    db.execute(
        """INSERT INTO doc_chunks(
            project_id, document_id, version, chunk_id, locator, page, section, heading,
            table_id, row_index, column_name, unit, text, extraction_quality
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            project_id,
            document_id,
            version,
            chunk_id,
            draft.locator,
            draft.page,
            draft.section,
            draft.heading,
            draft.table_id,
            draft.row_index,
            draft.column,
            draft.unit,
            draft.text,
            draft.extraction_quality,
        ),
    )
    db.execute(
        "INSERT INTO doc_fts(text, project_id, chunk_id) VALUES (?,?,?)",
        (draft.text, project_id, chunk_id),
    )


def _cap_chunks(chunks: tuple, source_len: int) -> list:
    """Keep chunk text bounded and stop one-character cells from dominating the index."""
    trimmed = []
    for chunk in chunks:
        if len(chunk.text) > _MAX_CHUNK_CHARS:
            chunk = replace(chunk, text=chunk.text[:_MAX_CHUNK_CHARS], extraction_quality="partial")
        trimmed.append(chunk)
    limit = max(1, source_len // 64)
    if len(trimmed) <= limit:
        return trimmed
    width = (len(trimmed) + limit - 1) // limit
    merged = []
    for start in range(0, len(trimmed), width):
        block = trimmed[start : start + width]
        text = "\n".join(item.text for item in block)[:_MAX_CHUNK_CHARS]
        merged.append(replace(block[0], text=text, extraction_quality="partial"))
    return merged


def _chunk_id(project_id: str, document_id: str, version: int, draft: ChunkDraft) -> str:
    raw = json.dumps(
        [project_id, document_id, version, draft.locator, draft.text],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()
    return "chk-" + hashlib.sha256(raw).hexdigest()[:20]


def _match_query(query: str) -> str:
    tokens = re.findall(r"[0-9A-Za-z]+", query or "")
    if not tokens or len(tokens) > 32:
        raise DocumentRejected("query must contain 1 to 32 searchable tokens")
    return " AND ".join(f'"{token}"' for token in tokens)


def _retain_fixture_label(data: bytes, fictional: bool) -> bool:
    """Keep DEMO / FIXTURE labelling when the bytes are an obvious fixture."""
    if fictional or b"FICTIONAL" in data or b"DEMO / FIXTURE" in data:
        return True
    return False


def _hash_was_fixture(db, project_id: str, digest: str) -> bool:
    row = db.execute(
        """SELECT 1 FROM doc_documents
           WHERE project_id=? AND content_hash=? AND fictional=1 LIMIT 1""",
        (project_id, digest),
    ).fetchone()
    return row is not None


def _check_declared_bytes(data: bytes, media_type: str) -> None:
    if media_type.startswith("text/"):
        if b"\x00" in data:
            raise DocumentRejected("text documents cannot contain NUL bytes")
        if data.startswith(b"%PDF-"):
            raise DocumentRejected("PDF bytes were declared as text")
    elif media_type == "application/pdf" and not data.startswith(b"%PDF-"):
        raise DocumentRejected("the bytes are not a PDF")


def _metadata_name(filename: str) -> str:
    if not isinstance(filename, str) or "\x00" in filename:
        raise DocumentRejected("filename is not usable as metadata")
    base = filename.replace("\\", "/").split("/")[-1]
    if base in ("", ".", ".."):
        raise DocumentRejected("filename is not usable as metadata")
    return base[:255]


def _require_id(value: str, name: str) -> None:
    if not isinstance(value, str) or _ID.fullmatch(value) is None:
        raise DocumentRejected(f"{name} has an invalid identifier")


def _stamp(clock: Callable[[], datetime]) -> str:
    value = clock()
    if value.tzinfo is None or value.utcoffset() is None:
        raise DocumentRejected("clock must return a timezone-aware timestamp")
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _hit(chunk, document) -> Hit:
    return Hit(
        chunk["project_id"],
        chunk["document_id"],
        chunk["version"],
        chunk["chunk_id"],
        chunk["locator"],
        chunk["page"],
        chunk["text"],
        document["category"],
        bool(document["fictional"]),
        fixture_mark(bool(document["fictional"])),
        chunk["extraction_quality"],
    )
