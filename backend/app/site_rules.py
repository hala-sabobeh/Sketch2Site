from __future__ import annotations

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.db.models import SiteRecord, SiteTable
from app.site_data import NAME_PATTERN, TableField, Value


class CapacityRule(BaseModel):
    per: list[str] = Field(min_length=1, max_length=4)
    limit: int = Field(ge=1, le=100_000)
    sum_field: str | None = None


class StockRule(BaseModel):
    table: str = Field(pattern=NAME_PATTERN)
    item_field: str
    amount_field: str | None = None
    stock_item_field: str = "item"
    stock_quantity_field: str = "quantity"


class TableRules(BaseModel):
    visitors: bool = False
    capacity: CapacityRule | None = None
    stock: StockRule | None = None


TEMPLATE_RULES = {"bookings": TableRules(visitors=True), "stock": TableRules()}


class Refused(Exception):
    """A visitor's row that breaks a table rule, with what to tell them."""

    def __init__(self, reason: str, **values: Value):
        super().__init__(reason)
        self.reason = reason
        self.values = values


MESSAGES = {
    "closed": ("This form is not taking requests right now.", "هذا النموذج لا يستقبل طلبات حاليًا."),
    "full": ("Sorry, this time is fully booked. Please choose another time.",
             "عذرًا، هذا الموعد محجوز بالكامل. اختر وقتًا آخر من فضلك."),
    "few": ("Sorry, only {left} places are left at this time.", "عذرًا، عدد الأماكن المتبقية في هذا الموعد: {left}."),
    "unknown_item": ("Sorry, {item} is not available.", "عذرًا، {item} غير متوفر."),
    "sold_out": ("Sorry, {item} is sold out.", "عذرًا، نفدت الكمية من {item}."),
    "short": ("Sorry, only {left} {item} left.", "عذرًا، الكمية المتبقية من {item}: {left}."),
    "bad_amount": ("Please choose how many you want.", "اختر الكمية التي تريدها من فضلك."),
}


def message(reason: str, arabic: bool, **values: Value) -> str:
    english, translated = MESSAGES[reason]
    return (translated if arabic else english).format(**values)


def _field(fields: list[TableField], name: str | None, label: str, number: bool = False) -> None:
    found = next((field for field in fields if field.name == name), None)
    if found is None:
        raise ValueError(f'{label} "{name}" is not a field of this table')
    if number and found.type != "number":
        raise ValueError(f'{label} "{name}" must be a number field')


def check_rules(rules: TableRules, table_name: str, fields: list[TableField],
                tables: dict[str, list[TableField]]) -> None:
    """Every field a rule names must exist, with the right type."""
    if rules.capacity:
        for name in rules.capacity.per:
            _field(fields, name, "Capacity slot")
        if rules.capacity.sum_field:
            _field(fields, rules.capacity.sum_field, "Capacity count", number=True)
    if rules.stock:
        stock = rules.stock
        if stock.table == table_name or stock.table not in tables:
            raise ValueError(f'"{stock.table}" is not another table of this site')
        _field(fields, stock.item_field, "Stock item")
        if stock.amount_field:
            _field(fields, stock.amount_field, "Stock amount", number=True)
        _field(tables[stock.table], stock.stock_item_field, "Stock item")
        _field(tables[stock.table], stock.stock_quantity_field, "Stock quantity", number=True)


def number(value: object) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def whole(value: float) -> int | float:
    return int(value) if float(value).is_integer() else value


def find_item(db, project_id: str, table_name: str, item_field: str, item: object) -> SiteRecord | None:
    """The row of a site table whose item field matches, ignoring case and extra spaces."""
    found = db.scalar(select(SiteTable).where(SiteTable.project_id == project_id, SiteTable.name == table_name))
    if found is None:
        return None
    wanted = " ".join(str(item).split()).casefold()
    rows = db.scalars(select(SiteRecord).where(SiteRecord.table_id == found.id)).all()
    return next((row for row in rows if " ".join(str(row.data.get(item_field, "")).split()).casefold() == wanted),
                None)


def _stock_row(db, table: SiteTable, stock: StockRule, item: object) -> SiteRecord | None:
    return find_item(db, table.project_id, stock.table, stock.stock_item_field, item)


def places_left(db, table: SiteTable, cap: CapacityRule, slot: dict[str, Value]) -> float:
    """How much of a capacity slot is still free; cancelled rows do not count."""
    rows = db.scalars(select(SiteRecord).where(SiteRecord.table_id == table.id,
                                               SiteRecord.status != "cancelled")).all()
    same = [row for row in rows if all(row.data.get(name) == slot.get(name) for name in cap.per)]
    used = sum(number(row.data.get(cap.sum_field)) for row in same) if cap.sum_field else len(same)
    return cap.limit - used


def _amount(stock: StockRule, data: dict) -> float:
    return number(data.get(stock.amount_field)) if stock.amount_field else 1.0


def take(db, table: SiteTable, rules: TableRules, data: dict[str, Value]) -> None:
    """Check capacity and stock for a new row, and take its items from stock."""
    if rules.capacity:
        cap = rules.capacity
        wanted = number(data.get(cap.sum_field)) if cap.sum_field else 1
        left = places_left(db, table, cap, data)
        if wanted > left:
            raise Refused("full") if left <= 0 else Refused("few", left=whole(left))
    if rules.stock:
        stock = rules.stock
        item = data.get(stock.item_field)
        amount = _amount(stock, data)
        if amount <= 0:
            raise Refused("bad_amount")
        row = _stock_row(db, table, stock, item)
        if row is None:
            raise Refused("unknown_item", item=str(item))
        left = number(row.data.get(stock.stock_quantity_field))
        name = str(row.data.get(stock.stock_item_field) or item)
        if amount > left:
            raise Refused("sold_out", item=name) if left <= 0 else Refused("short", item=name, left=whole(left))
        row.data = {**row.data, stock.stock_quantity_field: whole(left - amount)}


def give_back(db, table: SiteTable, rules: TableRules, data: dict[str, Value]) -> None:
    """A cancelled row returns its items to stock."""
    if not rules.stock:
        return
    row = _stock_row(db, table, rules.stock, data.get(rules.stock.item_field))
    if row is not None:
        left = number(row.data.get(rules.stock.stock_quantity_field))
        row.data = {**row.data, rules.stock.stock_quantity_field: whole(left + _amount(rules.stock, data))}
