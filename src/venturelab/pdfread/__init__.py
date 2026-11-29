"""Compatibility API for bounded page reading.

The portal and research ingestion use the shared untrusted-input parser in
venturelab.documents.extract. This module retains the page-oriented interface
and limits used by standalone readers.
"""

from venturelab.pdfread.reader import (
    EXTRACTOR_VERSION,
    MAX_UNCOMPRESSED_BYTES,
    PdfDocument,
    PdfLimits,
    PdfPage,
    read_pdf,
)

__all__ = [
    "EXTRACTOR_VERSION",
    "MAX_UNCOMPRESSED_BYTES",
    "PdfDocument",
    "PdfLimits",
    "PdfPage",
    "read_pdf",
]
