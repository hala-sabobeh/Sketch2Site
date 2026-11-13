from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
from urllib.parse import urlsplit

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.api.auth import owns_project
from app.api.images import belongs_to
from app.config import settings
from app.limits import limiter
from app.pipeline import edit
from app.publish.local import site_suffix
from app.realtime.ai_scheduler import schedule_ai, start_chat
from app.realtime.session import manager
from app.schemas import Shape

log = logging.getLogger("sketch2site.ws")
router = APIRouter()

MAX_PNG_B64 = 4_000_000
MAX_LOGO_BYTES = 256_000
AUTH_TIMEOUT_S = 10.0
EDITOR_ONLY = {"shapes.snapshot", "shapes.diff", "canvas.idle", "chat.message", "brand.logo"}


def _logo_data_url(raw: object) -> str:
    if not isinstance(raw, str) or len(raw) > 350_000:
        raise ValueError("logo must be a small PNG, JPEG, or WebP image")
    match = re.fullmatch(r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/]+={0,2})", raw)
    if not match:
        raise ValueError("logo must be a PNG, JPEG, or WebP image")
    data = base64.b64decode(match.group(2), validate=True)
    if not data or len(data) > MAX_LOGO_BYTES:
        raise ValueError("logo image must be smaller than 256 KB")
    signatures = {
        "png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "jpeg": data.startswith(b"\xff\xd8\xff"),
        "webp": len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP",
    }
    if not signatures[match.group(1)]:
        raise ValueError("image content does not match its file type")
    return raw


def _chat_images(project_id: str, raw: object) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > settings.max_chat_images:
        raise ValueError(f"Send up to {settings.max_chat_images} images at a time.")
    if not all(isinstance(address, str) and belongs_to(project_id, address) for address in raw):
        raise ValueError("An attached image was not found for this site.")
    return list(dict.fromkeys(raw))


def _shapes(raw) -> list[Shape]:
    return [Shape(**s) for s in (raw or [])]


@router.websocket("/ws/projects/{project_id}")
async def project_socket(ws: WebSocket, project_id: str) -> None:
    origin = ws.headers.get("origin")
    if origin and origin not in settings.frontend_origins and urlsplit(origin).netloc != ws.headers.get("host"):
        await ws.close(code=4403)
        return
    session = manager.get(project_id)
    if session is None:
        await ws.close(code=4404)
        return
    await ws.accept()
    claim = await _authenticated(ws, project_id)
    if claim is None:
        await ws.close(code=4401)
        return
    session.sockets.add(ws)
    if claim or session.editor is None:
        previous, session.editor = session.editor, ws
        if previous is not None:
            try:
                await previous.send_json({"type": "editor.status", "active": False})
            except Exception:  # noqa: BLE001
                session.sockets.discard(previous)
    try:
        history = await asyncio.to_thread(session.history)
        published = await asyncio.to_thread(session.published)
        await ws.send_json({
            **session.preview_payload("preview.instant"),
            "type": "session.state",
            "project": {"id": session.project_id, "name": session.name},
            "theme_id": session.theme_id,
            "doc": session.doc,
            "history": history,
            "ai_available": settings.ai_available,
            "published": published,
            "editing": session.editor is ws,
            "site_suffix": site_suffix(),
        })
        while True:
            raw = await ws.receive_text()
            if len(raw) > settings.max_socket_message_bytes:
                await ws.send_json({"type": "error", "code": "too_large",
                                    "message": "This drawing is too large to save. Remove some of it and try again."})
                continue
            await _handle(session, ws, json.loads(raw))
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # noqa: BLE001
        log.exception("websocket error: %s", exc)
    finally:
        session.sockets.discard(ws)
        try:
            await session.release_editor(ws)
        finally:
            await asyncio.shield(asyncio.to_thread(manager.release_if_idle, session))


async def _authenticated(ws: WebSocket, project_id: str) -> bool | None:
    try:
        first = await asyncio.wait_for(ws.receive_json(), AUTH_TIMEOUT_S)
    except (asyncio.TimeoutError, WebSocketDisconnect, ValueError):
        return None
    if not isinstance(first, dict) or first.get("type") != "auth":
        return None
    if not await asyncio.to_thread(owns_project, project_id, first.get("token")):
        return None
    return first.get("claim", True) is not False


async def _handle(session, ws: WebSocket, msg: dict) -> None:
    kind = msg.get("type")
    if kind in EDITOR_ONLY and session.editor is not ws:
        await ws.send_json({"type": "editor.status", "active": False})
        return
    try:
        if kind in {"shapes.snapshot", "shapes.diff"}:
            seq = int(msg.get("seq", 0))
            incoming = len(msg.get("shapes") or []) + len(msg.get("added") or [])
            async with session.lock:
                if incoming + (0 if kind == "shapes.snapshot" else len(session.shapes)) > settings.max_shapes:
                    await ws.send_json({"type": "error", "code": "too_many_shapes",
                                        "message": f"A drawing can have up to {settings.max_shapes} shapes."})
                    return
                if kind == "shapes.snapshot":
                    ms = await asyncio.to_thread(session.apply_shapes, snapshot=_shapes(msg.get("shapes")), seq=seq)
                else:
                    ms = await asyncio.to_thread(session.apply_shapes, added=_shapes(msg.get("added")),
                                                 updated=_shapes(msg.get("updated")),
                                                 removed=[str(r) for r in msg.get("removed") or []], seq=seq)
                if session.cancel_ai():
                    log.debug("AI pass cancelled by new drawing")
                payload = await asyncio.to_thread(session.preview_payload, "preview.instant")
            payload["ms"] = round(ms, 2)
            await session.broadcast(payload)

        elif kind == "canvas.idle":
            seq = int(msg.get("seq", 0))
            if seq != session.seq:
                return
            png = msg.get("png")
            if isinstance(png, str) and len(png) <= MAX_PNG_B64:
                session.png = png.split(",", 1)[-1]
            if isinstance(msg.get("doc"), dict):
                session.doc = msg["doc"]
            await asyncio.to_thread(session.persist)
            await schedule_ai(session)

        elif kind == "chat.message":
            text = str(msg.get("text", "")).strip()[:2000]
            images = _chat_images(session.project_id, msg.get("images"))
            if not text and not images:
                return
            if session.chat_tasks:
                await ws.send_json({"type": "error", "code": "busy", "message": edit.fallback_text("busy", text)})
            elif not limiter.allow(f"chat:{session.project_id}", settings.chats_per_minute, 60):
                await ws.send_json({"type": "error", "code": "rate_limited",
                                    "message": edit.fallback_text("slow_down", text)})
            else:
                start_chat(session, text, images)

        elif kind == "brand.logo":
            image = _logo_data_url(msg.get("image"))
            async with session.lock:
                session.user_overlay.page.logo_image = image
                session.create_version("Brand logo")
            await session.broadcast(session.preview_payload("preview.update"))
            await session.broadcast({"type": "versions.changed"})
            await session.broadcast({"type": "brand.logo.saved"})

        elif kind == "preview.page":
            session.preview_page = str(msg.get("page") or "")[:40]
            await session.broadcast(await asyncio.to_thread(session.preview_payload, "preview.update"))

        elif kind == "editor.claim":
            await session.set_editor(ws)

        elif kind == "ping":
            await ws.send_json({"type": "pong"})

        else:
            await ws.send_json({"type": "error", "code": "unknown_type", "message": f"unknown message {kind!r}"})
    except (ValidationError, ValueError, TypeError) as exc:
        await ws.send_json({"type": "error", "code": "bad_message", "message": str(exc)[:300]})
