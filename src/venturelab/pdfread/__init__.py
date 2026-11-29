"""Shared, capped PDF text reader.

This module is the only PDF decoder in the repository. Research extraction
calls it. Other packages should call it too rather than inflate streams
themselves. Hand-parsed text is always partial. pypdf is used when it is
installed; otherwise the capped fallback parser runs.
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
