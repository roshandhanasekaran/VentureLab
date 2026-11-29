"""Local document ingestion, location-preserving chunks, and FTS retrieval."""

from .evaluation import evaluate_fictional_retrieval, load_fictional_corpus
from .extract import Extraction, extract_document, extraction_capability
from .store import DocumentStore, Hit, SearchResult

__all__ = [
    "DocumentStore",
    "Extraction",
    "Hit",
    "SearchResult",
    "evaluate_fictional_retrieval",
    "extraction_capability",
    "extract_document",
    "load_fictional_corpus",
]
