from __future__ import annotations

import secrets

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.config import settings
from app.db.database import db_session
from app.db.models import Project, ProjectOrderKey
from app.llm.client import CALL_LOG
from app.realtime.session import ProjectSession, manager
from app.schemas import CreateProject

router = APIRouter(prefix="/api", tags=["projects"])


def get_session(project_id: str) -> ProjectSession:
    session = manager.get(project_id)
    if session is None:
        raise HTTPException(404, "project not found")
    return session


@router.get("/health")
def health() -> dict:
    return {"ok": True, "ai_available": settings.ai_available, "provider": settings.provider}


@router.post("/projects", status_code=201)
def create_project(body: CreateProject) -> dict:
    with db_session() as db:
        project = Project(name=body.name.strip()[:120] or "Untitled site", state={})
        db.add(project)
        db.flush()
        owner_token = secrets.token_urlsafe(32)
        db.add(ProjectOrderKey(project_id=project.id, token=owner_token))
        return {"id": project.id, "name": project.name, "owner_token": owner_token}


@router.get("/projects")
def list_projects() -> list[dict]:
    with db_session() as db:
        rows = db.scalars(select(Project).order_by(Project.updated_at.desc()).limit(50)).all()
        return [{"id": p.id, "name": p.name, "updated_at": p.updated_at.isoformat()} for p in rows]


@router.get("/projects/{project_id}")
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


@router.get("/llm/calls")
def llm_calls() -> list[dict]:
    return list(CALL_LOG)[-50:]
