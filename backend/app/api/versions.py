from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import require_owner
from app.api.projects import get_session
from app.pipeline.themes import THEMES
from app.publish import local
from app.realtime.session import ProjectSession
from app.schemas import PublishRequest, SaveVersion, SelectTheme

router = APIRouter(prefix="/api/projects/{project_id}", tags=["versions"], dependencies=[Depends(require_owner)])


async def _after_restore(session: ProjectSession) -> None:
    await session.broadcast({"type": "canvas.load", "doc": session.doc})
    await session.broadcast(session.preview_payload("preview.update"))
    await session.broadcast({"type": "versions.changed"})


@router.get("/versions")
def list_versions(project_id: str) -> list[dict]:
    return get_session(project_id).list_versions()


@router.post("/versions", status_code=201)
async def save_version(project_id: str, body: SaveVersion) -> dict:
    session = get_session(project_id)
    async with session.lock:
        version = session.create_version(body.label or "Manual save")
    await session.broadcast({"type": "versions.changed"})
    return version


@router.post("/versions/{version_id}/restore")
async def restore_version(project_id: str, version_id: int) -> dict:
    session = get_session(project_id)
    async with session.lock:
        version = session.restore_version(version_id)
    if version is None:
        raise HTTPException(404, "version not found")
    await _after_restore(session)
    return version


@router.post("/undo")
async def undo(project_id: str) -> dict:
    session = get_session(project_id)
    async with session.lock:
        target = session.undo_target()
        if target is None:
            raise HTTPException(409, "nothing to undo")
        version = session.restore_version(target)
    await _after_restore(session)
    return version


@router.get("/themes")
def theme_options(project_id: str) -> list[dict]:
    return get_session(project_id).theme_options()


@router.post("/theme")
async def select_theme(project_id: str, body: SelectTheme) -> dict:
    session = get_session(project_id)
    if body.theme_id not in THEMES:
        raise HTTPException(422, "unknown theme")
    async with session.lock:
        session.apply_theme(body.theme_id)
        version = session.create_version(f"Theme: {THEMES[body.theme_id]['label']}")
    await session.broadcast(session.preview_payload("preview.update"))
    await session.broadcast({"type": "theme.changed", "theme_id": body.theme_id})
    await session.broadcast({"type": "versions.changed"})
    return version


@router.post("/approve")
async def approve(project_id: str) -> dict:
    session = get_session(project_id)
    async with session.lock:
        version = session.create_version("Approved", approved=True)
    await session.broadcast({"type": "versions.changed"})
    return version


@router.post("/publish")
async def publish(project_id: str, body: PublishRequest) -> dict:
    session = get_session(project_id)
    version = session.latest_approved()
    if version is None:
        raise HTTPException(409, "Approve a version before publishing.")
    try:
        site = local.publish(session.project_id, body.site_name, version)
    except local.PublishError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    await session.broadcast({"type": "published", "site": site})
    return site


@router.delete("/publish")
async def unpublish(project_id: str) -> dict:
    session = get_session(project_id)
    if not local.unpublish(session.project_id):
        raise HTTPException(404, "not published")
    await session.broadcast({"type": "published", "site": None})
    return {"ok": True}
