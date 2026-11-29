"""Edge paths for the proposal handlers and the PDF readers."""

import sys
import types
from io import BytesIO

import pytest

from venturelab.curriculum import CurriculumStore
from venturelab.curriculum.backend import (
    ApiError,
    add_requirement,
    appraise,
    query_documents,
    read_curriculum,
    read_experiments,
    read_lesson,
    submit_artifact,
    submit_assessment,
    submit_experiment,
    submit_explanation,
    submit_funding_scenario,
    submit_outcome,
    upload_document,
)
from venturelab.documents import extract as pdf_extract
from venturelab.documents.extract import DocumentRejected
from venturelab.documents.store import DocumentStore


def _curriculum(tmp_path):
    store = CurriculumStore(tmp_path / "curriculum.sqlite")
    store.install_public_baseline("project-a")
    return store


def test_handler_errors_and_successful_requirement(tmp_path):
    store = _curriculum(tmp_path)
    with pytest.raises(ApiError) as missing:
        read_curriculum(store, "project-a", 9)
    assert missing.value.code == "not_found"
    assert missing.value.body()["retryable"] is False
    with pytest.raises(ApiError) as incomplete:
        add_requirement(store, "project-a", {"requirement_id": "x"}, expected_version=1)
    assert incomplete.value.code == "invalid_requirement"
    with pytest.raises(ApiError) as stale:
        add_requirement(
            store,
            "project-a",
            {
                "requirement_id": "req-practice-note",
                "deliverable": "practice note",
                "workflow_id": "venturelab-publish",
                "basis": "practice",
                "source_id": "user-practice",
                "locator": "user-selected practice requirement",
                "word_limit": 400,
                "permitted_processing": ["local"],
                "alignment_status": "provisional",
            },
            expected_version=4,
        )
    assert stale.value.code == "version_conflict"
    added = add_requirement(
        store,
        "project-a",
        {
            "requirement_id": "req-practice-note",
            "deliverable": "practice note",
            "workflow_id": "venturelab-publish",
            "basis": "practice",
            "source_id": "user-practice",
            "locator": "user-selected practice requirement",
            "word_limit": 400,
            "permitted_processing": ["local"],
            "alignment_status": "provisional",
        },
        expected_version=1,
    )
    assert added["version"] == 2
    first = add_requirement(
        store,
        "project-a",
        {
            "requirement_id": "req-pack-a",
            "deliverable": "commercial feasibility report",
            "workflow_id": "venturelab-publish",
            "basis": "cohort",
            "source_id": "pack-a",
            "locator": "page 2",
            "word_limit": 1000,
            "permitted_processing": ["local"],
            "alignment_status": "confirmed",
        },
        expected_version=2,
    )
    with pytest.raises(ApiError) as conflict:
        add_requirement(
            store,
            "project-a",
            {
                "requirement_id": "req-pack-b",
                "deliverable": "commercial feasibility report",
                "workflow_id": "venturelab-publish",
                "basis": "cohort",
                "source_id": "pack-b",
                "locator": "page 3",
                "word_limit": 800,
                "permitted_processing": ["local"],
                "alignment_status": "confirmed",
            },
            expected_version=first["version"],
        )
    assert conflict.value.code == "constraint_conflict"
    with pytest.raises(ApiError) as unknown:
        read_lesson(store, "project-a", "not-a-concept")
    assert unknown.value.code == "not_found"
    with pytest.raises(ApiError):
        submit_explanation(store, "project-a", "entrepreneurship", "too short")
    with pytest.raises(ApiError):
        submit_artifact(store, "project-a", "entrepreneurship", "art-1", "not-a-kind")
    with pytest.raises(ApiError):
        submit_experiment(store, "project-a", {"experiment_id": "exp-1"})
    opened = submit_experiment(
        store,
        "project-a",
        {
            "experiment_id": "exp-1",
            "hypothesis": "A buyer will request a meeting.",
            "expected_observation": "A named buyer asks for a date.",
            "stopping_criterion": "Stop after five visits.",
            "owner": "analyst-owner",
            "fictional": True,
        },
    )
    assert opened["demo_label"] == "DEMO / FIXTURE"
    with pytest.raises(ApiError, match="reference"):
        submit_outcome(
            store,
            "project-a",
            "exp-1",
            {"evidence_kind": "interview", "observation": "No reference was stored."},
        )
    summary = read_experiments(store, "project-a")
    assert summary["experiments"][0]["support_class"] == "planned"
    with pytest.raises(ApiError):
        submit_funding_scenario(store, "project-a", {"scenario_id": "base"})
    with pytest.raises(ApiError) as bad_method:
        appraise({"method": "npv"})
    assert bad_method.value.code == "invalid_appraisal"
    with pytest.raises(ApiError):
        appraise({"method": "dcf", "currency": "GBP"})
    documents = DocumentStore(tmp_path / "docs.sqlite")
    with pytest.raises(ApiError):
        upload_document(documents, "project-a", data=b"hello", body={"media_type": "text/plain"})
    stored = upload_document(
        documents,
        "project-a",
        data=b"FICTIONAL hello tokenalpha\n",
        body={
            "media_type": "text/plain",
            "category": "working_assumptions",
            "fictional": True,
            "permitted_processing": ["local"],
            "document_id": "doc-edge",
        },
    )
    assert stored["demo_label"] == "DEMO / FIXTURE"
    with pytest.raises(ApiError):
        query_documents(documents, "project-a", {})
    found = query_documents(documents, "project-a", {"query": "tokenalpha", "destination": "local"})
    assert found["allowed"][0]["demo_label"] == "DEMO / FIXTURE"
    hidden = query_documents(documents, "project-a", {"query": "tokenalpha", "destination": "xai_api"})
    assert hidden["allowed"] == []
    assert hidden["withheld"][0]["document_id"] == "doc-edge"
    with pytest.raises(ApiError) as assessment:
        submit_assessment(store, "project-a", "entrepreneurship", {"actor": "automated-report-pipeline"})
    assert assessment.value.code == "invalid_assessment"


def test_text_and_table_rejections():
    with pytest.raises(DocumentRejected, match="bytes"):
        pdf_extract.extract_document(b"", "text/plain")
    with pytest.raises(DocumentRejected, match="media type"):
        pdf_extract.extract_document(b"hello", "image/png")
    with pytest.raises(DocumentRejected, match="UTF-8"):
        pdf_extract.extract_document(b"\xff", "text/plain")
    with pytest.raises(DocumentRejected, match="no extractable"):
        pdf_extract.extract_document(b"   \n", "text/plain")
    with pytest.raises(DocumentRejected, match="closing"):
        pdf_extract.extract_document(b":::table fees unit=GBP\nitem | amount\n", "text/markdown")
    with pytest.raises(DocumentRejected, match="heading"):
        pdf_extract.extract_document(b"#\n", "text/markdown")
    with pytest.raises(DocumentRejected, match="directive"):
        pdf_extract.extract_document(b":::table \n:::\n", "text/markdown")
    with pytest.raises(DocumentRejected, match="header"):
        pdf_extract.extract_document(b":::table fees\nonly\n:::\n", "text/markdown")
    with pytest.raises(DocumentRejected, match="unique"):
        pdf_extract.extract_document(b":::table fees\nitem | item\na | b\n:::\n", "text/markdown")
    with pytest.raises(DocumentRejected, match="match its header"):
        pdf_extract.extract_document(b":::table fees\nitem | amount\nonly-one\n:::\n", "text/markdown")
    with pytest.raises(DocumentRejected, match="cannot be empty"):
        pdf_extract.extract_document(b"# Bad/heading\ntext\n", "text/markdown")
    long = ("word " * 300).encode()
    parts = pdf_extract.extract_document(long, "text/plain")
    assert any("part:" in chunk.locator for chunk in parts.chunks)
    packed = pdf_extract.extract_document(b"Z" * 900, "text/plain")
    assert len(packed.chunks) > 1
    with pytest.raises(DocumentRejected, match="CSV"):
        pdf_extract.extract_document(b"only\n", "text/csv")
    with pytest.raises(DocumentRejected, match="columns"):
        pdf_extract.extract_document(b"item,item\na,b\n", "text/csv")
    with pytest.raises(DocumentRejected, match="CSV row"):
        pdf_extract.extract_document(b"item,amount\nonly\n", "text/csv")
    blank = pdf_extract.extract_document(
        b":::table fees unit=GBP\nitem | amount\ninstallation | \n:::\n", "text/markdown"
    )
    assert len(blank.chunks) == 1


def test_pdf_operator_and_library_readers(monkeypatch):
    pieces = pdf_extract._pdf_text(b"[(Hello) -10 ( there)] TJ <4869> Tj (\\n\\(\\)) Tj <41> Tj")
    assert "Hello there" in "".join(pieces)
    assert "Hi" in "".join(pieces)
    assert pdf_extract._pdf_text(b"[<48 69>] TJ") == ["Hi"]
    with pytest.raises(DocumentRejected, match="invalid"):
        pdf_extract._hex_string(b"<4G>", 0)
    with pytest.raises(DocumentRejected):
        pdf_extract._literal(b"(unterminated", 0)
    with pytest.raises(DocumentRejected):
        pdf_extract._hex_string(b"<4", 0)
    with pytest.raises(DocumentRejected):
        pdf_extract._array_strings(b"[(hi)", 0)
    with pytest.raises(DocumentRejected, match="PDF bytes"):
        pdf_extract.extract_document(b"not a pdf", "application/pdf")
    bare = pdf_extract.extract_document(b"%PDF-1.4\n", "application/pdf")
    assert bare.status == "unsupported"
    corrupt = (
        b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Count 1 /Kids [3 0 R] >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>\nendobj\n"
        b"4 0 obj\n<< /Filter /FlateDecode /Length 4 >>\nstream\nxxxx\nendstream\nendobj\n"
    )
    unreadable = pdf_extract.extract_document(corrupt, "application/pdf")
    assert unreadable.status == "unsupported"
    truncated = pdf_extract.extract_document(
        b"%PDF-1.4\n1 0 obj\n<< /Length 3 >>\nstream\nabc\nendobj\n",
        "application/pdf",
    )
    assert "truncated" in truncated.capability_note

    page = types.SimpleNamespace(extract_text=lambda: "Stub page")
    encrypted_page = types.SimpleNamespace(extract_text=lambda: "")

    class Reader:
        def __init__(self, stream):
            self.is_encrypted = False
            self.pages = [page]

    from pypdf import PdfWriter

    document = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(72, 72)
    writer.write(document)
    content = document.getvalue()
    module = types.ModuleType("pypdf")
    module.PdfReader = Reader
    monkeypatch.setitem(sys.modules, "pypdf", module)
    parsed = pdf_extract._read_pdf_pypdf(content)
    assert parsed.chunks[0].text == "Stub page"
    module.PdfReader = lambda stream: types.SimpleNamespace(is_encrypted=True, pages=[encrypted_page])
    assert pdf_extract._read_pdf_pypdf(content).status == "unsupported"
    module.PdfReader = lambda stream: types.SimpleNamespace(is_encrypted=False, pages=[encrypted_page])
    assert pdf_extract._read_pdf_pypdf(content).status == "unsupported"

    class Document:
        def export_to_markdown(self):
            return "# Costs\n:::table fees unit=GBP\nitem | amount\ninstallation | 1\n:::\n"

    class EmptyDocument:
        def export_to_markdown(self):
            return "   "

    documents = [Document(), EmptyDocument()]

    class Converter:
        def convert(self, path):
            assert str(path).endswith("upload.pdf")
            return types.SimpleNamespace(document=documents.pop(0))

    converter_mod = types.ModuleType("docling.document_converter")
    converter_mod.DocumentConverter = Converter
    monkeypatch.setitem(sys.modules, "docling", types.ModuleType("docling"))
    monkeypatch.setitem(sys.modules, "docling.document_converter", converter_mod)
    converted = pdf_extract._read_pdf_docling(b"%PDF-1.4\n")
    assert any(chunk.table_id == "fees" for chunk in converted.chunks)
    Converter.document = EmptyDocument()
    assert pdf_extract._read_pdf_docling(b"%PDF-1.4\n").status == "unsupported"
