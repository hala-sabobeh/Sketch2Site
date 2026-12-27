from __future__ import annotations

import asyncio
import re
import threading
from collections import defaultdict
from html import escape
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select

from app.api.orders import CONFIRMATION_POLICY, _color
from app.api.projects import get_session
from app.api.tables import table_rules
from app.config import settings
from app.db.database import db_session
from app.db.models import SiteRecord, SiteTable
from app.limits import client_ip, enforce
from app.schemas import is_sensitive_field
from app.site_data import RecordError, TableField, clean_record
from app.site_rules import Refused, message, take
from app.site_setup import shown_labels

router = APIRouter(tags=["records"])

FORM_LIMIT = 16_000
_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9؀-ۿ]+", "_", text.casefold()).strip("_")


def form_to_row(fields: list[TableField], form: dict[str, str]) -> dict[str, str]:
    """Match each form input to a table field by its name or its label; other inputs are left out."""
    by_key = {}
    for field in fields:
        by_key.setdefault(_key(field.name), field.name)
        by_key.setdefault(_key(field.label), field.name)
    row: dict[str, str] = {}
    for name, value in form.items():
        field = by_key.get(_key(name))
        if field and field not in row and not is_sensitive_field(name):
            row[field] = value
    return row


def _page(title: str, note: str, rows: list[tuple[str, str]], query, status: int, arabic: bool) -> HTMLResponse:
    embedded = bool(query.get("embedded"))
    bg, text, accent = _color(query, "bg", "#ffffff"), _color(query, "text", "#222222"), _color(query, "accent", "#222222")
    items = "".join(f"<div><dt>{escape(k)}</dt><dd>{escape(v)}</dd></div>" for k, v in rows)
    back = "" if embedded else f'<p><a href="/">{"الرجوع إلى الموقع" if arabic else "Return to the website"}</a></p>'
    html = (
        '<!doctype html><html dir="auto"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title>"
        f"<style>body{{margin:0;background:{bg};color:{text};font:16px system-ui}}"
        "main{max-width:560px;margin:0 auto;padding:24px}"
        f"h1{{font-size:1.4rem;margin:0 0 8px;color:{accent}}}"
        "dl{margin:16px 0}dl div{display:flex;justify-content:space-between;gap:16px;padding:8px 0;"
        "border-bottom:1px solid currentColor}dt{opacity:.7}dd{margin:0;text-align:end}</style>"
        f"<main><h1>{escape(title)}</h1><p>{escape(note)}</p>"
        + (f"<dl>{items}</dl>" if items else "") + back + "</main></html>"
    )
    return HTMLResponse(html, status_code=status,
                        headers={"Content-Security-Policy": CONFIRMATION_POLICY, "X-Content-Type-Options": "nosniff"})


def _save(project_id: str, table_name: str, form: dict[str, str], arabic: bool) -> tuple[int, str, list, str | None]:
    """Returns (status, title, rows shown, refusal text or None)."""
    with _locks[project_id], db_session() as db:
        table = db.scalar(select(SiteTable).where(SiteTable.project_id == project_id, SiteTable.name == table_name))
        rules = table_rules(table) if table else None
        if table is None or not rules.visitors:
            return 404, "", [], message("closed", arabic)
        fields = [TableField.model_validate(field) for field in table.fields]
        try:
            data = clean_record(fields, form_to_row(fields, form))
        except RecordError as exc:
            note = f"تأكد من الخانات المطلوبة: {exc}" if arabic else f"Please check the form: {exc}"
            return 422, "", [], note
        count = db.scalar(select(func.count()).where(SiteRecord.table_id == table.id)) or 0
        if count >= settings.max_records_per_table:
            return 409, "", [], message("closed", arabic)
        try:
            take(db, table, rules, data)
        except Refused as exc:
            return 409, "", [], message(exc.reason, arabic, **exc.values)
        record = SiteRecord(project_id=project_id, table_id=table.id, data=data, source="public")
        db.add(record)
        db.flush()
        labels = shown_labels(table.name, fields, arabic)
        shown = [(labels[k], "✓" if v is True else "✗" if v is False else str(v)) for k, v in data.items()]
        return 201, f"#{record.id}", shown, None


@router.post("/api/public/records/{project_id}/{table_name}")
async def receive_record(project_id: str, table_name: str, request: Request) -> HTMLResponse:
    session = get_session(project_id)
    if not await asyncio.to_thread(session.published):
        raise HTTPException(404, "This site is not published.")
    enforce(f"records:{project_id}:{client_ip(request)}", settings.orders_per_minute, 60,
            "Too many submissions. Please wait a minute and try again.")
    enforce(f"records-day:{project_id}", settings.orders_per_day, 86_400,
            "This site cannot take more submissions today.")
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415, "submit this form using the standard browser form")
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > FORM_LIMIT:
            raise HTTPException(413, "form submission is too large")
    try:
        fields = parse_qs(body.decode("utf-8"), keep_blank_values=False, max_num_fields=40)
    except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(400, "invalid form submission") from exc
    form = {key[:80]: values[0].strip()[:2000] for key, values in fields.items() if key.strip() and values}
    arabic = any("؀" <= ch <= "ۿ" for text in form.values() for ch in text)
    status, number, shown, refusal = await asyncio.to_thread(_save, project_id, table_name, form, arabic)
    if refusal is not None:
        title = "تعذّر إرسال الطلب" if arabic else "We could not take this request"
        note = refusal + (" استخدم زر الرجوع في المتصفح للتعديل." if arabic else " Use your browser's back button to change it.")
        return _page(title, note, [], request.query_params, status, arabic)
    await session.tables_changed(reason="new")
    title = f"تم استلام طلبك {number}" if arabic else f"Request {number} received"
    note = ("شكرًا لك! صاحب المحل سيتواصل معك للتأكيد." if arabic
            else "Thank you! The business will contact you to confirm it.")
    return _page(title, note, shown, request.query_params, 201, arabic)
