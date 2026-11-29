"""Retrieval check against a small fictional corpus with one public citation.

The installation amount and the addressable share are the section 16 acceptance
fixture. They are labelled fictional in the chunk text. The public assessment
sentence is a short quotation, and it does not state a word, page, or slide limit.
"""

from dataclasses import dataclass

from venturelab.review.retrieval import PassageKey, score_retrieval

from .store import DocumentStore, SearchResult

PUBLIC_ASSESSMENT = (
    "Public citation https://www.jbs.cam.ac.uk/entrepreneurship/programmes/enterprisetech/schedule/ "
    "retrieved 2026-11-29. Assessments are a commercial feasibility report, a video infomercial "
    "as well as your pitch and pitch deck. Limits were not stated on that public page."
)


@dataclass(frozen=True)
class _Question:
    question_id: str
    query: str
    destination: str
    document_id: str | None
    locator_contains: str | None
    expect_withheld: bool
    k: int = 5


_QUESTIONS = (
    _Question(
        "q-assessment-outputs", "infomercial pitch deck", "local", "doc-public-assessments", "page:1", False
    ),
    _Question(
        "q-installation-cell",
        "celltokeninstall6000",
        "local",
        "doc-fixture-costs",
        "col:amount_gbp",
        False,
    ),
    _Question(
        "q-assumption-share",
        "addressablesharefixture",
        "local",
        "doc-fixture-assumption",
        "page:1",
        False,
    ),
    _Question("q-installation-remote", "celltokeninstall6000", "xai_api", "doc-fixture-costs", None, True),
)


def load_fictional_corpus(store: DocumentStore, project_id: str) -> None:
    """Index the annotated corpus. Re-uploading the same bytes replays the same version."""
    store.upload(
        project_id,
        PUBLIC_ASSESSMENT.encode(),
        media_type="text/plain",
        category="course_requirements",
        fictional=False,
        permitted_processing=("local",),
        document_id="doc-public-assessments",
        filename="public-assessment.txt",
    )
    inventor = (
        "FICTIONAL Predictive Building Controls fixture. Not an observed cost.\n"
        ":::table fees unit=GBP\n"
        "item | amount_gbp\n"
        "installation | FICTIONAL 6000 celltokeninstall6000\n"
        ":::\n"
    )
    store.upload(
        project_id,
        inventor.encode(),
        media_type="text/markdown",
        category="project_inventor",
        fictional=True,
        permitted_processing=("local",),
        document_id="doc-fixture-costs",
        filename="fictional-costs.md",
    )
    assumption = "FICTIONAL assumption addressablesharefixture 0.60. Not an observed share.\n"
    store.upload(
        project_id,
        assumption.encode(),
        media_type="text/plain",
        category="working_assumptions",
        fictional=True,
        permitted_processing=("local", "native_grok"),
        document_id="doc-fixture-assumption",
        filename="fictional-assumption.txt",
    )
    decoy = "An infomercial is a general advertising format. This note has no installation amount.\n"
    store.upload(
        project_id,
        decoy.encode(),
        media_type="text/plain",
        category="academic_methods",
        fictional=True,
        permitted_processing=("local",),
        document_id="doc-decoy-method",
        filename="decoy.txt",
    )


def evaluate_fictional_retrieval(store: DocumentStore, project_id: str) -> tuple[dict, ...]:
    """Score answerable local questions and record a remote query that must withhold text."""
    load_fictional_corpus(store, project_id)
    permitted = frozenset(store.passage_keys(project_id))
    reports = []
    for question in _QUESTIONS:
        found = store.search(project_id, question.query, destination=question.destination, k=question.k)
        if question.expect_withheld:
            reports.append(_withheld_report(question, found))
            continue
        expected = frozenset(
            key
            for key in permitted
            if key.source_id == question.document_id and question.locator_contains in key.locator
        )
        returned = [
            PassageKey(hit.project_id, hit.document_id, hit.version, hit.locator) for hit in found.allowed
        ]
        score = score_retrieval(expected, returned, permitted=permitted, k=question.k)
        reports.append(
            {
                "question_id": question.question_id,
                "destination": question.destination,
                "scored": True,
                "hits": score.hits,
                "recall": score.recall,
                "reciprocal_rank": score.reciprocal_rank,
                "disclosed_out_of_scope": tuple(score.disclosed_out_of_scope),
                "withheld": len(found.withheld),
                "top_locator": returned[0].locator if returned else None,
                "fictional_hits": tuple(hit.fictional for hit in found.allowed),
                "demo_labels": tuple(hit.demo_label for hit in found.allowed),
            }
        )
    return tuple(reports)


def _withheld_report(question: _Question, found: SearchResult) -> dict:
    leaked = [hit.text for hit in found.allowed if hit.document_id == question.document_id]
    return {
        "question_id": question.question_id,
        "destination": question.destination,
        "scored": False,
        "reason": "The annotated passage is not permitted for this destination, so it is not treated as retrieved.",
        "allowed_from_annotated_document": leaked,
        "withheld": len(found.withheld),
        "withheld_documents": tuple(sorted({item.document_id for item in found.withheld})),
    }
