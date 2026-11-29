"""Navigation metadata returned by the authenticated workbench search."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class ProjectSearchHit(BaseModel):
    # The existing endpoint also exposes the ordinary public project fields.
    model_config = ConfigDict(extra="allow")
    id: str
    name: str


class RunSearchHit(BaseModel):
    id: str
    project_id: str
    project_name: str
    title: str


class ClaimSearchHit(BaseModel):
    id: str
    project_id: str
    project_name: str
    assertion: str
    version: int
    store: Literal["workbench", "research"]


class SourceSearchHit(BaseModel):
    id: str
    project_id: str
    project_name: str
    title: str
    version: int
    store: Literal["canonical", "legacy"]


class GlobalSearchResults(BaseModel):
    query: str
    projects: list[ProjectSearchHit]
    runs: list[RunSearchHit]
    claims: list[ClaimSearchHit]
    sources: list[SourceSearchHit]
