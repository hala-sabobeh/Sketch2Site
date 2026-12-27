from __future__ import annotations

from pydantic import ValidationError
from sqlalchemy import func, select

from app.config import settings
from app.db.database import db_session
from app.db.models import SiteTable
from app.site_data import TEMPLATES, TableField, TableSpec
from app.site_rules import TEMPLATE_RULES, TableRules, check_rules

ARABIC_TEMPLATES = {
    "bookings": ("الحجوزات", {"name": "الاسم", "phone": "رقم الهاتف", "date": "التاريخ", "time": "الوقت",
                              "guests": "عدد الأشخاص", "notes": "ملاحظات"}),
    "stock": ("المخزون", {"item": "الصنف", "quantity": "الكمية", "price": "السعر"}),
}
NOTE_TABLES = 10


class TableError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def template_spec(name: str, arabic: bool = False) -> TableSpec:
    spec = TEMPLATES[name]
    if not arabic or name not in ARABIC_TEMPLATES:
        return spec
    title, labels = ARABIC_TEMPLATES[name]
    return spec.model_copy(update={"title": title, "fields": [
        field.model_copy(update={"label": labels.get(field.name, field.label)}) for field in spec.fields]})


def shown_labels(table_name: str, fields: list[TableField], arabic: bool) -> dict[str, str]:
    """Field labels for a visitor; a ready-made table keeps its English labels only for English visitors."""
    labels = {field.name: field.label for field in fields}
    if arabic and table_name in ARABIC_TEMPLATES:
        english = {field.name: field.label for field in TEMPLATES[table_name].fields}
        translated = ARABIC_TEMPLATES[table_name][1]
        labels = {name: translated.get(name, label) if label == english.get(name) else label
                  for name, label in labels.items()}
    return labels


def _fields(table: SiteTable) -> list[TableField]:
    return [TableField.model_validate(field) for field in table.fields]


def _stock_source(table: SiteTable) -> str | None:
    stock = TableRules.model_validate(table.rules or {}).stock
    return stock.table if stock else None


def check_table_rules(db, project_id: str, name: str, fields: list[TableField], rules: TableRules) -> None:
    others = db.scalars(select(SiteTable).where(SiteTable.project_id == project_id, SiteTable.name != name)).all()
    try:
        check_rules(rules, name, fields, {other.name: _fields(other) for other in others})
    except ValueError as exc:
        raise TableError(422, str(exc)) from exc
    if rules.visitors:
        takers = [other.title for other in others if _stock_source(other) == name]
        if takers:
            raise TableError(422, f'"{name}" holds the stock for {takers[0]}, so visitors cannot add rows to it.')


def close_stock_table(db, project_id: str, rules: TableRules) -> None:
    """Visitors may take from stock through orders, but never add rows to the stock table itself."""
    if rules.stock is None:
        return
    source = db.scalar(select(SiteTable).where(SiteTable.project_id == project_id,
                                               SiteTable.name == rules.stock.table))
    if source is not None and (source.rules or {}).get("visitors"):
        source.rules = {**source.rules, "visitors": False}


def add_table(db, project_id: str, spec: TableSpec, rules: TableRules) -> SiteTable:
    names = set(db.scalars(select(SiteTable.name).where(SiteTable.project_id == project_id)).all())
    if spec.name in names:
        raise TableError(409, f'This site already has a table called "{spec.name}".')
    if len(names) >= settings.max_tables_per_site:
        raise TableError(409, f"A site can have up to {settings.max_tables_per_site} tables.")
    check_table_rules(db, project_id, spec.name, spec.fields, rules)
    table = SiteTable(project_id=project_id, name=spec.name, title=spec.title,
                      fields=[field.model_dump() for field in spec.fields], rules=rules.model_dump())
    close_stock_table(db, project_id, rules)
    db.add(table)
    db.flush()
    return table


def table_from_chat(project_id: str, op: dict, arabic: bool) -> str | None:
    """Create or update a site table the chat asked for; returns what went wrong, if anything."""
    template = op.get("template")
    given = op.get("rules") if isinstance(op.get("rules"), dict) else {}
    try:
        if template is not None:
            if template not in TEMPLATES:
                return f'unknown template "{template}"; use bookings or stock, or send name, title and fields'
            spec = template_spec(template, arabic)
            if isinstance(op.get("title"), str) and op["title"].strip():
                spec = spec.model_copy(update={"title": op["title"].strip()[:60]})
            base = TEMPLATE_RULES.get(template, TableRules())
        else:
            spec = TableSpec.model_validate({"name": op.get("name"), "title": op.get("title") or op.get("name"),
                                             "fields": op.get("fields")})
            base = TEMPLATE_RULES.get(spec.name, TableRules(visitors=True))
        with db_session() as db:
            table = db.scalar(select(SiteTable).where(SiteTable.project_id == project_id,
                                                      SiteTable.name == spec.name))
            if table is None:
                rules = TableRules.model_validate({**base.model_dump(), **given})
                add_table(db, project_id, spec, rules)
            elif given:
                rules = TableRules.model_validate({**(table.rules or {}), **given})
                check_table_rules(db, project_id, table.name, _fields(table), rules)
                close_stock_table(db, project_id, rules)
                table.rules = rules.model_dump()
    except ValidationError as exc:
        first = exc.errors()[0]
        return f"table: {'.'.join(str(p) for p in first['loc'])} {first['msg']}"[:200]
    except TableError as exc:
        return f"table: {exc}"[:200]
    return None


def tables_note(project_id: str) -> str:
    """What the chat needs to know about the site's tables to connect forms and live text to them."""
    with db_session() as db:
        tables = db.scalars(select(SiteTable).where(SiteTable.project_id == project_id)
                            .order_by(SiteTable.id).limit(NOTE_TABLES)).all()
        count = db.scalar(select(func.count()).where(SiteTable.project_id == project_id)) or 0
        lines = []
        for table in tables:
            fields = ", ".join(f"{f['name']} ({f.get('type', 'text')})" for f in table.fields)
            rules = TableRules.model_validate(table.rules or {})
            bits = ["visitors can add rows" if rules.visitors else "owner only"]
            if rules.capacity:
                bits.append(f"at most {rules.capacity.limit} per {'+'.join(rules.capacity.per)}"
                            + (f" counting {rules.capacity.sum_field}" if rules.capacity.sum_field else ""))
            if rules.stock:
                bits.append(f"takes from stock table {rules.stock.table}")
            lines.append(f'- {table.name} "{table.title}": {fields}; {"; ".join(bits)}')
    if not lines:
        return ""
    more = f"\n({count - len(lines)} more tables not shown)" if count > len(lines) else ""
    return "Tables this site already has:\n" + "\n".join(lines) + more
