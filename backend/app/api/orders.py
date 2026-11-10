from __future__ import annotations

import asyncio
from html import escape
import re
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select

from app.api.auth import require_owner
from app.api.projects import get_session
from app.config import settings
from app.db.database import db_session
from app.realtime.session import manager
from app.schemas import OrderStatus, OrderStatusName, is_sensitive_field, looks_like_card_number
from app.db.models import SiteOrder
from app.limits import client_ip, enforce

router = APIRouter(tags=["orders"])

HEX_COLOR = re.compile(r"#[0-9a-fA-F]{3,8}")
CONFIRMATION_POLICY = "default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'"


def _color(query, name: str, fallback: str) -> str:
    value = query.get(name, "")
    return value if HEX_COLOR.fullmatch(value) else fallback


def _confirmation(order_id: int, payload: dict[str, str], query) -> str:
    embedded = bool(query.get("embedded"))
    arabic = any("\u0600" <= ch <= "\u06ff" for text in payload.values() for ch in text)
    if arabic:
        title = f"تم استلام طلبك رقم {order_id}" if embedded else f"تم استلام طلبك رقم {order_id}"
        note = "شكرًا إلك! صاحب المحل رح يتواصل معك لتأكيد الطلب."
        trial = "هاد طلب تجريبي وما انخصم أي مبلغ."
    else:
        title = f"Order #{order_id} received" if embedded else f"Request #{order_id} received"
        note = "Thank you! The business will contact you to confirm it."
        trial = "This is a trial order. No payment was taken."
    rows = "".join(
        f"<div><dt>{escape(key.replace('-', ' ').capitalize())}</dt><dd>{escape(value)}</dd></div>"
        for key, value in payload.items()
    )
    back = "" if embedded else '<p><a href="/">Return to the website</a></p>'
    bg, text, accent = _color(query, "bg", "#ffffff"), _color(query, "text", "#222222"), _color(query, "accent", "#222222")
    return (
        '<!doctype html><html dir="auto"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"><title>Order received</title>'
        f"<style>body{{margin:0;background:{bg};color:{text};font:16px system-ui}}"
        "main{max-width:560px;margin:0 auto;padding:24px}"
        f"h1{{font-size:1.5rem;margin:0 0 8px;color:{accent}}}"
        "dl{margin:16px 0}dl div{display:flex;justify-content:space-between;gap:16px;padding:8px 0;"
        "border-bottom:1px solid currentColor}dt{opacity:.7}dd{margin:0;text-align:end}"
        "small{opacity:.7}</style>"
        f"<main><h1>{escape(title)}</h1><p>{escape(note)}</p><dl>{rows}</dl>"
        + (f"<small>{escape(trial)}</small>" if embedded else "") + back + "</main></html>"
    )


def _order_dict(row: SiteOrder) -> dict:
    return {"id": row.id, "payload": row.payload, "status": row.status, "created_at": row.created_at.isoformat()}


@router.get("/api/projects/{project_id}/orders", dependencies=[Depends(require_owner)])
def list_orders(project_id: str, before: int | None = Query(default=None),
                status: OrderStatusName | None = Query(default=None)) -> list[dict]:
    with db_session() as db:
        query = select(SiteOrder).where(SiteOrder.project_id == project_id)
        if before is not None:
            query = query.where(SiteOrder.id < before)
        if status is not None:
            query = query.where(SiteOrder.status == status)
        rows = db.scalars(query.order_by(SiteOrder.id.desc()).limit(100)).all()
        return [_order_dict(row) for row in rows]


@router.get("/api/projects/{project_id}/orders/summary", dependencies=[Depends(require_owner)])
def order_summary(project_id: str) -> dict:
    with db_session() as db:
        counts = dict(db.execute(select(SiteOrder.status, func.count()).where(SiteOrder.project_id == project_id)
                                 .group_by(SiteOrder.status)).all())
    return {name: counts.get(name, 0) for name in ("new", "done", "cancelled")}


@router.patch("/api/projects/{project_id}/orders/{order_id}", dependencies=[Depends(require_owner)])
async def set_order_status(project_id: str, order_id: int, body: OrderStatus) -> dict:
    with db_session() as db:
        row = db.get(SiteOrder, order_id)
        if row is None or row.project_id != project_id:
            raise HTTPException(404, "order not found")
        row.status = body.status
        result = _order_dict(row)
    session = manager.get(project_id)
    if session is not None:
        await session.broadcast({"type": "orders.changed", "reason": "status"})
    return result


@router.post("/api/public/orders/{project_id}")
async def receive_site_order(project_id: str, request: Request) -> HTMLResponse:
    session = get_session(project_id)
    if not await asyncio.to_thread(session.published):
        raise HTTPException(404, "This site is not published.")
    enforce(f"orders:{project_id}:{client_ip(request)}", settings.orders_per_minute, 60,
            "Too many submissions. Please wait a minute and try again.")
    enforce(f"orders-day:{project_id}", settings.orders_per_day, 86_400,
            "This site cannot take more submissions today.")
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
    order_id = await asyncio.to_thread(session.add_order, payload)
    await session.broadcast({"type": "orders.changed", "reason": "new"})
    return HTMLResponse(_confirmation(order_id, payload, request.query_params), status_code=201,
                        headers={"Content-Security-Policy": CONFIRMATION_POLICY, "X-Content-Type-Options": "nosniff"})
