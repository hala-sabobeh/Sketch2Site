from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.auth import require_owner
from app.config import settings
from app.db.database import db_session
from app.db.models import SiteRecord, SiteTable
from app.realtime.session import manager
from app.schemas import OrderStatusName
from app.site_data import TEMPLATES, RecordError, TableField, TableSpec, Value, clean_record, purge_expired
from app.site_rules import TEMPLATE_RULES, Refused, TableRules, check_rules, give_back, message, take

router = APIRouter(prefix="/api/projects/{project_id}/tables", tags=["tables"],
                   dependencies=[Depends(require_owner)])

PAGE_SIZE = 100


class NewTable(BaseModel):
    template: str | None = None
    spec: TableSpec | None = None
    rules: TableRules | None = None


class NewRecord(BaseModel):
    data: dict[str, Value]


class RecordChange(BaseModel):
    data: dict[str, Value] | None = None
    status: OrderStatusName | None = None


def _table_dict(table: SiteTable, count: int) -> dict:
    return {"name": table.name, "title": table.title, "fields": table.fields, "rules": table.rules, "records": count}


def _record_dict(record: SiteRecord) -> dict:
    return {"id": record.id, "data": record.data, "status": record.status, "source": record.source,
            "created_at": record.created_at.isoformat(), "updated_at": record.updated_at.isoformat()}


def _table(db, project_id: str, name: str) -> SiteTable:
    table = db.scalar(select(SiteTable).where(SiteTable.project_id == project_id, SiteTable.name == name))
    if table is None:
        raise HTTPException(404, "table not found")
    return table


def _fields(table: SiteTable) -> list[TableField]:
    return [TableField.model_validate(field) for field in table.fields]


def table_rules(table: SiteTable) -> TableRules:
    return TableRules.model_validate(table.rules or {})


def _check(db, project_id: str, name: str, fields: list[TableField], rules: TableRules) -> None:
    others = db.scalars(select(SiteTable).where(SiteTable.project_id == project_id, SiteTable.name != name)).all()
    try:
        check_rules(rules, name, fields, {other.name: _fields(other) for other in others})
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _record(db, project_id: str, table: SiteTable, record_id: int) -> SiteRecord:
    record = db.get(SiteRecord, record_id)
    if record is None or record.project_id != project_id or record.table_id != table.id:
        raise HTTPException(404, "row not found")
    return record


async def _changed(project_id: str) -> None:
    session = manager.get(project_id)
    if session is not None:
        await session.broadcast({"type": "tables.changed"})


@router.get("")
def list_tables(project_id: str) -> list[dict]:
    with db_session() as db:
        purge_expired(db, project_id)
        counts = dict(db.execute(select(SiteRecord.table_id, func.count()).where(SiteRecord.project_id == project_id)
                                 .group_by(SiteRecord.table_id)).all())
        tables = db.scalars(select(SiteTable).where(SiteTable.project_id == project_id).order_by(SiteTable.id)).all()
        return [_table_dict(table, counts.get(table.id, 0)) for table in tables]


@router.get("/templates")
def list_templates(project_id: str) -> list[dict]:
    return [spec.model_dump() for spec in TEMPLATES.values()]


@router.post("", status_code=201)
async def create_table(project_id: str, body: NewTable) -> dict:
    if body.template is not None:
        if body.template not in TEMPLATES:
            raise HTTPException(422, "unknown template")
        spec = TEMPLATES[body.template]
        rules = body.rules or TEMPLATE_RULES.get(body.template, TableRules())
    elif body.spec is not None:
        spec = body.spec
        rules = body.rules or TableRules()
    else:
        raise HTTPException(422, "send a template or a table spec")
    with db_session() as db:
        names = set(db.scalars(select(SiteTable.name).where(SiteTable.project_id == project_id)).all())
        if spec.name in names:
            raise HTTPException(409, f'This site already has a table called "{spec.name}".')
        if len(names) >= settings.max_tables_per_site:
            raise HTTPException(409, f"A site can have up to {settings.max_tables_per_site} tables.")
        _check(db, project_id, spec.name, spec.fields, rules)
        table = SiteTable(project_id=project_id, name=spec.name, title=spec.title,
                          fields=[field.model_dump() for field in spec.fields], rules=rules.model_dump())
        db.add(table)
        db.flush()
        result = _table_dict(table, 0)
    await _changed(project_id)
    return result


@router.put("/{name}/rules")
async def set_rules(project_id: str, name: str, rules: TableRules) -> dict:
    with db_session() as db:
        table = _table(db, project_id, name)
        _check(db, project_id, name, _fields(table), rules)
        table.rules = rules.model_dump()
        count = db.scalar(select(func.count()).where(SiteRecord.table_id == table.id)) or 0
        result = _table_dict(table, count)
    await _changed(project_id)
    return result


@router.delete("/{name}")
async def delete_table(project_id: str, name: str) -> dict:
    with db_session() as db:
        db.delete(_table(db, project_id, name))
        for other in db.scalars(select(SiteTable).where(SiteTable.project_id == project_id)).all():
            if (other.rules.get("stock") or {}).get("table") == name:
                other.rules = {**other.rules, "stock": None}
    await _changed(project_id)
    return {"ok": True}


@router.get("/{name}/records")
def list_records(project_id: str, name: str, before: int | None = Query(default=None)) -> list[dict]:
    with db_session() as db:
        purge_expired(db, project_id)
        table = _table(db, project_id, name)
        query = select(SiteRecord).where(SiteRecord.table_id == table.id)
        if before is not None:
            query = query.where(SiteRecord.id < before)
        rows = db.scalars(query.order_by(SiteRecord.id.desc()).limit(PAGE_SIZE)).all()
        return [_record_dict(row) for row in rows]


@router.post("/{name}/records", status_code=201)
async def add_record(project_id: str, name: str, body: NewRecord) -> dict:
    with db_session() as db:
        table = _table(db, project_id, name)
        count = db.scalar(select(func.count()).where(SiteRecord.table_id == table.id)) or 0
        if count >= settings.max_records_per_table:
            raise HTTPException(409, f"A table can hold up to {settings.max_records_per_table} rows.")
        try:
            data = clean_record(_fields(table), body.data)
        except RecordError as exc:
            raise HTTPException(422, str(exc)) from exc
        record = SiteRecord(project_id=project_id, table_id=table.id, data=data, source="owner")
        db.add(record)
        db.flush()
        result = _record_dict(record)
    await _changed(project_id)
    return result


@router.patch("/{name}/records/{record_id}")
async def change_record(project_id: str, name: str, record_id: int, body: RecordChange) -> dict:
    with db_session() as db:
        table = _table(db, project_id, name)
        record = _record(db, project_id, table, record_id)
        if body.data is not None:
            try:
                record.data = clean_record(_fields(table), {**record.data, **body.data})
            except RecordError as exc:
                raise HTTPException(422, str(exc)) from exc
        if body.status is not None and body.status != record.status:
            rules = table_rules(table)
            try:
                if body.status == "cancelled":
                    give_back(db, table, rules, record.data)
                elif record.status == "cancelled":
                    take(db, table, TableRules(stock=rules.stock), record.data)
            except Refused as exc:
                raise HTTPException(409, message(exc.reason, False, **exc.values)) from exc
            record.status = body.status
        db.flush()
        result = _record_dict(record)
    await _changed(project_id)
    return result


@router.delete("/{name}/records/{record_id}")
async def delete_record(project_id: str, name: str, record_id: int) -> dict:
    with db_session() as db:
        table = _table(db, project_id, name)
        db.delete(_record(db, project_id, table, record_id))
    await _changed(project_id)
    return {"ok": True}


def _cell(value: object) -> str:
    text = "yes" if value is True else "no" if value is False else "" if value is None else str(value)
    return "'" + text if text[:1] in {"=", "+", "-", "@", "\t", "\r"} else text


@router.get("/{name}/export.csv")
def export_records(project_id: str, name: str) -> Response:
    with db_session() as db:
        table = _table(db, project_id, name)
        fields = _fields(table)
        rows = db.scalars(select(SiteRecord).where(SiteRecord.table_id == table.id).order_by(SiteRecord.id)).all()
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow([field.label for field in fields] + ["Status", "Added"])
        for row in rows:
            writer.writerow([_cell(row.data.get(field.name)) for field in fields]
                            + [row.status, row.created_at.strftime("%Y-%m-%d %H:%M")])
    return Response("﻿" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{table.name}.csv"'})

