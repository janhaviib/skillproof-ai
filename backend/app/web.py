"""Serve the built web app (frontend/dist) from the API, so one container serves both.

Hashed files under /assets are cached for a year; every other path that isn't an API route
gets index.html, so client-side routes (/app/matches, /analyze/<id>) work on reload.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

NOT_THE_APP = ("api/", "docs", "openapi.json", "redoc")


class CachedStatic(StaticFiles):
    async def get_response(self, path, scope):  # type: ignore[no-untyped-def]
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def mount_frontend(app: FastAPI, directory: Path) -> None:
    root = directory.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError(f"STATIC_DIR={directory} has no index.html; run `npm run build` first")
    if (root / "assets").is_dir():
        app.mount("/assets", CachedStatic(directory=root / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def web_app(path: str) -> FileResponse:
        if path.startswith(NOT_THE_APP):
            raise HTTPException(404, "not found")
        candidate = (root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)  # favicon.svg and other top-level files
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
