"""SQLite records owned by the research package.

Tables use the ``rs_`` prefix so they can share a file with Astra's ``wf_``
tables. Bytes live under the data root, named by their SHA-256, not by a
caller-supplied path.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from venturelab.contracts import Claim, Organisation, Relationship, Signal, Source, SourceChunk
from venturelab.research.identity import safe_id, sha256_hex
from venturelab.review.source_versions import register_source_version

_SCHEMA = """
    CREATE TABLE IF NOT EXISTS rs_version(version INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS rs_sources(
        project_id TEXT NOT NULL,
        source_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        canonical_url TEXT,
        content_hash TEXT,
        access_status TEXT NOT NULL,
        independent_origin_id TEXT NOT NULL,
        access_reason TEXT NOT NULL,
        media_type TEXT,
        storage_key TEXT,
        redirect_chain TEXT,
        extractor_version TEXT,
        payload TEXT NOT NULL,
        PRIMARY KEY (project_id, source_id, version)
    );
    CREATE INDEX IF NOT EXISTS rs_sources_origin ON rs_sources(project_id, independent_origin_id);
    CREATE INDEX IF NOT EXISTS rs_sources_url ON rs_sources(project_id, canonical_url);
    CREATE TABLE IF NOT EXISTS rs_chunks(
        project_id TEXT NOT NULL,
        chunk_id TEXT NOT NULL,
        source_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        locator TEXT NOT NULL,
        extraction_quality TEXT NOT NULL,
        payload TEXT NOT NULL,
        PRIMARY KEY (project_id, chunk_id),
        UNIQUE (project_id, source_id, version, locator)
    );
    CREATE TABLE IF NOT EXISTS rs_claims(
        project_id TEXT NOT NULL,
        claim_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        support_status TEXT NOT NULL,
        payload TEXT NOT NULL,
        PRIMARY KEY (project_id, claim_id, version)
    );
    CREATE TABLE IF NOT EXISTS rs_citations(
        project_id TEXT NOT NULL,
        claim_id TEXT NOT NULL,
        claim_version INTEGER NOT NULL,
        source_id TEXT NOT NULL,
        source_version INTEGER NOT NULL,
        locator TEXT NOT NULL,
        PRIMARY KEY (project_id, claim_id, claim_version, source_id, source_version, locator)
    );
    CREATE TABLE IF NOT EXISTS rs_signals(
        project_id TEXT NOT NULL,
        signal_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        platform TEXT NOT NULL,
        post_id TEXT,
        canonical_url TEXT NOT NULL,
        content_fingerprint TEXT,
        classification TEXT NOT NULL,
        independent_origin_id TEXT NOT NULL,
        fictional INTEGER NOT NULL,
        route TEXT NOT NULL,
        payload TEXT NOT NULL,
        expires_at TEXT,
        data_label TEXT,
        PRIMARY KEY (project_id, signal_id, version)
    );
    CREATE UNIQUE INDEX IF NOT EXISTS rs_signals_canonical
        ON rs_signals(project_id, canonical_url);
    CREATE TABLE IF NOT EXISTS rs_signal_counts(
        project_id TEXT NOT NULL,
        platform TEXT NOT NULL,
        classification TEXT NOT NULL,
        independent_origin_id TEXT NOT NULL,
        canonical_url TEXT NOT NULL,
        purged INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (project_id, platform, classification, independent_origin_id, canonical_url)
    );
    CREATE TABLE IF NOT EXISTS rs_fingerprint_origins(
        project_id TEXT NOT NULL,
        content_fingerprint TEXT NOT NULL,
        independent_origin_id TEXT NOT NULL,
        PRIMARY KEY (project_id, content_fingerprint)
    );
    CREATE INDEX IF NOT EXISTS rs_signals_fingerprint ON rs_signals(project_id, content_fingerprint);
    CREATE INDEX IF NOT EXISTS rs_signals_url ON rs_signals(project_id, canonical_url);
    CREATE TABLE IF NOT EXISTS rs_organisations(
        project_id TEXT NOT NULL,
        organisation_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        public_identifier TEXT,
        payload TEXT NOT NULL,
        PRIMARY KEY (project_id, organisation_id, version)
    );
    CREATE TABLE IF NOT EXISTS rs_relationships(
        project_id TEXT NOT NULL,
        relationship_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        from_id TEXT NOT NULL,
        to_id TEXT NOT NULL,
        relationship_type TEXT NOT NULL,
        payload TEXT NOT NULL,
        PRIMARY KEY (project_id, relationship_id, version)
    );
    CREATE TABLE IF NOT EXISTS rs_consortium_projects(
        project_id TEXT NOT NULL,
        record_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        external_id TEXT NOT NULL,
        grant_contribution TEXT,
        total_cost TEXT,
        payload TEXT NOT NULL,
        PRIMARY KEY (project_id, record_id, version)
    );
    """
_HASH = re.compile(r"^[a-f0-9]{64}$")


@dataclass(frozen=True)
class StoredSource:
    source: Source
    access_reason: str
    canonical_url: str | None
    media_type: str | None
    storage_key: str | None


def initialize(connection: sqlite3.Connection) -> None:
    """Install research schema v1 without touching other prefixes."""
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        for statement in _SCHEMA.split(";"):
            if statement.strip():
                connection.execute(statement)
        versions = [row[0] for row in connection.execute("SELECT version FROM rs_version")]
        if versions == [1]:
            _migrate_v1(connection)
            return
        if versions == [2]:
            _migrate_v2(connection)
            return
        if versions == [3]:
            return
        if versions:
            raise ValueError("unsupported research database version")
        connection.execute("INSERT INTO rs_version VALUES (3)")


def _migrate_v1(connection: sqlite3.Connection) -> None:
    signal_columns = {row[1] for row in connection.execute("PRAGMA table_info(rs_signals)")}
    if "expires_at" not in signal_columns:
        connection.execute("ALTER TABLE rs_signals ADD COLUMN expires_at TEXT")
    if "data_label" not in signal_columns:
        connection.execute("ALTER TABLE rs_signals ADD COLUMN data_label TEXT")
    connection.execute(
        """CREATE UNIQUE INDEX IF NOT EXISTS rs_signals_canonical
           ON rs_signals(project_id, canonical_url)"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS rs_fingerprint_origins(
            project_id TEXT NOT NULL,
            content_fingerprint TEXT NOT NULL,
            independent_origin_id TEXT NOT NULL,
            PRIMARY KEY (project_id, content_fingerprint)
        )"""
    )
    connection.execute("UPDATE rs_version SET version=2")
    _migrate_v2(connection)


def _migrate_v2(connection: sqlite3.Connection) -> None:
    columns = {row[1] for row in connection.execute("PRAGMA table_info(rs_sources)")}
    if "redirect_chain" not in columns:
        connection.execute("ALTER TABLE rs_sources ADD COLUMN redirect_chain TEXT")
    if "extractor_version" not in columns:
        connection.execute("ALTER TABLE rs_sources ADD COLUMN extractor_version TEXT")
    connection.execute(
        """CREATE TABLE IF NOT EXISTS rs_signal_counts(
            project_id TEXT NOT NULL,
            platform TEXT NOT NULL,
            classification TEXT NOT NULL,
            independent_origin_id TEXT NOT NULL,
            canonical_url TEXT NOT NULL,
            purged INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (project_id, platform, classification, independent_origin_id, canonical_url)
        )"""
    )
    connection.execute("UPDATE rs_version SET version=3")


def write_blob(root: Path, body: bytes) -> str:
    """Store bytes under a generated hash name. Each writer uses its own temp file."""
    key = sha256_hex(body)
    directory = root / "research-blobs"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / key
    if target.is_file():
        return key
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{key}.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(body)
        os.replace(temporary_name, target)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        if target.is_file():
            return key
        raise
    return key


def read_blob(root: Path, key: str) -> bytes:
    if not _HASH.fullmatch(key):
        raise ValueError("storage key must be a content hash")
    directory = (root / "research-blobs").resolve()
    path = (directory / key).resolve()
    if path.parent != directory:
        raise ValueError("storage key escapes the blob directory")
    body = path.read_bytes()
    if sha256_hex(body) != key:
        raise ValueError("stored bytes do not match the content hash")
    return body


def _same_revision(
    current, source: Source, extractor_version: str | None, redirect_chain: str | None
) -> bool:
    """Byte identity is not enough. Grants, publication date and extractor changes revise the capture."""
    if current["content_hash"] != source.content_hash or current["access_status"] != source.access_status:
        return False
    previous = json.loads(current["payload"])
    published = source.published_on.isoformat() if source.published_on else None
    return (
        previous.get("permitted_processing") == list(source.permitted_processing)
        and previous.get("data_label") == source.data_label
        and previous.get("source_type") == source.source_type
        and previous.get("publisher") == source.publisher
        and previous.get("independent_origin_id") == source.independent_origin_id
        and previous.get("title") == source.title
        and previous.get("published_on") == published
        and (current["extractor_version"] or None) == (extractor_version or None)
        and (current["redirect_chain"] or None) == (redirect_chain or None)
    )


class ResearchStore:
    """Research-owned records. Claim support stays unreviewed at ingestion."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._db = sqlite3.connect(self.path)
        self._db.row_factory = sqlite3.Row
        initialize(self._db)

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> ResearchStore:
        return self

    def __exit__(self, *_args) -> None:
        self.close()

    @contextmanager
    def atomic(self):
        """Keep a capture and its derived records in one transaction when called together."""
        if self._db.in_transaction:
            yield
            return
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            yield

    def save_capture(
        self,
        source: Source,
        chunks: tuple[SourceChunk, ...],
        *,
        canonical_url: str | None,
        access_reason: str,
        media_type: str | None,
        storage_key: str | None,
        redirect_chain: str | None = None,
        extractor_version: str | None = None,
    ) -> tuple[Source, tuple[SourceChunk, ...]]:
        with self.atomic():
            current = self._db.execute(
                """SELECT version, content_hash, access_status, payload, extractor_version, redirect_chain
                   FROM rs_sources
                   WHERE project_id=? AND source_id=? ORDER BY version DESC LIMIT 1""",
                (source.project_id, source.source_id),
            ).fetchone()
            if current is not None and _same_revision(current, source, extractor_version, redirect_chain):
                return self._load_capture(source.project_id, source.source_id, int(current["version"]))
            version = 1 if current is None else int(current["version"]) + 1
            stored = source.model_copy(update={"version": version})
            stored_chunks = tuple(
                chunk.model_copy(
                    update={
                        "chunk_id": safe_id("chk-", f"{stored.source_id}:{version}:{chunk.source.locator}"),
                        "source": chunk.source.model_copy(update={"version": version}),
                    }
                )
                for chunk in chunks
            )
            self._db.execute(
                """INSERT INTO rs_sources(
                    project_id, source_id, version, canonical_url, content_hash, access_status,
                    independent_origin_id, access_reason, media_type, storage_key, redirect_chain,
                    extractor_version, payload
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    stored.project_id,
                    stored.source_id,
                    stored.version,
                    canonical_url,
                    stored.content_hash,
                    stored.access_status,
                    stored.independent_origin_id,
                    access_reason,
                    media_type,
                    storage_key,
                    redirect_chain,
                    extractor_version,
                    stored.model_dump_json(),
                ),
            )
            register_source_version(
                self._db, stored.project_id, "web", stored.source_id, version, stored.content_hash
            )
            for chunk in stored_chunks:
                self._db.execute(
                    """INSERT INTO rs_chunks(
                        project_id, chunk_id, source_id, version, locator, extraction_quality, payload
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        chunk.project_id,
                        chunk.chunk_id,
                        chunk.source.source_id,
                        chunk.source.version,
                        chunk.source.locator,
                        chunk.extraction_quality,
                        chunk.model_dump_json(),
                    ),
                )
            return stored, stored_chunks

    def load_source(self, project_id: str, source_id: str, version: int) -> StoredSource:
        row = self._db.execute(
            "SELECT * FROM rs_sources WHERE project_id=? AND source_id=? AND version=?",
            (project_id, source_id, version),
        ).fetchone()
        if row is None:
            raise KeyError(source_id)
        return StoredSource(
            Source.model_validate_json(row["payload"]),
            row["access_reason"],
            row["canonical_url"],
            row["media_type"],
            row["storage_key"],
        )

    def load_chunk(self, project_id: str, source_id: str, version: int, locator: str) -> SourceChunk | None:
        row = self._db.execute(
            """SELECT payload FROM rs_chunks
               WHERE project_id=? AND source_id=? AND version=? AND locator=?""",
            (project_id, source_id, version, locator),
        ).fetchone()
        if row is None:
            return None
        return SourceChunk.model_validate_json(row["payload"])

    def chunks_for(self, project_id: str, source_id: str, version: int) -> tuple[SourceChunk, ...]:
        rows = self._db.execute(
            "SELECT payload FROM rs_chunks WHERE project_id=? AND source_id=? AND version=? ORDER BY locator",
            (project_id, source_id, version),
        )
        return tuple(SourceChunk.model_validate_json(row["payload"]) for row in rows)

    def save_claim(self, claim: Claim) -> Claim:
        if claim.support_status != "unreviewed":
            raise ValueError("the research store keeps ingested claims unreviewed")
        payload = claim.model_dump_json()
        with self.atomic():
            existing = self._db.execute(
                "SELECT payload FROM rs_claims WHERE project_id=? AND claim_id=? AND version=?",
                (claim.project_id, claim.claim_id, claim.version),
            ).fetchone()
            if existing is not None:
                if existing["payload"] != payload:
                    raise ValueError("claim version already exists with different content")
                return claim
            self._db.execute(
                "INSERT INTO rs_claims(project_id, claim_id, version, support_status, payload) VALUES (?, ?, ?, ?, ?)",
                (claim.project_id, claim.claim_id, claim.version, claim.support_status, payload),
            )
            for citation in claim.citations:
                self._db.execute(
                    """INSERT OR IGNORE INTO rs_citations(
                        project_id, claim_id, claim_version, source_id, source_version, locator
                    ) VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        claim.project_id,
                        claim.claim_id,
                        claim.version,
                        citation.source_id,
                        citation.version,
                        citation.locator,
                    ),
                )
        return claim

    def load_claim(self, project_id: str, claim_id: str, version: int) -> Claim:
        row = self._db.execute(
            "SELECT payload FROM rs_claims WHERE project_id=? AND claim_id=? AND version=?",
            (project_id, claim_id, version),
        ).fetchone()
        if row is None:
            raise KeyError(claim_id)
        return Claim.model_validate_json(row["payload"])

    def claim_origin(self, project_id: str, fingerprint: str | None, proposed: str) -> str:
        """One fingerprint maps to one origin, including across concurrent writers."""
        if not fingerprint:
            return proposed
        with self.atomic():
            self._db.execute(
                """INSERT OR IGNORE INTO rs_fingerprint_origins(
                    project_id, content_fingerprint, independent_origin_id
                ) VALUES (?, ?, ?)""",
                (project_id, fingerprint, proposed),
            )
            row = self._db.execute(
                """SELECT independent_origin_id FROM rs_fingerprint_origins
                   WHERE project_id=? AND content_fingerprint=?""",
                (project_id, fingerprint),
            ).fetchone()
        return str(row["independent_origin_id"]) if row else proposed

    def save_signal(
        self,
        signal: Signal,
        *,
        post_id: str | None,
        canonical: str,
        fingerprint: str | None,
        fictional: bool,
        route: str,
        expires_at: str | None = None,
        data_label: str | None = None,
    ) -> None:
        if route not in {"fixture", "curated", "live"}:
            raise ValueError("unknown signal route")
        with self.atomic():
            self._db.execute(
                """INSERT INTO rs_signals(
                    project_id, signal_id, version, platform, post_id, canonical_url, content_fingerprint,
                    classification, independent_origin_id, fictional, route, payload, expires_at, data_label
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    signal.project_id,
                    signal.signal_id,
                    signal.version,
                    signal.platform,
                    post_id,
                    canonical,
                    fingerprint,
                    signal.classification,
                    signal.independent_origin_id,
                    int(fictional),
                    route,
                    signal.model_dump_json(),
                    expires_at,
                    data_label,
                ),
            )

    def list_signals(self, project_id: str) -> list[sqlite3.Row]:
        return list(
            self._db.execute(
                "SELECT * FROM rs_signals WHERE project_id=? ORDER BY signal_id, version",
                (project_id,),
            )
        )

    def save_organisation(self, organisation: Organisation) -> Organisation:
        return self._save_entity(organisation, "rs_organisations", "organisation_id", ("public_identifier",))

    def list_organisations(self, project_id: str) -> list[Organisation]:
        rows = self._db.execute(
            "SELECT payload FROM rs_organisations WHERE project_id=? ORDER BY organisation_id, version",
            (project_id,),
        )
        return [Organisation.model_validate_json(row["payload"]) for row in rows]

    def save_relationship(self, relationship: Relationship) -> Relationship:
        return self._save_entity(
            relationship, "rs_relationships", "relationship_id", ("from_id", "to_id", "relationship_type")
        )

    def _save_entity(self, model, table, identity, columns):
        # Table and column names are constants chosen by the two store methods above.
        with self.atomic():
            row = self._db.execute(
                f"SELECT payload FROM {table} WHERE project_id=? AND {identity}=? ORDER BY version DESC LIMIT 1",
                (model.project_id, getattr(model, identity)),
            ).fetchone()
            if row is not None:
                previous = type(model).model_validate_json(row["payload"])
                if previous.model_dump(exclude={"version"}) == model.model_dump(exclude={"version"}):
                    return previous
                model = model.model_copy(update={"version": previous.version + 1})
            names = ("project_id", identity, "version", *columns, "payload")
            vals = [getattr(model, key) for key in names[:-1]] + [model.model_dump_json()]
            self._db.execute(
                f"INSERT INTO {table} ({','.join(names)}) VALUES ({','.join('?' for _ in names)})", vals
            )
            return model

    def list_relationships(self, project_id: str) -> list[Relationship]:
        rows = self._db.execute(
            "SELECT payload FROM rs_relationships WHERE project_id=? ORDER BY relationship_id, version",
            (project_id,),
        )
        return [Relationship.model_validate_json(row["payload"]) for row in rows]

    def save_consortium(
        self,
        *,
        project_id: str,
        record_id: str,
        version: int,
        external_id: str,
        grant_contribution: str | None,
        total_cost: str | None,
        payload: str,
    ) -> None:
        self._insert_model(
            """INSERT OR IGNORE INTO rs_consortium_projects(
                project_id, record_id, version, external_id, grant_contribution, total_cost, payload
            ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (project_id, record_id, version, external_id, grant_contribution, total_cost, payload),
        )

    def list_consortiums(self, project_id: str) -> list[sqlite3.Row]:
        return list(
            self._db.execute(
                "SELECT * FROM rs_consortium_projects WHERE project_id=? ORDER BY record_id, version",
                (project_id,),
            )
        )

    def _insert_model(self, sql: str, values: tuple) -> None:
        with self.atomic():
            self._db.execute(sql, values)

    def _load_capture(
        self, project_id: str, source_id: str, version: int
    ) -> tuple[Source, tuple[SourceChunk, ...]]:
        row = self._db.execute(
            "SELECT payload FROM rs_sources WHERE project_id=? AND source_id=? AND version=?",
            (project_id, source_id, version),
        ).fetchone()
        chunks = tuple(
            SourceChunk.model_validate_json(item["payload"])
            for item in self._db.execute(
                "SELECT payload FROM rs_chunks WHERE project_id=? AND source_id=? AND version=? ORDER BY locator",
                (project_id, source_id, version),
            )
        )
        return Source.model_validate_json(row["payload"]), chunks
