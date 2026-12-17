"""Loopback release gateway serving the built Vue app and the campus APIs."""

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.config import Settings
from app.database import build_engine

MAX_BODY = 128 * 1024
REQUEST_HEADERS = {
    "accept",
    "authorization",
    "content-type",
    "idempotency-key",
    "operation-id",
}
RESPONSE_HEADERS = {"cache-control", "content-type", "retry-after", "www-authenticate"}


def create_app():
    root = Path(os.environ["CAMPUS_LOCAL_RELEASE_ROOT"])
    manifest = json.loads((root / "release.json").read_text())
    engine = build_engine(Settings(_env_file=None))
    hub = os.environ["CAMPUS_LOCAL_HUB_URL"]
    m1 = os.environ["CAMPUS_LOCAL_M1_URL"]

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
            app.state.http = client
            yield
        engine.dispose()

    application = FastAPI(
        lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )

    @application.get("/version")
    def version():
        with engine.connect() as connection:
            schema = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
        info = {
            **manifest,
            "version": os.environ.get("CAMPUS_RELEASE_TAG", manifest["commit"][:12]),
            "environment": os.environ.get("CAMPUS_RELEASE_ENVIRONMENT", "local"),
            "database_schema": schema,
        }
        return JSONResponse(info, headers={"Cache-Control": "no-store"})

    @application.api_route("/health/{probe}", methods=["GET"])
    @application.api_route(
        "/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"]
    )
    async def proxy(request: Request):
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > MAX_BODY:
                return JSONResponse(
                    {"detail": "Request exceeds gateway limit"}, status_code=413
                )
        # The origins are fixed by the local runner. The path never supplies an origin.
        upstream = m1 if request.url.path.startswith("/api/v1/m1/") else hub
        raw_target = request.scope["raw_path"].decode("ascii")
        if request.url.query:
            raw_target += "?" + request.url.query
        headers = {
            name: value
            for name, value in request.headers.items()
            if name in REQUEST_HEADERS
        }
        try:
            result = await request.app.state.http.request(
                request.method,
                upstream + raw_target,
                content=bytes(body),
                headers=headers,
            )
        except httpx.HTTPError:
            return JSONResponse({"detail": "Campus API unavailable"}, status_code=503)
        return Response(
            result.content,
            status_code=result.status_code,
            headers={
                name: value
                for name, value in result.headers.items()
                if name in RESPONSE_HEADERS
            },
        )

    application.mount("/", StaticFiles(directory=root / "frontend" / "dist", html=True))
    return application
