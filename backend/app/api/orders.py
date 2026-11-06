from __future__ import annotations

import asyncio
import secrets
from urllib.parse import parse_qs

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select

from app.api.projects import get_session
from app.db.database import db_session
from app.schemas import is_sensitive_field, looks_like_card_number
from app.db.models import ProjectOrderKey, SiteOrder

router = APIRouter(tags=["orders"])


@router.get("/api/projects/{project_id}/orders")
def list_orders(project_id: str, x_orders_token: str | None = Header(default=None)) -> list[dict]:
    get_session(project_id)
    with db_session() as db:
        key = db.get(ProjectOrderKey, project_id)
        if key is None or x_orders_token is None or not secrets.compare_digest(key.token, x_orders_token):
            raise HTTPException(403, "Orders access is not available in this browser.")
        rows = db.scalars(
            select(SiteOrder)
            .where(SiteOrder.project_id == project_id)
            .order_by(SiteOrder.id.desc())
            .limit(100)
        ).all()
        return [
            {"id": row.id, "payload": row.payload, "created_at": row.created_at.isoformat()}
            for row in rows
        ]


@router.post("/api/public/orders/{project_id}")
async def receive_site_order(project_id: str, request: Request) -> HTMLResponse:
    session = get_session(project_id)
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415, "submit this form using the standard browser form")
    if int(request.headers.get("content-length", "0") or "0") > 16_000:
        raise HTTPException(413, "form submission is too large")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > 16_000:
            raise HTTPException(413, "form submission is too large")
        chunks.append(chunk)
    try:
        fields = parse_qs(b"".join(chunks).decode("utf-8"), keep_blank_values=False, max_num_fields=40)
    except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(400, "invalid form submission") from exc
    payload = {
        key[:80]: values[0].strip()[:500]
        for key, values in fields.items()
        if key.strip() and values and values[0].strip()
        and not is_sensitive_field(key) and not looks_like_card_number(values[0])
    }
    if not payload:
        raise HTTPException(422, "please complete the form before submitting")
    await asyncio.to_thread(session.add_order, payload)
    await session.broadcast({"type": "orders.changed"})
    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><meta name=viewport content=\"width=device-width,initial-scale=1\">"
        "<title>Request received</title><main style=\"font:16px system-ui;max-width:620px;margin:12vh auto;padding:24px\">"
        "<h1>Thank you!</h1><p>Your request has been received. The business will get back to you soon.</p>"
        + ("" if request.query_params.get("embedded") else "<a href=\"/\">Return to the website</a>")
        + "</main>",
        status_code=201,
    )
