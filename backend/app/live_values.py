from __future__ import annotations

import json
import re
from html import escape, unescape

from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy import select

from app.db.database import db_session
from app.db.models import PublishedSite, SiteTable
from app.site_data import NAME_PATTERN, RecordError, TableField, clean_record
from app.site_rules import TableRules, find_item, number, places_left, whole

PLACEHOLDER = "{left}"
MARKER_RE = re.compile(r'<span class="live" data-live="([^"]*)">[^<]*</span>')
ARABIC_RE = re.compile(r"[؀-ۿ]")

NONE_LEFT = {
    "item": ("Sold out", "نفدت الكمية"),
    "slot": ("Fully booked", "محجوز بالكامل"),
}


class LiveValue(BaseModel):
    """What a piece of text counts: one item of a stock table, or one slot of a table with a capacity rule."""

    table: str = Field(pattern=NAME_PATTERN)
    item: str | None = Field(default=None, min_length=1, max_length=200)
    slot: dict[str, str] | None = Field(default=None, min_length=1, max_length=4)
    item_field: str = Field(default="item", pattern=NAME_PATTERN)
    count_field: str = Field(default="quantity", pattern=NAME_PATTERN)
    none: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _one_kind(self) -> LiveValue:
        if (self.item is None) == (self.slot is None):
            raise ValueError("give either an item or a slot")
        return self


def live_spec(props: dict) -> LiveValue | None:
    raw = props.get("live")
    if not isinstance(raw, dict):
        return None
    try:
        return LiveValue.model_validate(raw)
    except ValidationError:
        return None


def marker(spec: LiveValue, text: str) -> str:
    """Text whose number the server fills in each time the page is served."""
    data = {**spec.model_dump(exclude_none=True, exclude_defaults=True), "table": spec.table, "text": text}
    shown = text.replace(PLACEHOLDER, "…")
    return (f'<span class="live" data-live="{escape(json.dumps(data, ensure_ascii=False), quote=True)}">'
            f"{escape(shown)}</span>")


def _left(db, project_id: str, spec: LiveValue) -> float | None:
    if spec.item is not None:
        row = find_item(db, project_id, spec.table, spec.item_field, spec.item)
        value = row.data.get(spec.count_field) if row is not None else None
        return number(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    table = db.scalar(select(SiteTable).where(SiteTable.project_id == project_id, SiteTable.name == spec.table))
    if table is None:
        return None
    cap = TableRules.model_validate(table.rules or {}).capacity
    if cap is None or set(spec.slot) != set(cap.per):
        return None
    try:
        slot = clean_record([TableField.model_validate(f) for f in table.fields], spec.slot, partial=True)
    except RecordError:
        return None
    return places_left(db, table, cap, slot)


def _shown(spec: LiveValue, text: str, left: float | None) -> str:
    if left is None:
        return text.replace(PLACEHOLDER, "—")
    if left <= 0:
        if spec.none:
            return spec.none
        english, arabic = NONE_LEFT["item" if spec.item is not None else "slot"]
        return arabic if ARABIC_RE.search(text) else english
    return text.replace(PLACEHOLDER, str(whole(left)))


def fill(html: str, project_id: str) -> str:
    """Put the current numbers into every live text of a page."""
    if 'data-live="' not in html:
        return html
    found: dict[str, str] = {}

    def value(match: re.Match) -> str:
        raw = match.group(1)
        if raw not in found:
            try:
                data = json.loads(unescape(raw))
                text = str(data.pop("text"))[:500]
                spec = LiveValue.model_validate(data)
            except (ValueError, KeyError, TypeError, ValidationError):
                found[raw] = ""
            else:
                found[raw] = escape(_shown(spec, text, _left(db, project_id, spec)))
        return f'<span class="live">{found[raw]}</span>'

    with db_session() as db:
        return MARKER_RE.sub(value, html)


def fill_site(name: str, html: str) -> str:
    if 'data-live="' not in html:
        return html
    with db_session() as db:
        project_id = db.scalar(select(PublishedSite.project_id).where(PublishedSite.name == name))
    return fill(html, project_id) if project_id else html
