"""Random website sketches with a known element type for every drawn box.

Pages are laid out on a 1000-unit grid, then scaled, moved and jittered so the
same layout appears at many canvas sizes, the way people really draw.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from app.schemas import Shape

WORDS = ["Menu", "About", "Contact", "Gallery", "Shop", "Order now", "Book a table", "Our story",
         "Fresh bread", "Reviews", "Learn more", "Sign up", "Visit us", "Hours", "Prices"]
CLOSED_PATH = [(0.0, 0.02), (0.5, 0.0), (1.0, 0.01), (0.99, 0.5), (1.0, 1.0), (0.5, 0.99), (0.0, 1.0),
               (0.01, 0.5), (0.02, 0.04)]


@dataclass
class Sketch:
    shapes: list[Shape] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)


class _Canvas:
    def __init__(self, rng: random.Random, hard: bool = False):
        self.rng = rng
        self.sketch = Sketch()
        self.scale = rng.uniform(0.3, 2.8) if hard else rng.uniform(0.45, 2.0)
        self.origin = (rng.uniform(-400, 400), rng.uniform(-300, 300))
        self.wobble = rng.uniform(0.01, 0.03) if hard else rng.uniform(0.0, 0.012)
        self.hand_drawn = rng.random() < 0.25

    def _place(self, x: float, y: float, w: float, h: float) -> tuple[float, float, float, float]:
        j = lambda v, size: v + self.rng.gauss(0, self.wobble * size)
        ox, oy = self.origin
        s = self.scale
        w2, h2 = max(j(w, w), 8), max(j(h, h), 8)
        return ox + j(x, 1000) * s, oy + j(y, 1000) * s, w2 * s, h2 * s

    def box(self, label: str, x: float, y: float, w: float, h: float, text: str = "") -> None:
        sid = f"b{len(self.sketch.shapes)}"
        px, py, pw, ph = self._place(x, y, w, h)
        if self.hand_drawn and label not in {"button", "input"} and self.rng.random() < 0.6:
            shape = Shape(id=sid, kind="draw", x=px, y=py, w=pw, h=ph, points=CLOSED_PATH)
        else:
            shape = Shape(id=sid, kind="geo", geo="rectangle", x=px, y=py, w=pw, h=ph, text=text)
        self.sketch.shapes.append(shape)
        self.sketch.labels[sid] = label
        if label == "image" and self.rng.random() < 0.5:
            for n, points in enumerate(([(0.0, 0.0), (1.0, 1.0)], [(1.0, 0.0), (0.0, 1.0)])):
                self.sketch.shapes.append(Shape(id=f"{sid}x{n}", kind="draw", x=px, y=py, w=pw, h=ph,
                                                points=points))

    def text(self, x: float, y: float, w: float, h: float, words: str, size: str = "m") -> None:
        sid = f"t{len(self.sketch.shapes)}"
        px, py, pw, ph = self._place(x, y, w, h)
        self.sketch.shapes.append(Shape(id=sid, kind="text", x=px, y=py, w=pw, h=ph, text=words, size=size))

    def word(self) -> str:
        return self.rng.choice(WORDS)


def _navbar(c: _Canvas, x: float, y: float, w: float) -> float:
    h = c.rng.uniform(45, 95)
    width = w * c.rng.uniform(0.9, 1.0)
    if c.rng.random() < 0.3:
        c.box("navbar", x, y, width, h, text=c.rng.choice(["Hala's Café", "Sunny Bakery", "Studio"]))
        return h
    c.box("navbar", x, y, width, h)
    c.text(x + 20, y + h * 0.3, 120, h * 0.4, c.rng.choice(["Logo", "Bakery", "Café"]))
    links = c.rng.randint(2, 5)
    for i in range(links):
        c.text(x + width - 90 * (links - i) - 10, y + h * 0.3, 70, h * 0.4, c.word())
    return h


def _button(c: _Canvas, x: float, y: float) -> tuple[float, float]:
    w, h = c.rng.uniform(110, 230), c.rng.uniform(36, 64)
    if c.rng.random() < 0.6:
        c.box("button", x, y, w, h, text=c.word())
    else:
        c.box("button", x, y, w, h)
        c.text(x + 15, y + h * 0.25, w - 30, h * 0.5, c.word())
    return w, h


def _hero(c: _Canvas, x: float, y: float, w: float) -> float:
    h = c.rng.uniform(230, 440)
    labelled = c.rng.random() < 0.25
    c.box("section", x, y, w, h, text="More than coffee" if labelled else "")
    if labelled:
        return h
    c.text(x + 40, y + 40, w * 0.45, 50, "Fresh coffee every morning", size=c.rng.choice(["l", "xl"]))
    c.text(x + 40, y + 110, w * 0.45, 40, "Baked daily in Ramallah")
    bx = x + 40
    for _ in range(c.rng.randint(1, 2)):
        bw, _ = _button(c, bx, y + h - 100)
        bx += bw + 20
    if c.rng.random() < 0.6:
        c.box("image", x + w * 0.58, y + 40, w * 0.36, h - 80)
    return h


def _cards(c: _Canvas, x: float, y: float, w: float) -> float:
    count = c.rng.randint(2, 4)
    card_h = c.rng.uniform(170, 320)
    h = card_h + c.rng.uniform(90, 140)
    c.box("section", x, y, w, h)
    c.text(x + 30, y + 20, 260, 40, c.word(), size="l")
    gap = c.rng.uniform(15, 35)
    card_w = (w - 60 - gap * (count - 1)) / count
    for i in range(count):
        cx, cy = x + 30 + i * (card_w + gap), y + h - card_h - 25
        c.box("card", cx, cy, card_w, card_h)
        if c.rng.random() < 0.8:
            c.box("image", cx + 10, cy + 10, card_w - 20, card_h * c.rng.uniform(0.4, 0.55))
        c.text(cx + 10, cy + card_h * 0.62, card_w - 20, 30, c.word())
        if c.rng.random() < 0.35:
            _button(c, cx + 10, cy + card_h - 60)
    return h


def _text_section(c: _Canvas, x: float, y: float, w: float) -> float:
    h = c.rng.uniform(120, 280)
    if c.rng.random() < 0.3:
        c.box("section", x, y, w, h, text=c.word())
        return h
    c.box("section", x, y, w, h)
    c.text(x + 30, y + 25, 300, 45, c.word(), size="l")
    c.text(x + 30, y + 85, w * 0.7, 40, "We roast beans every week and bake fresh each morning.")
    if c.rng.random() < 0.4:
        c.box("image", x + w * 0.72, y + 20, w * 0.24, h - 40)
    return h


def _form(c: _Canvas, x: float, y: float, w: float) -> float:
    fields = c.rng.randint(2, 4)
    field_h = c.rng.uniform(32, 52)
    h = 90 + fields * (field_h + 18) + 80
    c.box("form", x, y, w, h)
    c.text(x + 30, y + 25, 300, 40, "Contact us", size="l")
    for i in range(fields):
        c.box("input", x + 30, y + 85 + i * (field_h + 18), c.rng.uniform(260, min(560, w - 60)), field_h)
    _button(c, x + 30, y + h - 70)
    return h


def _footer(c: _Canvas, x: float, y: float, w: float) -> float:
    h = c.rng.uniform(55, 120)
    c.box("footer", x, y, w * c.rng.uniform(0.9, 1.0), h)
    for i in range(c.rng.randint(1, 3)):
        c.text(x + 30 + i * 220, y + h * 0.35, 180, 30, c.rng.choice(["© 2026", "Ramallah", "Instagram"]))
    return h


def sketch(rng: random.Random, hard: bool = False) -> Sketch:
    c = _Canvas(rng, hard)
    y = 0.0
    gap = lambda: rng.uniform(15, 45)
    if rng.random() < 0.85:
        y += _navbar(c, 0, y, 1000) + gap()
    sidebar = rng.random() < 0.15
    x, w = (rng.uniform(200, 280), 0.0) if sidebar else (0.0, 0.0)
    w = 1000 - x
    body_top = y
    blocks = [_hero] if rng.random() < 0.75 else []
    blocks += rng.choices([_cards, _text_section, _form], weights=[4, 3, 2], k=rng.randint(1, 3))
    for block in blocks:
        y += block(c, x, y, w) + gap()
    if sidebar:
        c.box("sidebar", 0, body_top, x - 25, y - body_top - 20)
        for i in range(rng.randint(2, 5)):
            c.text(20, body_top + 30 + i * 50, x - 70, 30, c.word())
    if rng.random() < 0.7:
        _footer(c, 0, y, 1000)
    return c.sketch
