from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete

from app.config import settings
from app.db.models import SiteOrder, SiteRecord
from app.schemas import is_sensitive_field, looks_like_card_number

FieldType = Literal["text", "long_text", "number", "date", "time", "email", "phone", "choice", "yes_no"]
NAME_PATTERN = r"^[a-z][a-z0-9_]{0,39}$"
TEXT_LIMITS = {"text": 200, "long_text": 2000, "email": 200, "phone": 40, "choice": 60}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?[0-9][0-9\s\-()]{5,30}$")
TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})(?::\d{2})?$")
Value = str | int | float | bool


class TableField(BaseModel):
    name: str = Field(pattern=NAME_PATTERN)
    label: str = Field(min_length=1, max_length=60)
    type: FieldType = "text"
    required: bool = False
    options: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("options")
    @classmethod
    def _options(cls, value: list[str]) -> list[str]:
        cleaned = [" ".join(option.split())[:60] for option in value if option.strip()]
        return list(dict.fromkeys(cleaned))

    @model_validator(mode="after")
    def _safe(self) -> TableField:
        if is_sensitive_field(self.name) or is_sensitive_field(self.label):
            raise ValueError(f'"{self.label}" asks for card details or a password, which sites may not store')
        if self.type == "choice" and not self.options:
            raise ValueError(f'"{self.label}" needs at least one option')
        return self


class TableSpec(BaseModel):
    name: str = Field(pattern=NAME_PATTERN)
    title: str = Field(min_length=1, max_length=60)
    fields: list[TableField] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def _unique(self) -> TableSpec:
        names = [field.name for field in self.fields]
        if len(names) != len(set(names)):
            raise ValueError("each field needs its own name")
        return self


TEMPLATES: dict[str, TableSpec] = {
    "bookings": TableSpec(name="bookings", title="Bookings", fields=[
        TableField(name="name", label="Name", required=True),
        TableField(name="phone", label="Phone", type="phone", required=True),
        TableField(name="date", label="Date", type="date", required=True),
        TableField(name="time", label="Time", type="time", required=True),
        TableField(name="guests", label="Guests", type="number", required=True),
        TableField(name="notes", label="Notes", type="long_text"),
    ]),
    "stock": TableSpec(name="stock", title="Stock", fields=[
        TableField(name="item", label="Item", required=True),
        TableField(name="quantity", label="Quantity", type="number", required=True),
        TableField(name="price", label="Price", type="number"),
    ]),
}


class RecordError(ValueError):
    pass


def _number(raw: Value) -> int | float:
    if isinstance(raw, bool):
        raise RecordError("is not a number")
    try:
        number = float(str(raw).strip().replace(",", ""))
    except ValueError as exc:
        raise RecordError("is not a number") from exc
    if number != number or abs(number) > 1e12:
        raise RecordError("is not a number")
    return int(number) if number.is_integer() else number


def _clean(field: TableField, raw: Value) -> Value:
    if field.type == "number":
        return _number(raw)
    if field.type == "yes_no":
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        if text in {"yes", "true", "1", "on", "نعم", "اه"}:
            return True
        if text in {"no", "false", "0", "off", "لا"}:
            return False
        raise RecordError("must be yes or no")
    text = " ".join(str(raw).split()) if field.type != "long_text" else str(raw).strip()
    if looks_like_card_number(text):
        raise RecordError("looks like a card number, which sites may not store")
    if len(text) > TEXT_LIMITS.get(field.type, 200):
        raise RecordError("is too long")
    if field.type == "date":
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError as exc:
            raise RecordError("is not a date (YYYY-MM-DD)") from exc
    if field.type == "time":
        match = TIME_RE.match(text)
        if match is None:
            raise RecordError("is not a time (HH:MM)")
        try:
            return time(int(match.group(1)), int(match.group(2))).strftime("%H:%M")
        except ValueError as exc:
            raise RecordError("is not a time (HH:MM)") from exc
    if field.type == "email" and not EMAIL_RE.match(text):
        raise RecordError("is not an email address")
    if field.type == "phone" and not PHONE_RE.match(text):
        raise RecordError("is not a phone number")
    if field.type == "choice" and text not in field.options:
        raise RecordError(f"must be one of: {', '.join(field.options)}")
    return text


def clean_record(fields: list[TableField], data: dict[str, Value], partial: bool = False) -> dict[str, Value]:
    """Keep only the table's fields, each checked and tidied, and refuse anything a site may not store."""
    known = {field.name: field for field in fields}
    unknown = [key for key in data if key not in known]
    if unknown:
        raise RecordError(f"unknown field: {unknown[0]}")
    cleaned: dict[str, Value] = {}
    for field in fields:
        raw = data.get(field.name)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            if field.required and not partial:
                raise RecordError(f"{field.label} is required")
            continue
        try:
            cleaned[field.name] = _clean(field, raw)
        except RecordError as exc:
            raise RecordError(f"{field.label} {exc}") from exc
    return cleaned


def purge_expired(db, project_id: str | None = None) -> int:
    """Visitors' details are kept for a limited time; rows the owner keeps, such as stock, stay."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.visitor_data_days)
    records = delete(SiteRecord).where(SiteRecord.source == "public", SiteRecord.created_at < cutoff)
    orders = delete(SiteOrder).where(SiteOrder.created_at < cutoff)
    if project_id is not None:
        records = records.where(SiteRecord.project_id == project_id)
        orders = orders.where(SiteOrder.project_id == project_id)
    return db.execute(records).rowcount + db.execute(orders).rowcount
