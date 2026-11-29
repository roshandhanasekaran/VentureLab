"""Keep generated files inside the data root."""

from __future__ import annotations

from pathlib import Path

from venturelab.errors import PathRejected


def ensure_inside(root: Path, candidate: Path) -> Path:
    root_resolved = root.resolve()
    target = candidate.resolve()
    if not target.is_relative_to(root_resolved):
        raise PathRejected("Refusing a path outside the data directory.")
    return target


def data_path(root: Path, *parts: str) -> Path:
    candidate = root.joinpath(*parts)
    if any(part in {"", ".", ".."} or part.startswith("/") for part in parts):
        raise PathRejected("Refusing an unsafe storage key.")
    return ensure_inside(root, candidate)
