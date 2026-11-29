"""Resolve immutable passages and current processing grants at the point of use."""

import json
from datetime import UTC, datetime
from hashlib import sha256

from sqlalchemy import inspect, text

from venturelab.contracts import Project, Source, SourceChunk, SourceRef
from venturelab.errors import AppError, NotFound
from venturelab.handoff import Extract

DESTINATIONS = {"local", "native_grok", "xai_api", "typesafe"}


PRIVATE_CATEGORIES = {"customer_interview": "interview_notes", "paid_pilot": "paid_pilot_contract"}


def _rows(session, sql, **params):
    return session.execute(text(sql), params).mappings()


def _exists(session, table):
    return inspect(session.connection()).has_table(table)


def catalog(session, project_id, *, source_id=None, version=None):
    """List revisions without reading passage text, including historical versions."""
    result = []
    if _exists(session, "rs_sources"):
        for row in _rows(
            session,
            """SELECT payload FROM rs_sources WHERE project_id=:p
                AND (:s IS NULL OR source_id=:s) AND (:v IS NULL OR version=:v)""",
            p=project_id,
            s=source_id,
            v=version,
        ):
            result.append(Source.model_validate_json(row["payload"]))
    if _exists(session, "doc_documents"):
        for row in _rows(
            session,
            """SELECT * FROM doc_documents WHERE project_id=:p
                AND (:s IS NULL OR document_id=:s) AND (:v IS NULL OR version=:v)""",
            p=project_id,
            s=source_id,
            v=version,
        ):
            result.append(
                Source.model_validate(
                    {
                        "schema_version": 1,
                        "project_id": project_id,
                        "source_id": row["document_id"],
                        "version": row["version"],
                        "original_file_id": row["document_id"],
                        "title": row["filename"] or row["document_id"],
                        "retrieved_at": datetime.fromisoformat(row["created_at"]),
                        "content_hash": row["content_hash"],
                        "source_type": PRIVATE_CATEGORIES.get(row["category"], "document"),
                        "access_status": "accessible"
                        if row["extraction_status"] == "extracted"
                        else "unavailable",
                        "permitted_processing": ["local"],
                        "independent_origin_id": row["document_id"],
                        "data_label": "fixture" if row["fictional"] else "curated_unverified",
                    }
                )
            )
    refs = {(r.source_id, r.version) for r in result}
    if len(refs) != len(result):
        raise AppError("ambiguous_source", "A source identifier names two collections.", 409)
    return sorted(result, key=lambda r: (r.source_id, r.version))


def project_grants(project):
    policy = (project.source_policy_json or {}).get("permitted_processing", ["local"])
    return sorted(DESTINATIONS.intersection(policy))


def version_grants(session, project, source):
    """Only application-granted destinations apply. Imported permission fields are untrusted."""
    if (
        _exists(session, "rs_signals")
        and _rows(
            session,
            """SELECT 1 FROM rs_signals WHERE project_id=:p
        AND json_extract(payload,'$.source.source_id')=:s AND json_extract(payload,'$.source.version')=:v
        AND (data_label='purged' OR julianday(expires_at)<=julianday('now')) LIMIT 1""",
            p=project.id,
            s=source.source_id,
            v=source.version,
        ).first()
    ):
        return []
    permissions = {"local"}
    if source.original_file_id == source.source_id and _exists(session, "doc_grants"):
        permissions = {
            r["destination"]
            for r in _rows(
                session,
                """SELECT destination FROM doc_grants
            WHERE project_id=:p AND document_id=:s AND version=:v""",
                p=project.id,
                s=source.source_id,
                v=source.version,
            )
        }
    if _exists(session, "app_passage_grants"):
        row = _rows(
            session,
            """SELECT destinations FROM app_passage_grants
            WHERE project_id=:p AND source_id=:s AND version=:v""",
            p=project.id,
            s=source.source_id,
            v=source.version,
        ).first()
        if row is not None:
            permissions = set(json.loads(row["destinations"]))
    if source.source_type in PRIVATE_CATEGORIES.values():
        permissions.intersection_update({"local"})
    return sorted(permissions.intersection(project_grants(project)))


def set_grants(session, project, source_id, version, destinations, *, purpose="Operator processing decision"):
    source = find_version(session, project.id, source_id, version)
    if source.source_type in PRIVATE_CATEGORIES.values() and set(destinations) - {"local"}:
        raise AppError(
            "private_evidence", "Interview and payment notes are restricted to local processing.", 403
        )
    if not set(destinations) <= DESTINATIONS:
        raise AppError("invalid_destination", "Unknown processing destination.", 422)
    session.execute(
        text("""CREATE TABLE IF NOT EXISTS app_passage_grants (
        project_id TEXT NOT NULL, source_id TEXT NOT NULL, version INTEGER NOT NULL, destinations TEXT NOT NULL,
        PRIMARY KEY(project_id,source_id,version))""")
    )
    session.execute(
        text("""INSERT INTO app_passage_grants VALUES (:p,:s,:v,:d)
        ON CONFLICT(project_id,source_id,version) DO UPDATE SET destinations=excluded.destinations"""),
        dict(p=project.id, s=source_id, v=version, d=json.dumps(sorted(set(destinations)))),
    )
    session.execute(
        text("""CREATE TABLE IF NOT EXISTS app_passage_grant_events (
        event_id INTEGER PRIMARY KEY, project_id TEXT NOT NULL, source_id TEXT NOT NULL,
        version INTEGER NOT NULL, destinations TEXT NOT NULL, actor TEXT NOT NULL, purpose TEXT NOT NULL,
        created_at TEXT NOT NULL)""")
    )
    session.execute(
        text("""INSERT INTO app_passage_grant_events
        (project_id,source_id,version,destinations,actor,purpose,created_at) VALUES (:p,:s,:v,:d,:a,:why,:at)"""),
        dict(
            p=project.id,
            s=source_id,
            v=version,
            d=json.dumps(sorted(destinations)),
            a="local-operator",
            why=purpose,
            at=datetime.now(UTC).isoformat(),
        ),
    )
    return version_grants(session, project, source)


def find_version(session, project_id, source_id, version):
    for source in catalog(session, project_id, source_id=source_id, version=version):
        return source
    raise NotFound("source version")


def passages(session, project, source, destination="local"):
    grants = version_grants(session, project, source)
    if destination not in grants:
        raise AppError(
            "processing_denied", "The current project and source grants do not allow this destination.", 403
        )
    if source.access_status not in {"accessible", "partial"}:
        return []
    if source.original_file_id == source.source_id and _exists(session, "doc_documents"):
        params = dict(p=project.id, s=source.source_id, v=source.version)
        if _rows(
            session,
            """SELECT 1 FROM doc_documents WHERE project_id=:p AND document_id=:s AND version=:v""",
            **params,
        ).first():
            rows = _rows(
                session,
                """SELECT * FROM doc_chunks WHERE project_id=:p AND document_id=:s AND version=:v
                ORDER BY page, rowid""",
                **params,
            )
            return [
                SourceChunk(
                    schema_version=1,
                    project_id=project.id,
                    chunk_id=row["chunk_id"],
                    source=SourceRef(
                        source_id=source.source_id,
                        version=source.version,
                        locator=f"{row['locator']}#chunk={row['chunk_id']}",
                    ),
                    text=row["text"],
                    extraction_quality=row["extraction_quality"],
                )
                for row in rows
            ]
    return [
        SourceChunk.model_validate_json(row["payload"])
        for row in _rows(
            session,
            """
        SELECT payload FROM rs_chunks WHERE project_id=:p AND source_id=:s AND version=:v ORDER BY locator""",
            p=project.id,
            s=source.source_id,
            v=source.version,
        )
    ]


def resolve(session, project, ref, destination):
    source = find_version(session, project.id, ref.source_id, ref.version)
    for chunk in passages(session, project, source, destination):
        if chunk.source.locator == ref.locator:
            return Extract(
                source.model_copy(update={"permitted_processing": version_grants(session, project, source)}),
                chunk,
            )
    raise NotFound("source passage")


def native_inputs(session, project, *, pins=None):
    policy = project_grants(project)
    if "native_grok" not in policy:
        raise AppError("processing_denied", "This project does not allow native processing.", 403)
    envelope = Project.model_validate(
        dict(
            schema_version=1,
            project_id=project.id,
            name=project.name,
            objective=project.objective or "Project research",
            geography=project.geography or "Unspecified",
            reporting_currency=project.reporting_currency,
            requirements_version=project.version,
            created_at=datetime.fromisoformat(project.created_at),
            updated_at=datetime.fromisoformat(project.updated_at),
            source_policy=policy,
        )
    )
    if pins is not None:
        refs = []
        for pin in pins:
            if isinstance(pin, SourceRef):
                refs.append(pin)
            elif isinstance(pin, dict):
                refs.append(
                    SourceRef(source_id=pin["source_id"], version=pin["version"], locator=pin["locator"])
                )
            else:
                refs.append(SourceRef(source_id=pin[0], version=pin[1], locator=pin[2]))
        return envelope, [resolve(session, project, ref, "native_grok") for ref in refs]
    latest = {s.source_id: s for s in catalog(session, project.id)}
    extracts = []
    for source in latest.values():
        grants = version_grants(session, project, source)
        if "native_grok" in grants:
            allowed = source.model_copy(update={"permitted_processing": grants})
            extracts.extend(Extract(allowed, c) for c in passages(session, project, source, "native_grok"))
    return envelope, extracts


def entity_key(ref):
    return "passage-" + sha256(ref.model_dump_json().encode()).hexdigest()[:32]


def search_titles(session, query, *, limit=20):
    """Find matching canonical sources without exposing private passage text."""
    result = []
    params = {"q": query, "n": limit}
    if _exists(session, "doc_documents"):
        result.extend(
            _rows(
                session,
                """SELECT project_id,document_id AS id,MAX(version) AS version,
            COALESCE(filename,document_id) AS title FROM doc_documents
            WHERE instr(lower(COALESCE(filename,document_id)),lower(:q))>0
            GROUP BY project_id,document_id ORDER BY project_id,document_id LIMIT :n""",
                **params,
            )
        )
    if _exists(session, "rs_sources"):
        result.extend(
            _rows(
                session,
                """SELECT project_id,source_id AS id,MAX(version) AS version,
            json_extract(payload,'$.title') AS title FROM rs_sources
            WHERE instr(lower(json_extract(payload,'$.title')),lower(:q))>0
            GROUP BY project_id,source_id ORDER BY project_id,source_id LIMIT :n""",
                **params,
            )
        )
    return [dict(row) for row in result[:limit]]


def signal_views(session, project):
    """Project canonical captures onto the original dashboard view, suppressing withdrawn copies."""
    result, owned = [], set()
    if not _exists(session, "rs_signals"):
        return result, owned
    for row in _rows(
        session,
        "SELECT payload,data_label,fictional FROM rs_signals WHERE project_id=:p ORDER BY signal_id,version",
        p=project.id,
    ):
        item = json.loads(row["payload"])
        owned.add(item["original_url"])
        ref = item["source"]
        source = find_version(session, project.id, ref["source_id"], ref["version"])
        if "local" not in version_grants(session, project, source):
            continue
        result.append(
            {
                **item,
                "id": item["signal_id"],
                "permalink": item["original_url"],
                "author": item.get("author_or_organisation"),
                "excerpt": item["excerpt_or_paraphrase"],
                "created_at": item["retrieved_at"],
                "data_class": "fixture"
                if row["fictional"]
                else ("external" if row["data_label"] == "real" else "user"),
                "fictional": bool(row["fictional"]),
                "demo_label": "DEMO / FIXTURE" if row["fictional"] else None,
                "data_label": row["data_label"],
            }
        )
    return result, owned
