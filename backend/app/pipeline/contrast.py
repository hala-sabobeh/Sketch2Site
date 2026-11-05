from __future__ import annotations

import re
from contextvars import ContextVar

MIN_RATIO = 3.0
DARK_TEXT = {"--text": "#1a1a1a", "--muted": "#4a4a4a", "color": "#1a1a1a"}
LIGHT_TEXT = {"--text": "#f7f7f7", "--muted": "#d6d6d6", "color": "#f7f7f7"}
BACKGROUND_PROPS = ("background", "background-color", "background-image")

NAMED_COLORS = {
    "white": (255, 255, 255), "black": (0, 0, 0), "pink": (255, 192, 203), "red": (255, 0, 0),
    "blue": (0, 0, 255), "green": (0, 128, 0), "yellow": (255, 255, 0), "orange": (255, 165, 0),
    "purple": (128, 0, 128), "gray": (128, 128, 128), "grey": (128, 128, 128), "navy": (0, 0, 128),
    "teal": (0, 128, 128), "brown": (165, 42, 42), "beige": (245, 245, 220), "gold": (255, 215, 0),
    "ivory": (255, 255, 240), "cream": (255, 253, 208), "tomato": (255, 99, 71), "coral": (255, 127, 80),
    "lavender": (230, 230, 250), "skyblue": (135, 206, 235), "salmon": (250, 128, 114), "crimson": (220, 20, 60),
}
TOKEN_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)|\b[a-zA-Z]{3,20}\b")
VAR_RE = re.compile(r"var\(\s*(--[a-zA-Z0-9-]+)\s*(?:,\s*([^)]*))?\)")

palette_var: ContextVar[dict[str, str] | None] = ContextVar("palette", default=None)
surface_var: ContextVar[float | None] = ContextVar("surface", default=None)


def _channels(token: str) -> tuple[float, ...] | None:
    token = token.lower()
    if token.startswith("#"):
        digits = token[1:]
        if len(digits) in {3, 4}:
            digits = "".join(c * 2 for c in digits[:3])
        return tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4)) if len(digits) in {6, 8} else None
    if token.startswith("rgb"):
        parts = re.findall(r"[\d.]+", token)
        return tuple(float(x) for x in parts[:3]) if len(parts) >= 3 else None
    return NAMED_COLORS.get(token)


def _resolve(value: str, palette: dict[str, str]) -> str:
    return VAR_RE.sub(lambda m: palette.get(m.group(1), m.group(2) or ""), value)


def luminance(value: str, palette: dict[str, str]) -> float | None:
    colors = [c for c in (_channels(t) for t in TOKEN_RE.findall(_resolve(value, palette))) if c is not None]
    if not colors:
        return None
    levels = []
    for color in colors:
        r, g, b = [(v / 255 / 12.92) if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in color]
        levels.append(0.2126 * r + 0.7152 * g + 0.0722 * b)
    return sum(levels) / len(levels)


def ratio(a: float, b: float) -> float:
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def _text_for(level: float) -> dict[str, str]:
    return DARK_TEXT if ratio(0.0, level) >= ratio(1.0, level) else LIGHT_TEXT


def fixed_background_level(decls: dict[str, str]) -> float | None:
    palette = palette_var.get()
    background = next((decls[p] for p in BACKGROUND_PROPS if p in decls), None)
    if palette is None or not background or "var(" in background:
        return None
    return luminance(background, palette)


def harmonize(decls: dict[str, str]) -> dict[str, str]:
    palette = palette_var.get()
    if palette is None or not decls:
        return decls
    out = dict(decls)
    background = next((out[p] for p in BACKGROUND_PROPS if p in out), None)
    level = luminance(background, palette) if background else None
    color = out.get("color")
    color_level = luminance(color, palette) if color else None

    if level is not None:
        text = _text_for(level)
        if color_level is not None and ratio(color_level, level) < MIN_RATIO:
            out["color"] = text["color"]
        elif color is None:
            out["color"] = text["color"]
        if "var(" not in background:
            out.setdefault("--text", text["--text"])
            out.setdefault("--muted", text["--muted"])
    elif background is None and color_level is not None:
        surface = surface_var.get()
        behind = [surface] if surface is not None else [luminance(palette[k], palette) or 0.0 for k in ("--bg", "--surface")]
        if min(ratio(color_level, level_behind) for level_behind in behind) < MIN_RATIO:
            out["color"] = "var(--text)"
    return out
