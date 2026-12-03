from __future__ import annotations

from functools import lru_cache
from html import escape
from html.parser import HTMLParser

from app.pipeline.contrast import harmonize, palette_var, surface_var
from app.pipeline.safe_css import clean_declarations, declarations_to_str, scope_stylesheet
from app.schemas import is_sensitive_field

MAX_HTML = 30_000

ALLOWED_TAGS = {
    "div", "section", "article", "aside", "header", "footer", "nav", "main", "span", "p",
    "h1", "h2", "h3", "h4", "h5", "h6", "a", "img", "ul", "ol", "li", "strong", "em", "b", "i",
    "u", "small", "mark", "br", "hr", "blockquote", "q", "cite", "figure", "figcaption",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption", "button", "input", "label",
    "form", "textarea", "select", "option", "details", "summary", "time", "code", "pre",
    "dl", "dt", "dd", "picture", "sup", "sub",
    "svg", "path", "circle", "rect", "line", "polyline", "polygon", "g", "ellipse", "text",
    "defs", "lineargradient", "radialgradient", "stop",
}
VOID_TAGS = {"br", "hr", "img", "input"}
DROP_WITH_CONTENT = {"script", "iframe", "object", "embed", "noscript", "template", "title", "head"}

GLOBAL_ATTRS = {"class", "id", "title", "role", "style", "lang", "dir", "tabindex"}
TAG_ATTRS = {
    "a": {"href", "target", "rel"},
    "img": {"src", "alt", "width", "height", "loading"},
    "input": {"type", "placeholder", "name", "value", "checked", "required", "min", "max"},
    "button": {"type"},
    "label": {"for"},
    "textarea": {"placeholder", "rows", "name"},
    "select": {"name"},
    "option": {"value", "selected"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan", "scope"},
    "ol": {"start", "reversed"},
    "time": {"datetime"},
    "details": {"open"},
    "form": {"action"},
}
ORDER_ACTION_PREFIX = "/api/public/orders/"
FORM_ACTION_PREFIXES = (ORDER_ACTION_PREFIX, "/api/public/records/")
FIELD_TAGS = {"input", "textarea", "select"}
SVG_ATTRS = {
    "viewbox", "d", "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin",
    "cx", "cy", "r", "x", "y", "x1", "y1", "x2", "y2", "width", "height", "points", "rx", "ry",
    "transform", "xmlns", "opacity", "fill-opacity", "stroke-opacity", "offset", "stop-color",
    "gradientunits", "font-size", "text-anchor", "fill-rule", "clip-rule", "aria-hidden",
}
SVG_TAGS = {"svg", "path", "circle", "rect", "line", "polyline", "polygon", "g", "ellipse", "text",
            "defs", "lineargradient", "radialgradient", "stop"}
SVG_CASE = {"viewbox": "viewBox", "lineargradient": "linearGradient", "radialgradient": "radialGradient",
            "gradientunits": "gradientUnits"}


def _asks_for_secret(attrs: list[tuple[str, str | None]]) -> bool:
    values = {name.lower(): value or "" for name, value in attrs}
    if values.get("type", "").strip().lower() == "password":
        return True
    return any(is_sensitive_field(values.get(name, "")) for name in ("name", "placeholder", "id", "aria-label"))


def _safe_url(value: str, kind: str) -> bool:
    v = value.strip().lower()
    if kind == "href":
        return v.startswith(("https://", "http://", "mailto:", "tel:", "#")) or v == ""
    return v.startswith(("https://", "/api/public/images/")) or v.startswith(("data:image/png", "data:image/jpeg",
                                                     "data:image/gif", "data:image/webp"))


def safe_image_src(value: str) -> bool:
    return _safe_url(value, "src")


class _Sanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.styles: list[str] = []
        self.skip_depth = 0
        self.skip_tag: str | None = None
        self.in_style = False
        self.open: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.skip_depth:
            if tag in DROP_WITH_CONTENT or tag == self.skip_tag:
                self.skip_depth += 1
            return
        if tag in DROP_WITH_CONTENT:
            self.skip_depth = 1
            return
        if tag == "style":
            self.in_style = True
            return
        if tag not in ALLOWED_TAGS:
            return
        if tag in FIELD_TAGS and _asks_for_secret(attrs):
            if tag != "input":
                self.skip_tag = tag
                self.skip_depth = 1
            return
        is_svg = tag in SVG_TAGS
        allowed = GLOBAL_ATTRS | TAG_ATTRS.get(tag, set()) | (SVG_ATTRS if is_svg else set())
        parts: list[str] = []
        for name, value in attrs:
            name = name.lower()
            value = value or ""
            if name.startswith("on"):
                continue
            if not (name in allowed or name.startswith("aria-") or name.startswith("data-")):
                continue
            if name == "action" and not value.strip().startswith(FORM_ACTION_PREFIXES):
                continue
            if name == "href" and not _safe_url(value, "href"):
                value = "#"
            if name == "src" and not _safe_url(value, "src"):
                continue
            if name == "target":
                value = "_blank"
            if name == "style":
                value = declarations_to_str(harmonize(clean_declarations(value)))
                if not value:
                    continue
            if name == "data-id":
                continue
            out_name = SVG_CASE.get(name, name) if is_svg else name
            parts.append(f' {out_name}="{escape(value, quote=True)}"')
        if tag == "a" and any(n == "target" for n, _ in attrs):
            parts.append(' rel="noopener noreferrer"')
        out_tag = SVG_CASE.get(tag, tag)
        self.out.append(f"<{out_tag}{''.join(parts)}>")
        if tag not in VOID_TAGS:
            self.open.append(out_tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS and self.open and self.open[-1] == SVG_CASE.get(tag, tag):
            self.out.append(f"</{self.open.pop()}>")

    def handle_endtag(self, tag: str) -> None:
        if self.skip_depth:
            if tag in DROP_WITH_CONTENT or tag == self.skip_tag:
                self.skip_depth -= 1
                if not self.skip_depth:
                    self.skip_tag = None
            return
        if tag == "style":
            self.in_style = False
            return
        out_tag = SVG_CASE.get(tag, tag)
        if out_tag in self.open:
            while self.open:
                t = self.open.pop()
                self.out.append(f"</{t}>")
                if t == out_tag:
                    break

    def handle_data(self, data: str) -> None:
        if self.skip_depth:
            return
        if self.in_style:
            self.styles.append(data)
        else:
            self.out.append(escape(data, quote=False))

    def result(self) -> tuple[str, str]:
        while self.open:
            self.out.append(f"</{self.open.pop()}>")
        return "".join(self.out), "\n".join(self.styles)


def render_custom(html: str, scope: str) -> str:
    palette = palette_var.get()
    return _render_custom(html, scope, tuple(sorted(palette.items())) if palette else None, surface_var.get())


@lru_cache(maxsize=256)
def _render_custom(html: str, scope: str, _palette: tuple | None, _surface: float | None) -> str:
    parser = _Sanitizer()
    parser.feed(html[:MAX_HTML])
    parser.close()
    body, css = parser.result()
    scoped = scope_stylesheet(css, scope) if css.strip() else ""
    return (f"<style>{scoped}</style>" if scoped else "") + body
