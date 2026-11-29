"""Document location, grants, and the fictional retrieval set. No network."""

import socket
import sqlite3
import time
import zlib
from dataclasses import fields
from fractions import Fraction

import pytest

from venturelab.documents import (
    DocumentStore,
    evaluate_fictional_retrieval,
    extract_document,
    extraction_capability,
)
from venturelab.documents import extract as pdf_extract
from venturelab.documents.extract import ChunkDraft, DocumentRejected, Extraction
from venturelab.review.retrieval import PassageKey, score_retrieval


def _pdf(pages: list[str], *, flate: bool = False) -> bytes:
    contents = []
    for text in pages:
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        contents.append(f"BT /F1 12 Tf 72 700 Td ({escaped}) Tj ET".encode())
    page_ids = []
    content_ids = []
    next_id = 4
    for _ in contents:
        page_ids.append(next_id)
        content_ids.append(next_id + 1)
        next_id += 2

    def obj(number: int, body: bytes) -> bytes:
        return f"{number} 0 obj\n".encode() + body + b"\nendobj\n"

    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    blobs = [
        obj(1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        obj(2, f"<< /Type /Pages /Count {len(pages)} /Kids [{kids}] >>".encode()),
        obj(3, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"),
    ]
    for page_id, content_id, stream in zip(page_ids, content_ids, contents, strict=True):
        blobs.append(
            obj(
                page_id,
                (
                    f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    f"/Contents {content_id} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
                ).encode(),
            )
        )
        payload, extra = stream, b""
        if flate:
            payload = zlib.compress(stream)
            extra = b" /Filter /FlateDecode"
        blobs.append(
            obj(
                content_id,
                b"<< /Length "
                + str(len(payload)).encode()
                + extra
                + b" >>\nstream\n"
                + payload
                + b"\nendstream",
            )
        )
    return b"%PDF-1.4\n" + b"".join(blobs) + b"%%EOF\n"


def test_pdf_decompression_budget_stops_a_many_stream_bomb():
    """Many highly compressible streams must not expand without a total cap."""
    started = time.perf_counter()
    bomb = _pdf(["\x00" * 500_000] * 20, flate=True)
    extracted = extract_document(bomb, "application/pdf")
    elapsed = time.perf_counter() - started
    assert extracted.status == "unsupported"
    assert extracted.chunks == ()
    assert "decompression budget" in extracted.capability_note
    assert elapsed < 2
    crowded = _pdf(["x"] * 140, flate=True)
    crowded_result = extract_document(crowded, "application/pdf")
    assert crowded_result.status == "unsupported"
    assert "stream count" in crowded_result.capability_note


def test_pdf_uses_docling_then_pypdf_and_falls_back(monkeypatch):
    def installed(name: str) -> bool:
        return name in {"docling", "pypdf"}

    monkeypatch.setattr(pdf_extract, "_pdf_backend_installed", installed)
    monkeypatch.setattr(
        pdf_extract,
        "_read_pdf_docling",
        lambda data: Extraction(
            "application/pdf",
            "extracted",
            "Extracted with Docling.",
            (ChunkDraft("page:1", 1, None, None, None, None, None, None, "from docling", "complete"),),
        ),
    )

    def unused_pypdf(data: bytes) -> Extraction:
        raise AssertionError("pypdf should not run when Docling returns text")

    monkeypatch.setattr(pdf_extract, "_read_pdf_pypdf", unused_pypdf)
    chosen = extract_document(b"%PDF-1.4\n", "application/pdf")
    assert chosen.chunks[0].text == "from docling"
    assert pdf_extract._active_pdf_backend() == "docling"

    monkeypatch.setattr(
        pdf_extract, "_read_pdf_docling", lambda data: (_ for _ in ()).throw(RuntimeError("docling down"))
    )
    monkeypatch.setattr(
        pdf_extract,
        "_read_pdf_pypdf",
        lambda data: Extraction(
            "application/pdf",
            "extracted",
            "Extracted with pypdf.",
            (ChunkDraft("page:1", 1, None, None, None, None, None, None, "from pypdf", "partial"),),
        ),
    )
    fallback = extract_document(b"%PDF-1.4\n", "application/pdf")
    assert fallback.chunks[0].text == "from pypdf"

    monkeypatch.setattr(
        pdf_extract, "_read_pdf_pypdf", lambda data: (_ for _ in ()).throw(RuntimeError("pypdf down"))
    )
    limited = extract_document(_pdf(["Readable page"]), "application/pdf")
    assert limited.chunks[0].text == "Readable page"
    assert "fallback" in limited.capability_note


def test_markdown_keeps_page_and_table_cell_locations():
    text = "Methods note\f# Costs\n:::table fees unit=GBP\nitem | amount_gbp\ninstallation | 6000\n:::\n"
    extracted = extract_document(text.encode(), "text/markdown")
    by_locator = {chunk.locator: chunk for chunk in extracted.chunks}
    cell = by_locator["page:2/section:Costs/heading:Costs/table:fees/row:1/col:amount_gbp/unit:GBP"]
    assert cell.text == "6000"
    assert cell.page == 2
    assert cell.extraction_quality == "complete"
    assert by_locator["page:1"].text == "Methods note"
    assert by_locator["page:1"].page == 1


def test_csv_keeps_formula_text_and_pdf_text_stays_on_its_page(tmp_path):
    csv_doc = extract_document(b"# unit: GBP\nitem,amount\ninstallation,=1+1\n", "text/csv")
    amount = next(chunk for chunk in csv_doc.chunks if chunk.column == "amount")
    assert amount.text == "=1+1"
    assert amount.unit == "GBP"
    assert amount.locator == "page:1/table:csv/row:1/col:amount/unit:GBP"
    pdf = extract_document(_pdf(["Page one text", "Page two text"], flate=True), "application/pdf")
    assert [chunk.page for chunk in pdf.chunks] == [1, 2]
    assert [chunk.text for chunk in pdf.chunks] == ["Page one text", "Page two text"]
    assert pdf.chunks[0].extraction_quality == "partial"
    assert "fallback" in pdf.capability_note
    assert extraction_capability()["active_pdf_extractor"] == "limited_text"
    encrypted = extract_document(b"%PDF-1.4\n1 0 obj\n<< /Encrypt 2 0 R >>\nendobj\n", "application/pdf")
    assert encrypted.status == "unsupported"
    assert encrypted.chunks == ()
    store = DocumentStore(tmp_path / "docs.sqlite")
    stored = store.upload(
        "project-a",
        b"%PDF-1.4\n1 0 obj\n<< /Encrypt 2 0 R >>\nendobj\n",
        media_type="application/pdf",
        category="project_inventor",
        fictional=True,
        permitted_processing=("local",),
        document_id="doc-locked",
    )
    assert stored.extraction_status == "unsupported"
    assert stored.chunk_count == 0
    assert store.search("project-a", "secret", destination="local").allowed == ()


def test_index_versions_grants_and_project_scope(tmp_path):
    db = tmp_path / "shared.sqlite"
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE wf_version(version INTEGER PRIMARY KEY)")
        connection.execute("INSERT INTO wf_version VALUES (3)")
    store = DocumentStore(db, max_bytes=200)
    first = store.upload(
        "project-a",
        b"OLDTOKENONLY alpha\n",
        media_type="text/plain",
        category="external_intelligence",
        fictional=True,
        permitted_processing=("local",),
        document_id="doc-note",
        filename="../../etc/passwd",
    )
    replay = store.upload(
        "project-a",
        b"OLDTOKENONLY alpha\n",
        media_type="text/plain",
        category="external_intelligence",
        fictional=True,
        permitted_processing=("local",),
        document_id="doc-note",
        filename="../../etc/passwd",
    )
    assert replay.replayed is True and replay.version == first.version == 1
    with sqlite3.connect(db) as connection:
        assert connection.execute("SELECT filename FROM doc_documents").fetchone()[0] == "passwd"
    second = store.upload(
        "project-a",
        b"beta only\n",
        media_type="text/plain",
        category="external_intelligence",
        fictional=True,
        permitted_processing=("local",),
        document_id="doc-note",
    )
    assert second.version == 2 and second.replayed is False
    assert store.search("project-a", "OLDTOKENONLY", destination="local").allowed == ()
    pinned = store.search("project-a", "OLDTOKENONLY", destination="local", version=1)
    assert pinned.allowed[0].text == "OLDTOKENONLY alpha"
    assert pinned.allowed[0].version == 1
    store.upload(
        "project-b",
        b"OLDTOKENONLY from the other project\n",
        media_type="text/plain",
        category="external_intelligence",
        fictional=True,
        permitted_processing=("local",),
        document_id="doc-note",
    )
    own = store.search("project-a", "OLDTOKENONLY", destination="local", version=1)
    assert {hit.project_id for hit in own.allowed} == {"project-a"}
    private = store.upload(
        "project-a",
        b"PRIVATETOKEN inventor note\n",
        media_type="text/plain",
        category="project_inventor",
        fictional=True,
        permitted_processing=(),
        document_id="doc-private",
    )
    hidden = store.search("project-a", "PRIVATETOKEN", destination="xai_api")
    assert hidden.allowed == ()
    assert hidden.withheld[0].document_id == private.document_id
    assert "text" not in {item.name for item in fields(hidden.withheld[0])}
    with sqlite3.connect(db) as connection:
        assert connection.execute("SELECT version FROM wf_version").fetchone()[0] == 3
    with pytest.raises(DocumentRejected):
        store.upload(
            "project-a",
            b"x" * 201,
            media_type="text/plain",
            category="external_intelligence",
            fictional=True,
            permitted_processing=("local",),
        )


def test_fictional_retrieval_scores_and_withholds_without_network(tmp_path, monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("retrieval evaluation opened a network connection")

    monkeypatch.setattr(socket, "create_connection", refuse)
    store = DocumentStore(tmp_path / "retrieval.sqlite")
    reports = {item["question_id"]: item for item in evaluate_fictional_retrieval(store, "project-fixture")}
    for question_id in ("q-assessment-outputs", "q-installation-cell", "q-assumption-share"):
        report = reports[question_id]
        assert report["scored"] is True
        assert report["hits"] == 1
        assert report["recall"] == Fraction(1, 1)
        assert report["reciprocal_rank"] == Fraction(1, 1)
        assert report["disclosed_out_of_scope"] == ()
    assert "table:fees" in reports["q-installation-cell"]["top_locator"]
    assert reports["q-installation-cell"]["fictional_hits"] == (True,)
    assert reports["q-installation-cell"]["demo_labels"] == ("DEMO / FIXTURE",)
    assert reports["q-assessment-outputs"]["demo_labels"] == (None,)
    remote = reports["q-installation-remote"]
    assert remote["scored"] is False
    assert remote["allowed_from_annotated_document"] == []
    assert remote["withheld_documents"] == ("doc-fixture-costs",)
    installation = store.search("project-fixture", "celltokeninstall6000", destination="local")
    permitted = frozenset(store.passage_keys("project-fixture"))
    foreign = PassageKey("project-other", "doc-foreign", 1, "page:1")
    returned = [
        PassageKey(hit.project_id, hit.document_id, hit.version, hit.locator) for hit in installation.allowed
    ]
    audited = score_retrieval(
        frozenset(key for key in permitted if key.source_id == "doc-fixture-costs"),
        [*returned, foreign],
        permitted=permitted,
        k=5,
    )
    assert foreign in audited.disclosed_out_of_scope
    assert extraction_capability()["network_used"] is False
    assert extraction_capability()["embeddings"] is False
    assert extraction_capability()["pdf_tables"] is False


def test_category_filter_does_not_mix_a_contradictory_note(tmp_path):
    store = DocumentStore(tmp_path / "cats.sqlite")
    evaluate_fictional_retrieval(store, "project-fixture")
    costs = store.search(
        "project-fixture", "FICTIONAL", destination="local", category="project_inventor", k=10
    )
    assert costs.allowed
    assert {hit.category for hit in costs.allowed} == {"project_inventor"}
    assert all(hit.fictional for hit in costs.allowed)
    public = store.chunks("project-fixture", "doc-public-assessments")
    assert public[0].fictional is False
    assert "were not stated" in public[0].text
