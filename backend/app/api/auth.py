from __future__ import annotations

import secrets

from fastapi import Header, HTTPException

from app.db.database import db_session
from app.db.models import Project, ProjectOrderKey


def owns_project(project_id: str, token: object) -> bool:
    if not isinstance(token, str) or not token:
        return False
    with db_session() as db:
        key = db.get(ProjectOrderKey, project_id)
        return key is not None and secrets.compare_digest(key.token.encode(), token.encode())


def require_owner(project_id: str, x_owner_token: str | None = Header(default=None)) -> None:
    with db_session() as db:
        if db.get(Project, project_id) is None:
            raise HTTPException(404, "project not found")
    if not owns_project(project_id, x_owner_token):
        raise HTTPException(403, "This browser does not have access to this site.")
