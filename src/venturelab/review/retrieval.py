"""Evaluate ranked retrieval against pinned, authorised reference passages."""

from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class PassageKey:
    project_id: str
    source_id: str
    version: int
    locator: str


@dataclass(frozen=True)
class RetrievalScore:
    hits: int
    recall: Fraction
    reciprocal_rank: Fraction
    disclosed_out_of_scope: frozenset[PassageKey]


def score_retrieval(
    expected: frozenset[PassageKey], returned: list[PassageKey], *, permitted: frozenset[PassageKey], k: int
) -> RetrievalScore:
    """Score one answerable question at k and flag any returned unauthorised passage.

    Relevant passages come from a manually annotated question in a known
    project and document version. Multiple copies of one result earn one hit.
    The access audit covers the complete returned list, including beyond k.
    """
    if type(k) is not int or k <= 0 or not expected or not expected <= permitted:
        raise ValueError("Supply a positive cutoff and a nonempty permitted answer key")
    hits = expected.intersection(returned[:k])
    first = next((rank for rank, key in enumerate(returned[:k], 1) if key in expected), None)
    return RetrievalScore(
        len(hits),
        Fraction(len(hits), len(expected)),
        Fraction(1, first) if first else Fraction(0),
        frozenset(returned).difference(permitted),
    )
