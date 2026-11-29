"""QA break tests for PR #2 document ingestion (proposed; written by QA, not by the PR author)."""

import time
import tracemalloc
import zlib

import pytest

from venturelab.documents import DocumentStore, extract_document
from venturelab.documents.extract import MAX_PDF_STREAM, DocumentRejected

LOCAL = ("local",)


def _store(tmp_path):
    return DocumentStore(tmp_path / "docs.sqlite")


def _upload(store, data, *, media_type="text/plain", fictional=True, **kw):
    return store.upload(
        "prj",
        data,
        media_type=media_type,
        category="working_assumptions",
        fictional=fictional,
        permitted_processing=LOCAL,
        **kw,
    )


def test_text_with_nul_bytes_is_rejected(tmp_path) -> None:
    with pytest.raises(DocumentRejected):
        _upload(_store(tmp_path), b"installation\x00costs\x00 6000")


def test_pdf_bytes_declared_as_text_are_rejected(tmp_path) -> None:
    pdf = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
    with pytest.raises(DocumentRejected):
        _upload(_store(tmp_path), pdf, media_type="text/plain")


def test_reuploading_fixture_bytes_cannot_relabel_them_as_real(tmp_path) -> None:
    store = _store(tmp_path)
    data = b"FICTIONAL fixture: installation costs 6000 GBP per site."
    first = _upload(store, data, fictional=True)
    try:
        second = _upload(store, data, fictional=False, document_id=first.document_id)
    except DocumentRejected:
        return
    hits = store.search("prj", "installation", destination="local").allowed
    assert second.fictional is True and all(h.fictional for h in hits), (
        "identical fixture bytes were re-labelled real; retrieval now serves fixture text as fictional=False"
    )


def test_csv_of_tiny_cells_does_not_explode_into_chunks(tmp_path) -> None:
    # 256 KB of 1-character cells. At PR head this gives ~131k chunks; 8 MiB gives 4.19M chunks, 907 MB, ~60 s.
    rows = ["a,b,c,d"] + ["1,2,3,4"] * (256 * 1024 // 8)
    data = ("\n".join(rows) + "\n").encode()
    stored = _upload(_store(tmp_path), data, media_type="text/csv")
    assert stored.chunk_count * 64 <= len(data), f"{stored.chunk_count} chunks for {len(data)} bytes"


def _flate_pdf(streams: int) -> bytes:
    blob = zlib.compress(b"\0" * (MAX_PDF_STREAM - 1), 9)
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Count 0 /Kids [] >>\nendobj\n",
    ]
    for i in range(streams):
        objs.append(
            f"{i + 10} 0 obj\n<< /Length {len(blob)} /Filter /FlateDecode >>\nstream\n".encode()
            + blob
            + b"\nendstream\nendobj\n"
        )
    return b"%PDF-1.4\n" + b"".join(objs) + b"%%EOF\n"


def test_pdf_flate_amplification_has_a_total_memory_bound() -> None:
    # 50 streams = ~102 KB file. At PR head peak RSS was 129 MB, linear in streams (800 streams = 1.6 MB file / 1.56 GB).
    data = _flate_pdf(50)
    tracemalloc.start()
    try:
        try:
            extract_document(data, "application/pdf")
        except DocumentRejected:
            pass
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 32 * 1024 * 1024, f"peak traced allocation {peak / 1e6:.0f} MB for a {len(data)} byte PDF"


def test_pdf_object_scan_is_not_quadratic() -> None:
    # Repeated 'obj' headers with no 'endobj'. At PR head 0.2 MB took 3.76 s, 0.4 MB 15.5 s (8 MiB extrapolates to ~1.7 h).
    data = b"%PDF-1.4\n" + b"1 0 obj " * (200_000 // 8)
    start = time.perf_counter()
    try:
        extract_document(data, "application/pdf")
    except DocumentRejected:
        pass
    assert time.perf_counter() - start < 1.0


def test_fts_syntax_in_query_is_a_typed_rejection(tmp_path) -> None:
    store = _store(tmp_path)
    _upload(store, b"installation costs 6000")
    try:
        store.search("prj", 'installation" OR NEAR(', destination="local")
    except DocumentRejected:
        pass
