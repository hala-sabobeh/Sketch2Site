from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from app.api import images, orders, projects, records, tables, versions, widgets
from app.config import settings
from app.live_values import fill_site
from app.db.database import db_session, init_db
from app.llm.client import llm
from app.publish.local import read_site, read_site_file
from app.realtime import ws
from app.realtime.session import manager
from app.site_data import purge_expired

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

PUBLISHED_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src 'self' https: data:; "
        "font-src https: data:; media-src https:; frame-src 'self' https://www.youtube-nocookie.com https://maps.google.com https://www.google.com; form-action 'self'; base-uri 'none'; "
        "object-src 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}

NOT_FOUND_PAGE = ("<!doctype html><meta charset=utf-8><title>Not found</title>"
                  "<body style='font-family:system-ui;display:grid;place-items:center;height:90vh;color:#555'>"
                  "<div><h1>Site not found</h1><p>This site is not published (yet).</p></div>")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with db_session() as db:
        purge_expired(db)
    settings.sites_dir.mkdir(parents=True, exist_ok=True)
    yield
    await manager.shutdown()
    await llm.aclose()


app = FastAPI(
    title="Sketch2Site",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.debug_endpoints else None,
    redoc_url="/redoc" if settings.debug_endpoints else None,
    openapi_url="/openapi.json" if settings.debug_endpoints else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.frontend_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _site_from_host(host: str) -> str | None:
    hostname = host.split(":", 1)[0].lower()
    suffix = "." + settings.public_host
    if hostname.endswith(suffix):
        sub = hostname[: -len(suffix)]
        return sub if sub and "." not in sub else None
    return None


@app.middleware("http")
async def published_sites(request: Request, call_next):
    if request.url.path.startswith("/api/"):
        return await call_next(request)
    name = _site_from_host(request.headers.get("host", ""))
    if name is not None:
        path = request.url.path.strip("/")
        found = read_site_file(name, path)
        if found is not None:
            return Response(found[0], media_type=found[1])
        return await asyncio.to_thread(_site_page, name, path)
    return await call_next(request)


def _site_page(name: str, page: str) -> HTMLResponse:
    html = read_site(name, page)
    if html is None:
        return HTMLResponse(NOT_FOUND_PAGE, status_code=404)
    live = fill_site(name, html)
    headers = PUBLISHED_HEADERS if live is html else {**PUBLISHED_HEADERS, "Cache-Control": "no-cache"}
    return HTMLResponse(live, headers=headers)


@app.get("/sites/{name}/", response_class=HTMLResponse)
@app.get("/sites/{name}/{page}", response_class=HTMLResponse)
def site_by_path(name: str, page: str = "") -> HTMLResponse:
    return _site_page(name, page)


app.include_router(projects.router)
app.include_router(versions.router)
app.include_router(orders.router)
app.include_router(tables.router)
app.include_router(records.router)
app.include_router(images.router)
app.include_router(widgets.router)
app.include_router(ws.router)

if settings.frontend_dist.is_dir():
    app.mount("/", StaticFiles(directory=settings.frontend_dist, html=True), name="frontend")
