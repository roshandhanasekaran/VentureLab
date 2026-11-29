"""Count reposts and syndicated copies as one independent origin."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class DedupItem:
    key: str
    platform: str
    post_id: str | None
    repost_of: str | None
    canonical_url: str
    origin_id: str
    fingerprint: str | None
    classification: str
    posted_on: date | None


@dataclass(frozen=True)
class DedupAssignment:
    key: str
    independent_origin_id: str
    classification: str
    duplicate: bool


@dataclass(frozen=True)
class DedupResult:
    origin_count: int
    assignments: tuple[DedupAssignment, ...]


def _rank(item: DedupItem) -> tuple:
    # Keep an original ahead of a copy, then the earliest dated record.
    return (item.classification == "repost", item.posted_on is None, item.posted_on or date.min, item.key)


def deduplicate(items: Sequence[DedupItem]) -> DedupResult:
    """Group records that share an origin, canonical URL, post id or long-text fingerprint."""
    parent = list(range(len(items)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        root_left, root_right = find(left), find(right)
        if root_left != root_right:
            parent[root_right] = root_left

    indexes: dict[tuple[str, str], int] = {}

    def link(key: tuple[str, str], index: int) -> None:
        previous = indexes.get(key)
        if previous is None:
            indexes[key] = index
        else:
            union(previous, index)

    for index, item in enumerate(items):
        link(("origin", item.origin_id), index)
        link(("url", item.canonical_url), index)
        if item.fingerprint:
            link(("fingerprint", item.fingerprint), index)
        if item.post_id:
            link(("post", f"{item.platform}:{item.post_id}"), index)
        if item.repost_of:
            link(("post", f"{item.platform}:{item.repost_of}"), index)

    groups: dict[int, list[int]] = {}
    for index in range(len(items)):
        groups.setdefault(find(index), []).append(index)
    assignments: list[DedupAssignment | None] = [None] * len(items)
    for members in groups.values():
        representative = min(members, key=lambda index: _rank(items[index]))
        origin = items[representative].origin_id
        for index in members:
            duplicate = index != representative
            assignments[index] = DedupAssignment(
                items[index].key,
                origin,
                "repost" if duplicate else items[index].classification,
                duplicate,
            )
    return DedupResult(
        len(groups),
        tuple(item for item in assignments if item is not None),
    )
