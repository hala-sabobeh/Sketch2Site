from __future__ import annotations

import re
from typing import Any

from app.pipeline.contrast import harmonize

PROP_RE = re.compile(r"^-{0,2}[a-z][a-z0-9-]{0,40}$")
BLOCKED_PROPS = {"behavior", "-moz-binding", "-ms-behavior"}
BAD_VALUE_RE = re.compile(r"[{}<>\\]|expression\s*\(|javascript:|vbscript:|@import", re.IGNORECASE)
URL_RE = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.IGNORECASE)
SAFE_URL_RE = re.compile(r"^(https://|/api/public/images/[\w./-]+$|data:image/(png|jpe?g|gif|webp|svg\+xml)[;,])", re.IGNORECASE)
MAX_DECLS = 40
MAX_VALUE = 400
MAX_SHEET = 20_000


def _kebab(name: str) -> str:
    return re.sub(r"(?<!^)([A-Z])", r"-\1", name.strip()).lower()


def safe_value(value: str) -> bool:
    if not value or len(value) > MAX_VALUE or ";" in value or BAD_VALUE_RE.search(value):
        return False
    return all(SAFE_URL_RE.match(m.group(2).strip()) for m in URL_RE.finditer(value))


def _fluid_columns(value: str) -> str:
    compact = value.strip().lower()
    repeated = re.fullmatch(r"repeat\(\s*(\d+)\s*,\s*[\d.]*(fr|px|%)?\s*\)", compact)
    tracks = compact.split()
    fixed = len(tracks) >= 2 and all(re.fullmatch(r"[\d.]+(fr|px|%)", t) for t in tracks)
    if (repeated and int(repeated.group(1)) >= 2) or fixed:
        return "repeat(auto-fit,minmax(min(220px,100%),1fr))"
    return value


def clean_declarations(css: Any) -> dict[str, str]:
    pairs: list[tuple[str, str]] = []
    if isinstance(css, dict):
        pairs = [(str(k), str(v)) for k, v in css.items() if isinstance(v, (str, int, float))]
    elif isinstance(css, str):
        for decl in css.split(";"):
            if ":" in decl:
                k, v = decl.split(":", 1)
                pairs.append((k, v))
    out: dict[str, str] = {}
    for prop, value in pairs[:MAX_DECLS]:
        prop = _kebab(prop)
        value = value.strip().removesuffix("!important").strip()
        if PROP_RE.match(prop) and prop not in BLOCKED_PROPS and safe_value(value):
            out[prop] = _fluid_columns(value) if prop == "grid-template-columns" else value
    if out.get("display", "").lower() == "flex" and "column" not in out.get("flex-direction", "").lower():
        out.setdefault("flex-wrap", "wrap")
    return out


def declarations_to_str(decls: dict[str, str]) -> str:
    return ";".join(f"{k}:{v}" for k, v in decls.items())


def _split_blocks(css: str) -> list[tuple[str, str]]:
    blocks: list[tuple[str, str]] = []
    i, n = 0, len(css)
    while i < n:
        open_idx = css.find("{", i)
        if open_idx < 0:
            break
        prelude = css[i:open_idx].strip()
        depth, j = 1, open_idx + 1
        while j < n and depth:
            if css[j] == "{":
                depth += 1
            elif css[j] == "}":
                depth -= 1
            j += 1
        blocks.append((prelude, css[open_idx + 1:j - 1]))
        i = j
    return blocks


def _scope_selector(selector: str, scope: str) -> str:
    selector = selector.strip()
    if not selector:
        return ""
    if selector in {":root", "html", "body", ":host", "&"}:
        return scope
    return f"{scope} {selector}"


def scope_stylesheet(css: str, scope: str) -> str:
    css = re.sub(r"/\*.*?\*/", "", css[:MAX_SHEET], flags=re.DOTALL)
    css = css.replace("</", "")
    css = re.sub(r"@(import|charset|namespace)\b[^;{}]*;?", "", css, flags=re.IGNORECASE)
    out: list[str] = []
    for prelude, body in _split_blocks(css):
        low = prelude.lower()
        if low.startswith(("@media", "@supports", "@container")):
            if re.fullmatch(r"@[a-z]+[^{};<>\\]*", prelude):
                inner = scope_stylesheet(body, scope)
                if inner:
                    out.append(f"{prelude}{{{inner}}}")
        elif low.startswith("@keyframes"):
            if re.fullmatch(r"@keyframes\s+[a-zA-Z0-9_-]+", prelude):
                frames = []
                for step, decls in _split_blocks(body):
                    if re.fullmatch(r"(from|to|\d{1,3}%)(\s*,\s*(from|to|\d{1,3}%))*", step.strip()):
                        frames.append(f"{step.strip()}{{{declarations_to_str(clean_declarations(decls))}}}")
                out.append(f"{prelude}{{{''.join(frames)}}}")
        elif prelude.startswith("@") or not prelude:
            continue
        else:
            if re.search(r"[<>{};\\]|javascript:", prelude, re.IGNORECASE):
                continue
            selectors = [s for s in (_scope_selector(p, scope) for p in prelude.split(",")) if s]
            decls = harmonize(clean_declarations(body))
            if selectors and decls:
                out.append(f"{','.join(selectors)}{{{declarations_to_str(decls)}}}")
    return "".join(out)
