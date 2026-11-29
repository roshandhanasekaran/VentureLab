from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from threading import Barrier

import pytest

from venturelab.contracts import Claim, Source, SourceChunk, SourceRef
from venturelab.review import (
    MarketScope,
    PassageKey,
    PassageReview,
    RevisionConflict,
    RevisionRef,
    RevisionStore,
    adjudicate,
    market_size,
    review_digest,
    score_retrieval,
)


def capture(source_id="release", *, project="p", origin="trial-1", kind="company_report"):
    ref = SourceRef(source_id=source_id, version=1, locator="p. 4, results")
    source = Source(
        schema_version=1,
        project_id=project,
        source_id=source_id,
        version=1,
        original_file_id=source_id,
        title="Fictional field trial",
        retrieved_at=datetime(2025, 2, 1, tzinfo=UTC),
        content_hash=sha256(origin.encode()).hexdigest(),
        source_type=kind,
        access_status="accessible",
        permitted_processing=["local"],
        independent_origin_id=origin,
    )
    passage = SourceChunk(
        schema_version=1,
        project_id=project,
        chunk_id=source_id,
        source=ref,
        text="One trial site reported lower heating demand.",
        extraction_quality="complete",
    )
    return source, passage


def assertion(*passages):
    return Claim(
        schema_version=1,
        project_id="p",
        claim_id="c",
        version=1,
        assertion="One site reported lower demand.",
        scope="January pilot, site A",
        provenance_kind="observed",
        support_status="unreviewed",
        citations=[p.source for p in passages],
    )


def decide(claim, captures, *, verdicts=None, reviewers=None, **options):
    reviews = [
        PassageReview(
            review_digest(claim, source, passage),
            reviewers[i] if reviewers else "independent",
            verdicts[i] if verdicts else "supports",
            "Read original passage and checked scope",
        )
        for i, (source, passage) in enumerate(captures)
    ]
    return adjudicate(
        claim,
        sources=[s for s, _ in captures],
        chunks=[p for _, p in captures],
        reviews=reviews,
        author_id="author",
        **options,
    )


def test_syndicated_research_and_counterevidence():
    first, repost, second = capture(), capture("repost"), capture("field", origin="trial-2")
    claim = assertion(first[1], repost[1], second[1])
    result = decide(claim, [first, repost, second], minimum_origins=2)
    assert result.status == "supported" and result.supporting_origins == ("trial-1", "trial-2")
    assert decide(claim, [first, repost, second], minimum_origins=3).status == "unreviewed"
    assert (
        decide(claim, [first, repost, second], verdicts=["supports", "supports", "contradicts"]).status
        == "disputed"
    )
    duplicate = second[0].model_copy(update={"content_hash": first[0].content_hash})
    assert decide(claim, [first, repost, (duplicate, second[1])], minimum_origins=2).status == "unreviewed"


def test_review_is_bound_to_assertion_scope_passage_and_reviewer():
    source, passage = capture()
    claim = assertion(passage)
    checked = PassageReview(review_digest(claim, source, passage), "reviewer", "supports", "Scope matches")
    for new_claim, new_passage in [
        (claim.model_copy(update={"scope": "All UK sites, 2026"}), passage),
        (claim, passage.model_copy(update={"text": "A different passage"})),
        (claim.model_copy(update={"assertion": "All sites save energy"}), passage),
    ]:
        assert (
            adjudicate(
                new_claim, sources=[source], chunks=[new_passage], reviews=[checked], author_id="author"
            ).status
            == "unreviewed"
        )
    assert decide(claim, [(source, passage)], reviewers=["author"]).status == "unreviewed"
    assert decide(claim, [(source, passage)], verdicts=["insufficient"]).status == "unreviewed"
    assert decide(claim, [(source, passage)], processing="xai_api").status == "unreviewed"
    assert decide(claim, [capture(project="other")]).status == "unreviewed"


def test_missing_blocked_snippet_and_invented_locators_cannot_support():
    source, passage = capture()
    claim = assertion(passage)
    for invalid_source, invalid_passage in [
        (source.model_copy(update={"access_status": "blocked"}), passage),
        (source, passage.model_copy(update={"extraction_quality": "partial"})),
        (
            source,
            passage.model_copy(update={"source": passage.source.model_copy(update={"locator": "p. 404"})}),
        ),
    ]:
        assert decide(claim, [(invalid_source, invalid_passage)]).status == "unreviewed"
    assert decide(claim, []).status == "unreviewed"
    forged = claim.model_copy(
        update={"reviewer_id": "user", "review_rationale": "looks OK", "support_status": "supported"}
    )
    assert (
        adjudicate(forged, sources=[source], chunks=[passage], reviews=[], author_id="user").status
        == "unreviewed"
    )


@pytest.mark.parametrize(
    ("kind", "use", "expected"),
    [
        ("social_post", "customer_interview", "unreviewed"),
        ("synthetic_interview", "customer_interview", "unreviewed"),
        ("consortium_membership", "paid_commitment", "unreviewed"),
        ("interview_notes", "customer_interview", "supported"),
        ("purchase_order", "paid_commitment", "supported"),
    ],
)
def test_primary_evidence_use(kind, use, expected):
    entry = capture(kind=kind)
    assert decide(assertion(entry[1]), [entry], use=use).status == expected


def test_calculation_retains_its_provenance_and_needs_separate_review():
    entry = capture()
    claim = assertion(entry[1]).model_copy(update={"provenance_kind": "calculated"})
    result = decide(claim, [entry])
    assert (result.status, result.provenance_kind) == ("unreviewed", "calculated")


def test_supersession_survives_restart_and_restoration(tmp_path):
    path = tmp_path / "history.sqlite"
    store = RevisionStore(path)

    def add(name, pins=()):
        return store.append("p", name, {"name": name}, expected_version=0, dependencies=pins)

    research, price = add("research"), add("price")
    model = add("model", (price, research))
    report, deck = add("report", (model,)), add("deck", (model, research))
    store.approve("p", report, reviewer="qa", reason="Reconciled with golden fixture")
    store.append("p", "price", {"value": "12"}, expected_version=1)
    store = RevisionStore(path)
    for ref in (model, report, deck):
        assert store.inspect("p", ref)["stale_inputs"] == [price]
    assert store.inspect("p", report)["approval"]["reviewer"] == "qa"
    assert store.inspect("p", research)["fresh"]
    with pytest.raises(RevisionConflict):
        store.approve("p", deck, reviewer="qa", reason="Earlier review")
    with pytest.raises(RevisionConflict):
        add("recommendation", (report,))
    restored = store.restore("p", price, expected_version=2)
    assert restored.version == 3
    assert store.inspect("p", restored)["restored_from"] == 1
    assert store.inspect("p", RevisionRef("price", 2))["payload"] == {"value": "12"}
    assert not store.inspect("p", report)["fresh"]
    model2 = store.append("p", "model", {"result": 2}, expected_version=1, dependencies=(restored,))
    report2 = store.append("p", "report", {"model": 2}, expected_version=1, dependencies=(model2,))
    assert store.inspect("p", report2)["fresh"] and store.inspect("p", report2)["approval"] is None
    with pytest.raises(RevisionConflict):
        store.append("q", "report", {}, expected_version=0, dependencies=(model2,))
    with pytest.raises(KeyError):
        store.inspect("q", report2)
    with pytest.raises(ValueError):
        store.append("p", "price", {}, expected_version=3, dependencies=(report2,))


def test_concurrent_revision_edits_conflict_without_losing_first(tmp_path):
    store = RevisionStore(tmp_path / "history.sqlite")
    store.append("p", "a", {"value": 0}, expected_version=0)
    barrier = Barrier(2)

    def edit(i):
        barrier.wait(5)
        try:
            return store.append("p", "a", {"value": i}, expected_version=1).version
        except RevisionConflict:
            return "conflict"

    with ThreadPoolExecutor(2) as pool:
        assert set(pool.map(edit, [1, 2])) == {2, "conflict"}
    assert store.inspect("p", RevisionRef("a", 1))["payload"] == {"value": 0}


def test_scoped_market_limits():
    scope = MarketScope("UK", "heat-controlled buildings", "facilities buyer", "site", "GBP", 2026)
    inputs = dict(
        total_units=1000,
        serviceable_units=400,
        channel_reach=120,
        sales_capacity=90,
        conversion=Decimal("0.255"),
        deployment_capacity=12,
        annual_price=Decimal("4800"),
        assumptions_version="commercial-inputs@3",
    )
    result = market_size(scope, **inputs)
    assert (result.annual_tam, result.annual_sam, result.annual_som_run_rate) == (4800000, 1920000, 57600)
    assert market_size(scope, **(inputs | {"deployment_capacity": 100})).obtainable_units == 22
    assert market_size(scope, **(inputs | {"channel_reach": 0})).annual_som_run_rate == 0
    for invalid in ({"serviceable_units": 1001}, {"conversion": Decimal("20")}, {"sales_capacity": -1}):
        with pytest.raises(ValueError):
            market_size(scope, **(inputs | invalid))
    with pytest.raises(ValueError):
        market_size(replace(scope, geography=""), **inputs)


def test_retrieval_evaluation_uses_exact_passages_and_checks_egress_beyond_cutoff():
    page = PassageKey("p", "course-pack", 2, "p. 4")
    other_page = replace(page, locator="p. 8")
    old = replace(page, version=1)
    private = replace(page, project_id="private")
    permitted = frozenset({page, other_page, old})
    score = score_retrieval(
        frozenset({page, other_page}), [old, page, page, private], permitted=permitted, k=3
    )
    assert (score.hits, score.recall, score.reciprocal_rank) == (1, Fraction(1, 2), Fraction(1, 2))
    assert score.disclosed_out_of_scope == {private}
    with pytest.raises(ValueError):
        score_retrieval(frozenset({private}), [], permitted=permitted, k=3)
