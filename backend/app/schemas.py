from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.pipeline.safe_css import clean_declarations


class Shape(BaseModel):
    id: str
    kind: str
    geo: str | None = None
    x: float
    y: float
    w: float = 0
    h: float = 0
    text: str = ""
    size: str | None = None
    points: list[tuple[float, float]] = Field(default_factory=list)


NodeType = Literal[
    "page", "navbar", "sidebar", "footer", "section", "card", "form", "group",
    "heading", "paragraph", "button", "link", "logo", "image", "input",
    "divider", "list", "quote", "video", "map", "html", "widget", "placeholder",
]
NODE_TYPES: set[str] = set(NodeType.__args__)  # type: ignore[attr-defined]
CONTAINER_TYPES = {"page", "navbar", "sidebar", "footer", "section", "card", "form", "group"}

COLOR_RE = re.compile(r"^(#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}|[a-zA-Z]{3,20})$")
STYLE_ENUMS: dict[str, set[str]] = {
    "radius": {"none", "sm", "md", "lg", "full"},
    "size": {"sm", "md", "lg", "xl"},
    "align": {"left", "center", "right"},
    "weight": {"normal", "bold"},
    "border": {"none", "thin", "thick"},
    "shadow": {"none", "sm", "lg"},
    "padding": {"sm", "md", "lg"},
}
COLOR_KEYS = {"bg", "color"}
FONT_CHOICES = {"sans", "serif", "mono", "rounded", "display"}


SENSITIVE_ARABIC_RE = re.compile(
    r"بطاق|فيزا|ماستر\s*كارد|كلم[ةه]\s*(ال)?(سر|مرور)|(ال)?رقم\s*السري|رمز\s*(ال)?(أمان|امان|حماية|تحقق)"
)
SENSITIVE_WORDS = {
    "cards", "creditcard", "debitcard", "cardnumber", "cardno", "cardnum", "cardholder", "mastercard", "amex",
    "cc", "ccnum", "ccnumber", "ccv", "cvv", "cvv2", "cvc", "cvc2", "password", "passwd", "passcode", "pwd",
}
HARMLESS_CARD_PREFIXES = {"gift", "business", "greeting", "post", "loyalty", "birthday", "menu"}


def _words(label: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", label)
    return [word for word in re.split(r"[^a-z0-9]+", spaced.lower()) if word]


def is_sensitive_field(label: str) -> bool:
    if SENSITIVE_ARABIC_RE.search(label):
        return True
    words = _words(label)
    if SENSITIVE_WORDS.intersection(words) or words == ["pin"] or words == ["visa"]:
        return True
    for index, word in enumerate(words):
        following = words[index + 1] if index + 1 < len(words) else ""
        if word == "card" and (index == 0 or words[index - 1] not in HARMLESS_CARD_PREFIXES):
            return True
        if (word, following) in {("security", "code"), ("pin", "code"), ("visa", "number"), ("visa", "card")}:
            return True
    return False


def looks_like_card_number(value: str) -> bool:
    digits = re.sub(r"[\s-]", "", value)
    if not digits.isascii() or not digits.isdigit() or not 13 <= len(digits) <= 19:
        return False
    if len(digits) >= 16:
        return True
    total = 0
    for position, char in enumerate(reversed(digits)):
        number = int(char)
        if position % 2:
            number = number * 2 - 9 if number > 4 else number * 2
        total += number
    return total % 10 == 0


def clean_style(style: dict[str, Any] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in (style or {}).items():
        if not isinstance(value, str):
            continue
        value = value.strip()
        if key in COLOR_KEYS and COLOR_RE.match(value):
            out[key] = value.lower()
        elif key in STYLE_ENUMS and value in STYLE_ENUMS[key]:
            out[key] = value
    return out


class LayoutNode(BaseModel):
    id: str
    type: NodeType
    text: str | None = None
    layout: Literal["row", "column"] | None = None
    props: dict[str, Any] = Field(default_factory=dict)
    style: dict[str, str] = Field(default_factory=dict)
    css: dict[str, str] = Field(default_factory=dict)
    html: str | None = None
    children: list[LayoutNode] = Field(default_factory=list)

    @field_validator("css", mode="before")
    @classmethod
    def _css(cls, v: Any) -> dict[str, str]:
        return clean_declarations(v) if v else {}

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()

    def find(self, node_id: str) -> LayoutNode | None:
        for node in self.walk():
            if node.id == node_id:
                return node
        return None


class NodePatch(BaseModel):
    type: NodeType | None = None
    text: str | None = None
    style: dict[str, str] = Field(default_factory=dict)
    css: dict[str, str] = Field(default_factory=dict)
    html: str | None = None
    hidden: bool = False
    props: dict[str, Any] = Field(default_factory=dict)

    @field_validator("style", mode="before")
    @classmethod
    def _style(cls, v: Any) -> dict[str, str]:
        return clean_style(v if isinstance(v, dict) else {})

    @field_validator("css", mode="before")
    @classmethod
    def _css(cls, v: Any) -> dict[str, str]:
        return clean_declarations(v) if v else {}

    def is_empty(self) -> bool:
        return (self.type is None and self.text is None and not self.style and not self.css
                and self.html is None and not self.hidden and not self.props)


class Addition(BaseModel):
    node: LayoutNode
    position: Literal["top", "bottom"] = "bottom"
    after: str | None = None
    inside: str | None = None


class Move(BaseModel):
    target: str
    position: Literal["top", "bottom"] = "bottom"
    after: str | None = None
    inside: str | None = None


class SitePage(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    slug: str = Field(default="", max_length=40, pattern=r"^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)?$")
    sections: list[str] = Field(default_factory=list, max_length=60)
    description: str | None = Field(default=None, max_length=200)


class PageStyle(BaseModel):
    pages: list[SitePage] | None = Field(default=None, max_length=8)
    title: str | None = None
    description: str | None = None
    accent: str | None = None
    bg: str | None = None
    color: str | None = None
    font: str | None = None
    css: str | None = None
    logo_image: str | None = None

    @field_validator("accent", "bg", "color")
    @classmethod
    def _color(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        return v.lower() if COLOR_RE.match(v) else None

    @field_validator("font")
    @classmethod
    def _font(cls, v: str | None) -> str | None:
        return v if v in FONT_CHOICES else None

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        return v.strip()[:80] if v else None

    @field_validator("description")
    @classmethod
    def _description(cls, v: str | None) -> str | None:
        return " ".join(v.split())[:200] or None if v else None

    @field_validator("css")
    @classmethod
    def _page_css(cls, v: str | None) -> str | None:
        return v[:20_000] if v else None

    @field_validator("logo_image")
    @classmethod
    def _logo_image(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if len(v) > 350_000 or not re.fullmatch(
            r"data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/]+={0,2}", v
        ):
            raise ValueError("logo must be a small PNG, JPEG, or WebP data URL")
        return v


class Overlay(BaseModel):
    nodes: dict[str, NodePatch] = Field(default_factory=dict)
    additions: list[Addition] = Field(default_factory=list)
    moves: list[Move] = Field(default_factory=list)
    page: PageStyle = Field(default_factory=PageStyle)


class CreateProject(BaseModel):
    name: str = "Untitled site"


class RenameProject(BaseModel):
    name: str


class OwnedProject(BaseModel):
    id: str
    token: str


class ProjectSummaries(BaseModel):
    projects: list[OwnedProject] = Field(default_factory=list)


OrderStatusName = Literal["new", "done", "cancelled"]


class OrderStatus(BaseModel):
    status: OrderStatusName


class SelectTheme(BaseModel):
    theme_id: str


class SaveVersion(BaseModel):
    label: str = "Manual save"


class PublishRequest(BaseModel):
    site_name: str
