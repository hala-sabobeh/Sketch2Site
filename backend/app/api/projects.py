from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete

from app.api.auth import owns_project, require_owner
from app.api.images import delete_project_images
from app.config import settings
from app.db.database import db_session
from app.db.models import ChatMessage, Project, ProjectOrderKey, PublishedSite, SiteOrder, Version
from app.limits import client_ip, enforce
from app.llm.client import CALL_LOG
from app.publish import local
from app.realtime.session import ProjectSession, manager
from app.schemas import CreateProject, ProjectSummaries, RenameProject

router = APIRouter(prefix="/api", tags=["projects"])

DEFAULT_NAME = "Untitled site"


def get_session(project_id: str) -> ProjectSession:
    session = manager.get(project_id)
    if session is None:
        raise HTTPException(404, "project not found")
    return session


def _display_name(project: Project) -> str:
    if project.name != DEFAULT_NAME:
        return project.name
    state = project.state or {}
    for layer in ("user", "ai"):
        title = state.get(layer, {}).get("page", {}).get("title")
        if title:
            return title
    return project.name


@router.get("/health")
def health() -> dict:
    return {"ok": True, "ai_available": settings.ai_available}


@router.post("/projects", status_code=201)
def create_project(body: CreateProject, request: Request) -> dict:
    enforce(f"projects:{client_ip(request)}", settings.projects_per_hour, 3600,
            "Too many new sites from this address. Try again later.")
    with db_session() as db:
        project = Project(name=body.name.strip()[:120] or DEFAULT_NAME, state={})
        db.add(project)
        db.flush()
        owner_token = secrets.token_urlsafe(32)
        db.add(ProjectOrderKey(project_id=project.id, token=owner_token))
        return {"id": project.id, "name": project.name, "owner_token": owner_token}


@router.post("/projects/summaries")
def project_summaries(body: ProjectSummaries) -> list[dict]:
    allowed = [item.id for item in body.projects[:50] if owns_project(item.id, item.token)]
    with db_session() as db:
        out = []
        for project_id in allowed:
            project = db.get(Project, project_id)
            if project is None:
                continue
            site = db.query(PublishedSite).filter(PublishedSite.project_id == project_id).first()
            out.append({"id": project.id, "name": _display_name(project),
                        "updated_at": project.updated_at.isoformat(), "url": site.url if site else None})
    return sorted(out, key=lambda row: row["updated_at"], reverse=True)


@router.get("/projects/{project_id}", dependencies=[Depends(require_owner)])
def get_project(project_id: str) -> dict:
    session = get_session(project_id)
    tree, page = session.composed()
    return {
        "id": session.project_id,
        "name": session.name,
        "theme_id": session.theme_id,
        "html": session.render(),
        "layout": tree.model_dump(exclude_defaults=True),
        "page": page.model_dump(exclude_none=True),
        "current_version_id": session.current_version_id,
        "published": session.published(),
    }


@router.patch("/projects/{project_id}", dependencies=[Depends(require_owner)])
def rename_project(project_id: str, body: RenameProject) -> dict:
    name = body.name.strip()[:120] or DEFAULT_NAME
    with db_session() as db:
        db.get(Project, project_id).name = name
    session = manager.get(project_id)
    if session is not None:
        session.name = name
    return {"id": project_id, "name": name}


@router.delete("/projects/{project_id}", dependencies=[Depends(require_owner)])
async def delete_project(project_id: str) -> dict:
    session = get_session(project_id)
    local.unpublish(project_id)
    delete_project_images(project_id)
    await session.close_sockets(4404)
    manager.drop(project_id)
    with db_session() as db:
        for model in (SiteOrder, ChatMessage, Version, ProjectOrderKey):
            db.execute(delete(model).where(model.project_id == project_id))
        db.execute(delete(Project).where(Project.id == project_id))
    return {"ok": True}


@router.get("/llm/calls")
def llm_calls() -> list[dict]:
    if not settings.debug_endpoints:
        raise HTTPException(404, "Not Found")
    return list(CALL_LOG)[-50:]
