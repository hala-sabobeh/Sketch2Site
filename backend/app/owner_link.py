from __future__ import annotations

import secrets
import sys

from app.db.database import db_session, init_db
from app.db.models import Project, ProjectOrderKey


def private_link(project_id: str, base_url: str = "http://localhost:5173") -> str | None:
    with db_session() as db:
        if db.get(Project, project_id) is None:
            return None
        key = db.get(ProjectOrderKey, project_id)
        if key is None:
            key = ProjectOrderKey(project_id=project_id, token=secrets.token_urlsafe(32))
            db.add(key)
        return f"{base_url}/#project={project_id}&key={key.token}"


def main(args: list[str]) -> int:
    init_db()
    if not args:
        with db_session() as db:
            for project in db.query(Project).order_by(Project.updated_at.desc()).all():
                print(f"{project.id}  {project.updated_at:%Y-%m-%d %H:%M}  {project.name}")
        print("\nRun again with a project id to print its private link.")
        return 0
    link = private_link(args[0], *args[1:2])
    if link is None:
        print("No project with that id.")
        return 1
    print(link)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
