"""The app: API routes, a guard that keeps other sites out, and the built front end.

The server listens on 127.0.0.1 only, but a browser on this machine will still send it
requests on behalf of any web page. The guard refuses requests that name another host
(DNS rebinding) or that come from another origin: cross-site form posts and fetches, which
carry an Origin, and cross-site images, audio and frames, which carry none but are marked
by the browser as coming from another site.
"""

from __future__ import annotations

import sys
import webbrowser
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from types import FrameType
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from masterbench import monitoring
from masterbench.api import uploads
from masterbench.api.context import Context
from masterbench.api.jobs import JobRunner
from masterbench.api.routes import (
    analysis,
    compare,
    files,
    jobs,
    library,
    progress,
    release,
    runs,
    session,
    stems,
    system,
    vocal,
)
from masterbench.api.routes import settings as settings_routes
from masterbench.config import Paths, Settings
from masterbench.errors import ENGINE_ERRORS

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
NOT_BUILT = (
    "<!doctype html><title>MasterBench</title>"
    "<p>The app's front end has not been built. Run <code>masterbench ui</code>, "
    "or <code>npm run build</code> in <code>web/</code>.</p>"
)


def is_api(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


class LocalOnly:
    """Refuse requests addressed to another host or sent from another site's page."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    def allowed(self, headers: Headers, path: str) -> bool:
        host = headers.get("host", "")
        if urlsplit(f"//{host}").hostname not in LOCAL_HOSTS:
            return False
        origin = headers.get("origin")
        if origin is not None and urlsplit(origin).netloc != host:
            return False
        # Sec-Fetch-Site is set by the browser and a page cannot change it. Absent, the
        # request is from an older browser or not from a browser at all.
        site = headers.get("sec-fetch-site")
        if site in (None, "same-origin", "none"):
            return True
        # From another site, only following a link to a page of the app is let through:
        # the other site learns nothing from that, and nothing under /api is a page.
        followed = headers.get("sec-fetch-mode") == "navigate"
        return followed and headers.get("sec-fetch-dest") == "document" and not is_api(path)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not self.allowed(Headers(scope=scope), scope["path"]):
            refusal = JSONResponse({"detail": "Requests from other sites are refused."}, 403)
            await refusal(scope, receive, send)
            return
        await self.app(scope, receive, send)


def create_app(paths: Paths, settings: Settings, dist: Path | None = None) -> FastAPI:
    """`dist` is the folder of built front-end files; without it only the API is served."""
    paths.ensure()
    uploads.sweep(paths)
    runner = JobRunner(ENGINE_ERRORS)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        runner.shutdown()

    app = FastAPI(title="MasterBench", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.context = Context(paths, settings, runner, monitoring.start_session(paths).id)
    app.add_middleware(LocalOnly)

    async def not_found(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, 404)

    async def refused(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, 422)

    # A missing run or file is "not found"; every other deliberate engine error means the
    # request could not be carried out as asked, and its message says why.
    for error in ENGINE_ERRORS:
        app.add_exception_handler(error, not_found if error is LookupError else refused)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        """A request that does not fit, said in one line the page can show."""
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"] if part != "body")
        return JSONResponse({"detail": f"{where}: {first['msg']}" if where else first["msg"]}, 422)

    for routes in (
        system,
        settings_routes,
        session,
        jobs,
        runs,
        compare,
        analysis,
        stems,
        vocal,
        release,
        progress,
        library,
        files,
    ):
        app.include_router(routes.router)

    if dist is not None and (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def front_end(path: str) -> Response:
        if is_api(f"/{path}"):
            raise HTTPException(404, "no such route")
        if dist is None or not (dist / "index.html").is_file():
            return HTMLResponse(NOT_BUILT, 503)
        asset = (dist / path).resolve()
        if path and asset.is_relative_to(dist.resolve()) and asset.is_file():
            return FileResponse(asset)
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-store"})

    return app


class Server(uvicorn.Server):
    """A server that ends its jobs when it is told to stop (Ctrl-C).

    Left to itself the server first waits for its connections, and a page that follows a
    job holds one open until the job is done: quitting waited for the whole job. Asked at
    the signal, a running job stops at its next stage and takes back what it had made, the
    page hears that it was cancelled, and the server can close.
    """

    def __init__(self, config: uvicorn.Config, runner: JobRunner) -> None:
        super().__init__(config)
        self.runner = runner

    def handle_exit(self, sig: int, frame: FrameType | None) -> None:
        if not self.should_exit:
            for job in self.runner.shutdown():
                stage = f" ({job.stage})" if job.stage else ""
                print(
                    f"{job.title}: stopping when this stage is done{stage}. A job in its last "
                    "stage finishes first.",
                    file=sys.stderr,
                    flush=True,
                )
        super().handle_exit(sig, frame)


def serve(
    paths: Paths,
    settings: Settings,
    dist: Path | None,
    port: int | None = None,
    browser: bool = True,
) -> None:
    """Serve on localhost only."""
    port = port or settings.ui_port
    app = create_app(paths, settings, dist)
    if browser:
        webbrowser.open(f"http://127.0.0.1:{port}/")
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    Server(config, app.state.context.jobs).run()
