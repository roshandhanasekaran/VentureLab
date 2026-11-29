"""Serve existing UI assets and resolve browser navigation through React Router."""

from pathlib import PurePosixPath

from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles


class WorkbenchFiles(StaticFiles):
    routes = frozenset(
        {
            "benchmarks",
            "projects",
            "p",
            "history",
            "settings",
            "skills",
            "learning",
            "release-2",
            "workspace",
            "finance",
            "deliverables",
            "runs",
            "evidence",
            "review",
        }
    )

    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            route = PurePosixPath(path)
            if (
                exc.status_code != 404
                or not route.parts
                or route.parts[0] not in self.routes
                or route.suffix
                or scope["method"] not in {"GET", "HEAD"}
            ):
                raise
            return await super().get_response("index.html", scope)
