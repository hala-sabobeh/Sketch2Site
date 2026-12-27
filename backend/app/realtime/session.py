from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from fastapi import WebSocket
from sqlalchemy import delete, func, select

from app.config import settings
from app.db.database import db_session
from app.db.models import ChatMessage, Project, PublishedSite, SiteOrder, Version
from app.live_values import fill
from app.pipeline import site_pages
from app.pipeline.compose import compose, prune_overlay
from app.pipeline.layout_to_html import render_html
from app.pipeline.shapes_to_layout import shapes_to_layout
from app.pipeline.themes import THEMES, get_theme
from app.pipeline.tree_diff import diff_trees
from app.schemas import LayoutNode, NodePatch, Overlay, PageStyle, Shape

log = logging.getLogger("sketch2site.session")


CHAT_LABEL = "Chat:"
UNDONE_LIMIT = 5


def _has_live(node: LayoutNode) -> bool:
    return "live" in node.props or any(_has_live(child) for child in node.children)


class ProjectSession:
    def __init__(self, project: Project):
        self.project_id = project.id
        self.name = project.name
        self.lock = asyncio.Lock()
        self.sockets: set[WebSocket] = set()
        self.editor: WebSocket | None = None
        self.theme_id = project.theme_id if project.theme_id in THEMES else "clean"
        self.current_version_id = project.current_version_id

        state = project.state or {}
        self.shapes: dict[str, Shape] = {s["id"]: Shape(**s) for s in state.get("shapes", [])}
        self.ai_overlay = Overlay(**state.get("ai", {}))
        self.user_overlay = Overlay(**state.get("user", {}))
        self.doc: dict | None = state.get("doc")
        self.facts: dict[str, str] = dict(state.get("facts") or {})
        self.preview_page = ""
        self.undone: list[str] = [str(t) for t in state.get("undone") or []][:UNDONE_LIMIT]
        self.png: str | None = None
        self.seq = 0
        self.dirty = False

        self.instant: LayoutNode = shapes_to_layout(list(self.shapes.values()))
        self.last_ai_tree: LayoutNode | None = self.instant if state.get("ai") else None
        self.ai_task: asyncio.Task | None = None
        self.chat_tasks: set[asyncio.Task] = set()


    def composed(self) -> tuple[LayoutNode, PageStyle]:
        return compose(self.instant, self.ai_overlay, self.user_overlay)

    def render(self, theme_id: str | None = None) -> str:
        tree, page = self.composed()
        if theme_id and theme_id != self.theme_id:
            page = page.model_copy(update={"bg": None, "color": None, "accent": None})
        return render_html(tree, theme_id or self.theme_id, page, self.project_id)

    def apply_theme(self, theme_id: str) -> None:
        if theme_id == self.theme_id:
            return
        self.theme_id = theme_id
        for overlay in (self.ai_overlay, self.user_overlay):
            overlay.page.bg = overlay.page.color = overlay.page.accent = None

    def preview_payload(self, kind: str) -> dict[str, Any]:
        tree, page = self.composed()
        self.preview_page = site_pages.current_slug(page, self.preview_page)
        return {
            "type": kind,
            "seq": self.seq,
            "html": fill(render_html(tree, self.theme_id, page, self.project_id, self.preview_page), self.project_id),
            "pages": site_pages.listing(page),
            "page": self.preview_page,
            "layout": tree.model_dump(exclude_defaults=True),
        }


    async def tables_changed(self, **details: Any) -> None:
        """The Data panel reloads, and a preview that shows live numbers is drawn again."""
        await self.broadcast({"type": "tables.changed", **details})
        tree, _ = self.composed()
        if self.sockets and _has_live(tree):
            await self.broadcast(await asyncio.to_thread(self.preview_payload, "preview.update"))

    async def broadcast(self, message: dict[str, Any]) -> None:
        dead = []
        for ws in list(self.sockets):
            try:
                await ws.send_json(message)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.sockets.discard(ws)


    async def set_editor(self, ws: WebSocket | None) -> None:
        previous, self.editor = self.editor, ws
        if previous is ws:
            return
        for socket, active in ((previous, False), (ws, True)):
            if socket is None or socket not in self.sockets:
                continue
            try:
                await socket.send_json({"type": "editor.status", "active": active})
                if active:
                    await socket.send_json({"type": "canvas.load", "doc": self.doc})
            except Exception:  # noqa: BLE001
                self.sockets.discard(socket)

    async def release_editor(self, ws: WebSocket) -> None:
        if self.editor is ws:
            self.editor = None
            await self.set_editor(next(iter(self.sockets), None))

    async def close_sockets(self, code: int) -> None:
        for ws in list(self.sockets):
            try:
                await ws.close(code=code)
            except Exception:  # noqa: BLE001
                pass
        self.sockets.clear()

    def apply_shapes(self, *, snapshot: list[Shape] | None = None, added: list[Shape] = (),
                     updated: list[Shape] = (), removed: list[str] = (), seq: int = 0) -> float:
        started = time.perf_counter()
        if snapshot is not None:
            self.shapes = {s.id: s for s in snapshot}
        for s in [*added, *updated]:
            self.shapes[s.id] = s
        for sid in removed:
            self.shapes.pop(sid, None)
        self.seq = seq

        new_tree = shapes_to_layout(list(self.shapes.values()))
        d = diff_trees(self.instant, new_tree)
        for nid in d.content_changed:
            patch = self.ai_overlay.nodes.get(nid)
            if patch is not None:
                self.ai_overlay.nodes[nid] = NodePatch(style=patch.style)
        self.instant = new_tree
        prune_overlay(self.ai_overlay, {n.id for n in new_tree.walk()})
        if not d.empty:
            self.dirty = True
        return (time.perf_counter() - started) * 1000


    def state_dict(self) -> dict[str, Any]:
        return {
            "shapes": [s.model_dump() for s in self.shapes.values()],
            "ai": self.ai_overlay.model_dump(exclude_defaults=True),
            "user": self.user_overlay.model_dump(exclude_defaults=True),
            "doc": self.doc,
            "facts": self.facts,
            "undone": self.undone,
        }

    def persist(self) -> None:
        with db_session() as db:
            project = db.get(Project, self.project_id)
            if project is None:
                return
            project.state = self.state_dict()
            project.theme_id = self.theme_id
            project.current_version_id = self.current_version_id

    def history(self, limit: int = 30) -> list[dict[str, str]]:
        with db_session() as db:
            rows = db.scalars(
                select(ChatMessage).where(ChatMessage.project_id == self.project_id)
                .order_by(ChatMessage.id.desc()).limit(limit)
            ).all()
        return [{"role": r.role, "text": r.text} for r in reversed(rows)]

    def add_message(self, role: str, text: str) -> None:
        with db_session() as db:
            db.add(ChatMessage(project_id=self.project_id, role=role, text=text))

    def add_order(self, payload: dict[str, str]) -> int:
        with db_session() as db:
            order = SiteOrder(project_id=self.project_id, payload=payload)
            db.add(order)
            db.flush()
            return order.id


    def create_version(self, label: str, approved: bool = False) -> dict[str, Any]:
        with db_session() as db:
            number = (db.scalar(select(func.max(Version.number)).where(Version.project_id == self.project_id)) or 0) + 1
            data = {**self.state_dict(), "theme_id": self.theme_id}
            v = Version(project_id=self.project_id, number=number, label=label[:200], data=data,
                        html=self.render(), approved=approved)
            db.add(v)
            db.flush()
            self.current_version_id = v.id
            out = version_dict(v)
            self._trim_versions(db)
        self.dirty = False
        self.persist()
        return out

    def _trim_versions(self, db) -> None:
        oldest = db.scalars(select(Version.id).where(Version.project_id == self.project_id)
                            .order_by(Version.number.desc()).offset(settings.max_versions_per_project)).all()
        if not oldest:
            return
        keep = {self.current_version_id}
        keep.update(db.scalars(select(PublishedSite.version_id).where(PublishedSite.project_id == self.project_id)))
        keep.add(db.scalar(select(Version.id).where(Version.project_id == self.project_id, Version.approved)
                           .order_by(Version.number.desc()).limit(1)))
        removable = [version_id for version_id in oldest if version_id not in keep]
        if removable:
            db.execute(delete(Version).where(Version.id.in_(removable)))

    def list_versions(self) -> list[dict[str, Any]]:
        with db_session() as db:
            rows = db.scalars(select(Version).where(Version.project_id == self.project_id)
                              .order_by(Version.number.desc())).all()
            return [version_dict(v) | {"current": v.id == self.current_version_id} for v in rows]

    def restore_version(self, version_id: int) -> dict[str, Any] | None:
        with db_session() as db:
            v = db.get(Version, version_id)
            if v is None or v.project_id != self.project_id:
                return None
            data = v.data
            out = version_dict(v)
        self.cancel_ai()
        self.shapes = {s["id"]: Shape(**s) for s in data.get("shapes", [])}
        self.ai_overlay = Overlay(**data.get("ai", {}))
        self.user_overlay = Overlay(**data.get("user", {}))
        self.doc = data.get("doc")
        self.theme_id = data.get("theme_id", self.theme_id)
        self.instant = shapes_to_layout(list(self.shapes.values()))
        self.last_ai_tree = self.instant
        self.current_version_id = version_id
        self.dirty = False
        self.persist()
        return out

    def undo_last(self) -> dict[str, Any] | None:
        target = self.undo_target()
        if target is None:
            return None
        current = next((v for v in self.list_versions() if v["id"] == self.current_version_id), None)
        label = current["label"] if current and not self.dirty else ""
        version = self.restore_version(target)
        if version and label.startswith(CHAT_LABEL):
            request = label[len(CHAT_LABEL):].strip()
            self.undone = [request, *(t for t in self.undone if t != request)][:UNDONE_LIMIT]
            self.persist()
        return version

    def undo_target(self) -> int | None:
        versions = self.list_versions()
        if not versions:
            return None
        ids = [v["id"] for v in versions]
        if self.current_version_id not in ids:
            return ids[0]
        if self.dirty:
            return self.current_version_id
        idx = ids.index(self.current_version_id)
        return ids[idx + 1] if idx + 1 < len(ids) else None

    def latest_approved(self) -> Version | None:
        with db_session() as db:
            return db.scalars(select(Version).where(Version.project_id == self.project_id, Version.approved)
                              .order_by(Version.number.desc()).limit(1)).first()

    def published(self) -> dict[str, Any] | None:
        with db_session() as db:
            site = db.scalars(select(PublishedSite).where(PublishedSite.project_id == self.project_id)).first()
            if site is None:
                return None
            return {"name": site.name, "url": site.url, "version_id": site.version_id,
                    "published_at": site.published_at.isoformat()}


    def cancel_ai(self) -> bool:
        if self.ai_task is not None and not self.ai_task.done():
            self.ai_task.cancel()
            return True
        return False

    def is_idle(self) -> bool:
        return (not self.sockets and not self.chat_tasks
                and (self.ai_task is None or self.ai_task.done()) and not self.lock.locked())

    def theme_options(self) -> list[dict[str, Any]]:
        return [{"id": tid, "label": get_theme(tid)["label"], "html": self.render(tid),
                 "selected": tid == self.theme_id} for tid in THEMES]


def version_dict(v: Version) -> dict[str, Any]:
    return {"id": v.id, "number": v.number, "label": v.label, "approved": v.approved,
            "created_at": v.created_at.isoformat() if v.created_at else None}


class SessionManager:
    def __init__(self) -> None:
        self._sessions: dict[str, ProjectSession] = {}

    def get(self, project_id: str) -> ProjectSession | None:
        session = self._sessions.get(project_id)
        if session is not None:
            return session
        with db_session() as db:
            project = db.get(Project, project_id)
            if project is None:
                return None
            session = ProjectSession(project)
        self._sessions[project_id] = session
        self._evict_oldest_idle()
        return session

    def _evict_oldest_idle(self) -> None:
        overflow = len(self._sessions) - settings.max_sessions
        if overflow <= 0:
            return
        for project_id, session in list(self._sessions.items()):
            if overflow <= 0:
                break
            if session.is_idle():
                session.persist()
                del self._sessions[project_id]
                overflow -= 1

    def release_if_idle(self, session: ProjectSession) -> None:
        if self._sessions.get(session.project_id) is session and session.is_idle():
            session.persist()
            del self._sessions[session.project_id]

    def drop(self, project_id: str) -> None:
        session = self._sessions.pop(project_id, None)
        if session:
            session.cancel_ai()

    async def shutdown(self) -> None:
        for s in self._sessions.values():
            s.cancel_ai()
            for t in s.chat_tasks:
                t.cancel()


manager = SessionManager()
