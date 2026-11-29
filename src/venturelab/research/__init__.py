"""Permitted research collection for VentureLab.

Live network calls stay off unless ``VENTURELAB_RESEARCH_LIVE`` is true.
This package does not modify workflow, review or finance modules. It calls
their public functions and stores its own ``rs_`` records.
"""

from venturelab.research.capture import CaptureResult, capture_fetched
from venturelab.research.catalog import Capability, capabilities
from venturelab.research.citations import OpenedCitation, link_claim, open_claim_source
from venturelab.research.config import ResearchConfig
from venturelab.research.dedup import deduplicate
from venturelab.research.http import FetchSession
from venturelab.research.pipeline import ResearchConclusion, adjudicate_stored, conclude
from venturelab.research.public_data import ingest_public_payload
from venturelab.research.social import import_curated_post
from venturelab.research.store import ResearchStore

__all__ = [
    "Capability",
    "CaptureResult",
    "FetchSession",
    "OpenedCitation",
    "ResearchConclusion",
    "ResearchConfig",
    "ResearchStore",
    "adjudicate_stored",
    "capabilities",
    "capture_fetched",
    "conclude",
    "deduplicate",
    "import_curated_post",
    "ingest_public_payload",
    "link_claim",
    "open_claim_source",
]
