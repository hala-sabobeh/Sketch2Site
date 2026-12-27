from __future__ import annotations

import base64
from contextvars import ContextVar
from html import escape
import json
import re
from urllib.parse import quote_plus

from app.live_values import live_spec, marker
from app.pipeline.contrast import adapt_palette, fixed_background_level, harmonize, palette_var, surface_var
from app.pipeline import site_pages
from app.pipeline.custom_html import render_custom
from app.pipeline.safe_css import declarations_to_str, scope_stylesheet
from app.pipeline.widget_policy import widget_code_allowed
from app.pipeline.themes import FONTS, get_theme
from app.schemas import LayoutNode, PageStyle

PAGE_LINK = "page:"
current_page_var: ContextVar[str | None] = ContextVar("current_page", default=None)

RADIUS = {"none": "0", "sm": "4px", "md": "10px", "lg": "18px", "full": "999px"}
SIZE = {"sm": "0.875em", "md": "1em", "lg": "1.35em", "xl": "1.8em"}
BORDER = {"none": "none", "thin": "1px solid var(--border)", "thick": "3px solid currentColor"}
SHADOW = {"none": "none", "sm": "0 2px 8px rgba(0,0,0,.08)", "lg": "0 14px 36px rgba(0,0,0,.18)"}
PADDING = {"sm": "8px", "md": "16px", "lg": "32px"}
ALIGN_SELF = {"left": "flex-start", "center": "center", "right": "flex-end"}

DEFAULT_TEXT = {
    "heading": "Your headline here",
    "paragraph": "A short description goes here. Tell visitors what makes this special.",
    "button": "Button",
    "link": "Link",
    "logo": "Brand",
    "input": "Your answer",
}

FORM_INPUT_LABELS = {
    1: ("Your email",),
    2: ("Your name", "Your email"),
    3: ("Your name", "Your email", "Your message"),
}

IMAGE_SVG = (
    '<svg viewBox="0 0 64 48" aria-hidden="true"><circle cx="46" cy="14" r="6"/>'
    '<path d="M4 44 L22 22 L34 34 L42 26 L60 44 Z"/></svg>'
)

PAGE_IMAGE_RE = re.compile(r"""<img\b[^>]*?\bsrc\s*=\s*["']((?:https://|/api/public/images/)[^"'\s>]+)""", re.IGNORECASE)
TABLE_NAME_RE = re.compile(r"[a-z][a-z0-9_]{0,39}")
TAG_OR_STYLE_RE = re.compile(r"<style\b.*?</style>|<script\b.*?</script>|<[^>]+>", re.IGNORECASE | re.DOTALL)

BASE_CSS = """
*{box-sizing:border-box;margin:0}
html{-webkit-text-size-adjust:100%;scroll-behavior:smooth}
body{background:var(--bg);color:var(--text);font-family:var(--font-body);line-height:1.6;
  font-size:16px;min-height:100vh}
h1,h2,h3,h4{font-family:var(--font-heading);line-height:1.2;letter-spacing:-0.01em}
h1{font-size:clamp(2rem,4vw,3rem)}h2{font-size:clamp(1.5rem,3vw,2.1rem)}
h3{font-size:1.3rem}h4{font-size:1.1rem}
p{color:var(--muted);max-width:68ch}
a{color:inherit}
.page{max-width:1200px;margin:0 auto;padding:0 var(--space) calc(var(--space)*2);
  display:flex;flex-direction:column;gap:var(--space)}
.col{display:flex;flex-direction:column;gap:calc(var(--space)*0.6)}
.row{display:flex;flex-direction:row;gap:var(--space);align-items:stretch}
.row>*{min-width:0}
.row:not(.navbar){flex-wrap:wrap}
.row>.section,.row>.card,.row>.group,.row>.form,.row>.footer{flex:1 1 220px;min-width:min(220px,100%)}
.row:not(.navbar):has(>[data-type="card"]):not(:has(>:not([data-type="card"]):not(style))){display:grid;grid-template-columns:repeat(auto-fit,minmax(min(200px,100%),1fr))}
.row:not(.navbar):has(>[data-type="card"]):not(:has(>:not([data-type="card"]):not(style)))>*{min-width:0;width:auto!important}
.row>.custom,.row>.widget{flex:1 1 320px;min-width:min(320px,100%)}
.row>.btn,.row>.link,.row>.logo,.row>.check{align-self:center}
.col>.btn{align-self:flex-start}
.group.col{justify-content:center}
.navbar{display:flex;align-items:center;gap:var(--space);padding:16px var(--space);
  background:var(--nav-bg);border-bottom:1px solid var(--border);
  margin:0 calc(var(--space)*-1);position:sticky;top:0;z-index:10;
  -webkit-backdrop-filter:saturate(1.4) blur(10px);backdrop-filter:saturate(1.4) blur(10px)}
.navbar>.logo:first-child{margin-inline-end:auto}
.section{padding:calc(var(--space)*1.2) 0}
.card,.form{background:var(--surface);border:1px solid var(--border);
  border-radius:var(--radius);padding:var(--space)}
.section:empty,.card:empty,.form:empty,.group:empty{border:2px dashed var(--border);
  border-radius:var(--radius);background:var(--surface)}
.footer:empty{min-height:72px}
.footer{background:var(--surface);color:var(--muted);border-radius:var(--radius);
  padding:calc(var(--space)*1.5) var(--space);align-items:center;margin-top:var(--space);font-size:.92rem}
.footer.row{justify-content:center;flex-wrap:wrap}
.btn{display:inline-block;background:var(--accent);color:var(--accent-text);text-decoration:none;
  font-weight:600;padding:.7em 1.4em;border-radius:var(--radius);text-align:center;
  border:none;cursor:pointer;white-space:nowrap;transition:filter .2s ease,transform .2s ease,box-shadow .2s ease}
.btn:hover{filter:brightness(1.08);transform:translateY(-1px);box-shadow:0 6px 18px rgba(0,0,0,.12)}
.card{transition:transform .25s ease,box-shadow .25s ease}
.card:hover{transform:translateY(-2px);box-shadow:0 10px 28px rgba(0,0,0,.08)}
a:focus-visible,.btn:focus-visible,.input:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
@supports (animation-timeline:view()){
  @keyframes rise{from{opacity:0;transform:translateY(24px)}to{opacity:1;transform:none}}
  .page>.section,.page>.custom,.page>.form{animation:rise linear both;animation-timeline:view();animation-range:entry 0% cover 22%}}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}
  *,*::before,*::after{animation:none!important;transition:none!important}}
.link{text-decoration:none;font-weight:500;color:var(--text);opacity:.85}
.logo{display:inline-flex;align-items:center;gap:10px;font-family:var(--font-heading);
  font-weight:800;font-size:1.25rem;text-decoration:none;color:var(--text)}
.logo-mark{width:30px;height:30px;border-radius:50%;background:var(--accent);flex:none}
.logo-image{width:36px;height:36px;object-fit:contain;flex:none}
.page img:not(.logo-image){max-height:min(560px,75vh)!important;object-fit:cover}
.section[id]{scroll-margin-top:90px}
.navbar a:hover,.navbar a:focus-visible{color:var(--accent);text-decoration:underline;text-underline-offset:5px}
.navbar a[aria-current=page]{color:var(--accent);font-weight:600}
.img{background:linear-gradient(135deg,var(--surface),var(--border));border-radius:var(--radius);
  display:flex;align-items:center;justify-content:center;width:100%;overflow:hidden}
.img svg{width:56px;height:42px;fill:var(--muted);opacity:.55}
.img.round{border-radius:50%;aspect-ratio:1;width:auto}
.input{width:100%;padding:.75em 1em;border:1px solid var(--border);border-radius:var(--radius);
  background:var(--bg);color:var(--text);font:inherit}
.check{display:inline-flex;gap:8px;align-items:center;color:var(--muted)}
hr.divider{border:none;border-top:1px solid var(--border);width:100%}
.placeholder{border:2px dashed var(--border);border-radius:var(--radius);min-height:60px;
  display:flex;align-items:center;justify-content:center;color:var(--muted);font-size:.85rem}
.empty{min-height:90vh;display:flex;flex-direction:column;align-items:center;justify-content:center;
  color:var(--muted);text-align:center;gap:8px}
.with-sidebar{display:grid;grid-template-columns:240px 1fr;min-height:100vh}
.with-sidebar>.page{max-width:none;width:100%}
.sidebar{display:flex;flex-direction:column;gap:14px;padding:24px 20px;background:var(--nav-bg);
  border-inline-end:1px solid var(--border);position:sticky;top:0;height:100vh;overflow-y:auto}
.sidebar>.logo{margin-bottom:12px}
.list{padding-inline-start:1.2em;color:var(--muted);display:flex;flex-direction:column;gap:6px}
.quote{border-inline-start:4px solid var(--accent);padding-block:8px;padding-inline-start:20px;font-size:1.15rem;font-style:italic}
.quote p{color:var(--text)}
.media{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);
  display:flex;align-items:center;justify-content:center;aspect-ratio:16/9;width:100%}
.media svg{width:64px;height:64px;fill:var(--accent);opacity:.85}
.map{background-image:linear-gradient(var(--border) 1px,transparent 1px),
  linear-gradient(90deg,var(--border) 1px,transparent 1px);background-size:32px 32px}
.custom{width:100%;overflow-wrap:anywhere}
.widget{width:100%;border:0;display:block}
.embed{border:0;display:block;padding:0}
html[dir="rtl"] h1,html[dir="rtl"] h2,html[dir="rtl"] h3,html[dir="rtl"] h4{letter-spacing:0}
.custom *{max-width:100%;min-width:0}
@media (max-width:720px){.with-sidebar{grid-template-columns:1fr}
  .sidebar{position:static;height:auto;flex-direction:row;flex-wrap:wrap;border-inline-end:none;
  border-bottom:1px solid var(--border)}.row{flex-direction:column}.navbar.row,.navbar{flex-direction:row;flex-wrap:wrap;
  position:sticky;top:0;gap:8px 16px}.navbar>.logo:first-child{margin-inline-end:auto;width:auto}[data-wp]{width:100%!important}}
"""


def _var_pairs(theme: dict[str, str], page: PageStyle) -> dict[str, str]:
    body_font = FONTS.get(page.font or theme["font_body"], FONTS["sans"])
    heading_font = FONTS.get(page.font or theme["font_heading"], FONTS["sans"])
    accent = page.accent or theme["accent"]
    pairs = {
        "--bg": page.bg or theme["bg"],
        "--surface": theme["surface"],
        "--text": page.color or theme["text"],
        "--muted": theme["muted"],
        "--accent": accent,
        "--accent-text": theme["accent_text"],
        "--border": theme["border"],
        "--radius": theme["radius"],
        "--space": theme["space"],
        "--nav-bg": page.bg or theme["nav_bg"],
        "--font-body": body_font,
        "--font-heading": heading_font,
    }
    return pairs


def _css_vars(pairs: dict[str, str]) -> str:
    return ":root{" + ";".join(f"{k}:{v}" for k, v in pairs.items()) + "}"


def _with_form_labels(node: LayoutNode) -> list[LayoutNode]:
    blank = [c for c in node.children if c.type == "input" and not c.text and not c.props.get("checkbox")]
    labels = FORM_INPUT_LABELS.get(len(blank), FORM_INPUT_LABELS[3])
    named = {c.id: labels[i] for i, c in enumerate(blank[:len(labels)])}
    return [c.model_copy(update={"text": named[c.id]}) if c.id in named else c for c in node.children]


FULL_WIDTH_TYPES = {"section", "footer", "navbar"}
NARROW_WIDTH_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(px|rem|em|%|ch|vw)\s*$", re.IGNORECASE)
NARROW_LIMITS = {"px": 960, "rem": 60, "em": 60, "%": 90, "ch": 120, "vw": 70}


def _full_width(node: LayoutNode) -> dict[str, str]:
    css = dict(node.css)
    if node.type not in FULL_WIDTH_TYPES:
        return css
    for key in ("max-width", "width"):
        match = NARROW_WIDTH_RE.match(str(css.get(key, "")))
        if match and float(match.group(1)) < NARROW_LIMITS[match.group(2).lower()]:
            del css[key]
    return css


def _node_style(node: LayoutNode, parent_layout: str) -> str:
    rules: list[str] = []
    s, p = node.style, node.props

    if parent_layout == "row" and node.type not in {"button", "link", "logo"}:
        rules.append(f"flex:{max(float(p.get('flex', 1)), 1):.0f} 1 0")
    if parent_layout == "column":
        if "wp" in p and node.type not in {"heading", "paragraph"}:
            rules.append(f"width:{float(p['wp']):.1f}%")
        align = s.get("align") or p.get("align")
        if align in ALIGN_SELF and (node.type in {"button", "input", "image", "placeholder"} or "wp" in p):
            rules.append(f"align-self:{ALIGN_SELF[align]}")
    if node.type in {"section", "card", "form", "image", "placeholder"} and p.get("min_h"):
        if node.type == "image" and p.get("round"):
            rules.append(f"height:{int(p['min_h'])}px")
        else:
            rules.append(f"min-height:{int(p['min_h'])}px")

    if "bg" in s:
        rules.append(f"background:{s['bg']}")
        if node.type in {"section", "group"}:
            rules.append("padding:var(--space);border-radius:var(--radius)")
    if "color" in s:
        rules.append(f"color:{s['color']}")
    if "radius" in s:
        rules.append(f"border-radius:{RADIUS[s['radius']]}")
    if "size" in s:
        rules.append(f"font-size:{SIZE[s['size']]}")
    if "align" in s:
        rules.append(f"text-align:{s['align']}")
        if node.type in {"section", "card", "form", "footer", "page"}:
            rules.append(f"align-items:{ALIGN_SELF[s['align']]}")
    if "weight" in s:
        rules.append(f"font-weight:{'700' if s['weight'] == 'bold' else '400'}")
    if "border" in s:
        rules.append(f"border:{BORDER[s['border']]}")
    if "shadow" in s:
        rules.append(f"box-shadow:{SHADOW[s['shadow']]}")
    if "padding" in s:
        rules.append(f"padding:{PADDING[s['padding']]}")
    if not s.get("align") and node.type in {"heading", "paragraph"} and p.get("align") == "center" \
            and parent_layout == "column":
        rules.append("text-align:center;align-self:center")
    css = _full_width(node)
    if css:
        rules.append(declarations_to_str(css))
    chosen = dict(css)
    if "color" in s:
        chosen["color"] = s["color"]
    if "bg" in s:
        chosen["background"] = s["bg"]
    fixes = {k: v for k, v in harmonize(chosen).items() if chosen.get(k) != v}
    if fixes:
        rules.append(declarations_to_str(fixes))
    return ";".join(rules)


def _attrs(node: LayoutNode, cls: str, parent_layout: str) -> str:
    style = _node_style(node, parent_layout)
    attrs = f' class="{cls}" data-id="{escape(node.id)}" data-type="{node.type}"'
    if "wp" in node.props:
        attrs += " data-wp"
    if style:
        attrs += f' style="{escape(style)}"'
    return attrs


def _text(node: LayoutNode) -> str:
    return escape(node.text if node.text else DEFAULT_TEXT.get(node.type, ""))


def _content(node: LayoutNode) -> str:
    spec = live_spec(node.props)
    if spec is None:
        return _text(node)
    return marker(spec, node.text or DEFAULT_TEXT.get(node.type, ""))


VIDEO_SVG = '<svg viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="22"/><path d="M19 15 L35 24 L19 33 Z" fill="#fff"/></svg>'
MAP_SVG = ('<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M24 4c-8 0-14 6-14 14 0 10 14 26 14 26s14-16 '
           '14-26c0-8-6-14-14-14z"/><circle cx="24" cy="18" r="5" fill="#fff"/></svg>')


YOUTUBE_ID_RE = re.compile(
    r"(?:youtube\.com/(?:watch\?(?:[^\s#]*&)?v=|embed/|shorts/|live/)|youtu\.be/)([\w-]{11})(?![\w-])"
)
GENERIC_PLACE_WORDS = {"map", "maps", "location", "our location", "find us", "خريطة", "الخريطة", "الموقع", "موقعنا"}
EMBED_SANDBOX = "allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-presentation"


def youtube_id(text: str | None) -> str | None:
    value = (text or "").strip()
    match = YOUTUBE_ID_RE.search(value)
    return match.group(1) if match else None


def map_query(text: str | None) -> str | None:
    value = " ".join((text or "").split())[:200]
    if len(value) < 3 or value.lower() in GENERIC_PLACE_WORDS:
        return None
    return value


def _embed_frame(node: LayoutNode, cls: str, src: str, title: str, parent_layout: str) -> str:
    return (f'<iframe sandbox="{EMBED_SANDBOX}" src="{escape(src, quote=True)}" title="{escape(title, quote=True)}" '
            f'loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen'
            f'{_attrs(node, cls, parent_layout)}></iframe>')


def _scope(node: LayoutNode) -> str:
    return f'[data-id="{node.id.replace(chr(34), "")}"]'


def _list_items(text: str | None) -> list[str]:
    lines = [ln.strip().lstrip("-*\u2022\u00b7").strip() for ln in (text or "").splitlines()]
    items = [ln for ln in lines if ln]
    return items or ["First item", "Second item", "Third item"]


def _slug(text: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^\w-]+", "-", text.lower(), flags=re.UNICODE)).strip("-")


def _widget_frame(node: LayoutNode, parent_layout: str, project_id: str | None) -> str:
    if not widget_code_allowed(node.html or ""):
        return f'<div{_attrs(node, "placeholder", parent_layout)}>This interactive section was removed for safety.</div>'
    payload = json.dumps({"code": node.html or "", "vars": dict(palette_var.get() or {})})
    encoded = base64.urlsafe_b64encode(payload.encode("utf-8")).rstrip(b"=").decode("ascii")
    title = escape(node.text or "Interactive section", quote=True)
    return (f'<iframe sandbox="allow-scripts allow-forms" src="/api/public/widget/{escape(project_id or "draft", quote=True)}'
            f'#{encoded}" title="{title}" loading="lazy"{_attrs(node, "widget", parent_layout)}></iframe>')


def _href(target: str | None) -> tuple[str, str]:
    if not target:
        return "#", ""
    if target.startswith(PAGE_LINK):
        href = target[len(PAGE_LINK):]
        here = current_page_var.get()
        return escape(href, quote=True), ' aria-current="page"' if here is not None and href == here else ""
    return f"#{escape(target, quote=True)}", ""


def _section_anchors(tree: LayoutNode, page_links: dict[str, str] | None = None
                     ) -> tuple[dict[str, str], dict[str, str]]:
    anchors: dict[str, str] = {}
    targets: dict[str, str] = {}
    used: set[str] = set()
    sections = [node for node in tree.walk() if node.type == "section"]
    for section in sections:
        heading = next((node.text for node in section.walk() if node.type == "heading" and node.text), None)
        slug = _slug(heading or section.id) or f"section-{len(anchors) + 1}"
        base = slug
        suffix = 2
        while slug in used:
            slug = f"{base}-{suffix}"
            suffix += 1
        used.add(slug)
        anchors[section.id] = slug
        if heading:
            normalized = _slug(heading)
            targets[normalized] = slug
            for prefix in ("our-", "the-"):
                if normalized.startswith(prefix):
                    targets[normalized[len(prefix):]] = slug

    link_targets: dict[str, str] = {}
    assigned: set[str] = set()
    for node in tree.walk():
        if node.type not in {"link", "button"} or not node.text:
            continue
        label = _slug(node.text)
        if page_links and label in page_links:
            link_targets[node.id] = PAGE_LINK + page_links[label]
            continue
        if label in {"home", "top"}:
            link_targets[node.id] = "top"
            continue
        match = targets.get(label)
        if match is None:
            match = next(
                (target for key, target in targets.items() if key and (key in label or label in key)),
                None,
            )
        if match is None:
            match = next((anchors[section.id] for section in sections if anchors[section.id] not in assigned), None)
        if match:
            link_targets[node.id] = match
            assigned.add(match)
    return anchors, link_targets


def _render(node: LayoutNode, parent_layout: str, anchors: dict[str, str], link_targets: dict[str, str],
            logo_image: str | None, project_id: str | None, in_form: bool = False,
            field_names: dict[str, int] | None = None) -> str:
    t = node.type
    if t == "widget":
        return _widget_frame(node, parent_layout, project_id)
    if node.html and t != "page":
        return f"<div{_attrs(node, 'custom', parent_layout)}>{render_custom(node.html, _scope(node))}</div>"
    kids_layout = node.layout or ("row" if t == "navbar" else "column")
    children = _with_form_labels(node) if t == "form" else node.children
    surface = fixed_background_level({**node.css, **({"background": node.style["bg"]} if "bg" in node.style else {})})
    token = surface_var.set(surface) if surface is not None else None
    form_context = in_form or t == "form"
    child_fields = {} if t == "form" else field_names
    inner = "".join(_render(c, kids_layout, anchors, link_targets, logo_image, project_id,
                            form_context, child_fields) for c in children)
    if token is not None:
        surface_var.reset(token)
    box = "row" if kids_layout == "row" else "col"

    if t == "navbar":
        return f"<nav{_attrs(node, 'navbar', parent_layout)}>{inner}</nav>"
    if t == "sidebar":
        return f"<aside{_attrs(node, 'sidebar', parent_layout)}>{inner}</aside>"
    if t == "html":
        return f"<div{_attrs(node, 'custom', parent_layout)}></div>"
    if t == "list":
        items = "".join(f"<li>{escape(i)}</li>" for i in _list_items(node.text))
        return f"<ul{_attrs(node, 'list', parent_layout)}>{items}</ul>"
    if t == "quote":
        text = escape(node.text or "A short testimonial from a happy customer.")
        return f"<blockquote{_attrs(node, 'quote', parent_layout)}><p>{text}</p></blockquote>"
    if t == "video":
        if video := youtube_id(node.text):
            return _embed_frame(node, "media embed", f"https://www.youtube-nocookie.com/embed/{video}", "Video",
                                parent_layout)
        return f"<div{_attrs(node, 'media video', parent_layout)}>{VIDEO_SVG}</div>"
    if t == "map":
        if place := map_query(node.text):
            return _embed_frame(node, "media embed", f"https://maps.google.com/maps?q={quote_plus(place)}&output=embed",
                                f"Map: {place}", parent_layout)
        return f"<div{_attrs(node, 'media map', parent_layout)}>{MAP_SVG}</div>"
    if t == "footer":
        return f"<footer{_attrs(node, f'footer {box}', parent_layout)}>{inner}</footer>"
    if t == "section":
        anchor = f' id="{escape(anchors[node.id], quote=True)}"' if node.id in anchors else ""
        return f"<section{anchor}{_attrs(node, f'section {box}', parent_layout)}>{inner}</section>"
    if t == "card":
        return f"<div{_attrs(node, f'card {box}', parent_layout)}>{inner}</div>"
    if t == "form":
        table = node.props.get("table")
        if project_id and isinstance(table, str) and TABLE_NAME_RE.fullmatch(table):
            action = f"/api/public/records/{escape(project_id, quote=True)}/{table}"
        else:
            action = f"/api/public/orders/{escape(project_id, quote=True)}" if project_id else "#"
        return f'<form{_attrs(node, f"form {box}", parent_layout)} action="{action}" method="post">{inner}</form>'
    if t == "group":
        return f"<div{_attrs(node, f'group {box}', parent_layout)}>{inner}</div>"
    if t == "heading":
        level = min(max(int(node.props.get("level", 2)), 1), 4)
        return f"<h{level}{_attrs(node, 'heading', parent_layout)}>{_content(node)}</h{level}>"
    if t == "paragraph":
        return f"<p{_attrs(node, 'paragraph', parent_layout)}>{_content(node)}</p>"
    if t == "button":
        if in_form:
            return f'<button type="submit"{_attrs(node, "btn", parent_layout)}>{_content(node)}</button>'
        href, current = _href(link_targets.get(node.id))
        return f'<a href="{href}"{current}{_attrs(node, "btn", parent_layout)}>{_content(node)}</a>'
    if t == "link":
        href, current = _href(link_targets.get(node.id))
        return f'<a href="{href}"{current}{_attrs(node, "link", parent_layout)}>{_content(node)}</a>'
    if t == "logo":
        mark = (f'<img class="logo-image" src="{escape(logo_image, quote=True)}" alt="">'
                if logo_image else '<span class="logo-mark"></span>')
        label = f"<span>{_text(node)}</span>"
        home = "./" if current_page_var.get() is not None else "#"
        return f'<a href="{home}"{_attrs(node, "logo", parent_layout)}>{mark}{label}</a>'
    if t == "image":
        cls = "img round" if node.props.get("round") else "img"
        alt = f' role="img" aria-label="{escape(node.text)}"' if node.text else ""
        return f"<div{_attrs(node, cls, parent_layout)}{alt}>{IMAGE_SVG}</div>"
    if t == "input":
        if field_names is None:
            field_names = {}
        label = node.text or "Your answer"
        base_name = _slug(str(node.props.get("name") or label)) or "field"
        field_names[base_name] = field_names.get(base_name, 0) + 1
        name = base_name if field_names[base_name] == 1 else f"{base_name}-{field_names[base_name]}"
        input_type = node.props.get("input_type")
        if input_type not in {"text", "email", "tel", "number", "checkbox", "date", "time"}:
            input_type = "checkbox" if node.props.get("checkbox") else "text"
        required = " required" if node.props.get("required") else ""
        if node.props.get("checkbox"):
            return (f'<label{_attrs(node, "check", parent_layout)}><input type="checkbox" '
                    f'name="{escape(name, quote=True)}" value="Yes"> {escape(label)}</label>')
        min_value = ' min="0"' if input_type == "number" else ""
        return (f'<input type="{input_type}" name="{escape(name, quote=True)}"{required}{min_value}'
                f'{_attrs(node, "input", parent_layout)} placeholder="{_text(node)}">')
    if t == "divider":
        return f"<hr{_attrs(node, 'divider', parent_layout)}>"
    if t == "placeholder":
        return f"<div{_attrs(node, 'placeholder', parent_layout)}>sketch</div>"
    if t == "page":
        return inner
    return ""


def _page_css(page: PageStyle) -> str:
    if not page.css:
        return ""
    sheet = scope_stylesheet(page.css, ":root")
    return f"<style>{sheet}</style>" if sheet else ""


def render_html(tree: LayoutNode, theme_id: str | None = None, page: PageStyle | None = None,
                project_id: str | None = None, current: str | None = None) -> str:
    page = page or PageStyle()
    theme = get_theme(theme_id)
    pairs = adapt_palette(_var_pairs(theme, page), page.bg, page.color, page.accent)
    token = palette_var.set(pairs)
    try:
        return _render_document(tree, page, pairs, project_id, current)
    finally:
        palette_var.reset(token)


def _page_language(tree: LayoutNode, page: PageStyle) -> tuple[str, str]:
    parts = [page.title or ""]
    for node in tree.walk():
        parts.append(node.text or "")
        if node.html:
            parts.append(TAG_OR_STYLE_RE.sub(" ", node.html))
    text = " ".join(parts)
    arabic = sum("\u0600" <= ch <= "\u06ff" for ch in text)
    latin = sum(ch.isascii() and ch.isalpha() for ch in text)
    return ("ar", "rtl") if arabic > latin else ("en", "ltr")


def _short(text: str, limit: int = 160) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(" ,.;:-") + "..."


def _page_description(tree: LayoutNode, page: PageStyle) -> str:
    if page.description:
        return _short(page.description)
    for node in tree.walk():
        if node.type in {"paragraph", "quote"} and node.text and len(node.text.split()) >= 5:
            return _short(node.text)
    for node in tree.walk():
        if node.html:
            text = " ".join(TAG_OR_STYLE_RE.sub(" ", node.html).split())
            if len(text.split()) >= 5:
                return _short(text)
    return ""


def _page_image(tree: LayoutNode) -> str | None:
    for node in tree.walk():
        match = PAGE_IMAGE_RE.search(node.html or "")
        if match:
            return match.group(1)
    return None


def _head_meta(tree: LayoutNode, page: PageStyle, pairs: dict[str, str], title: str) -> str:
    description = escape(_page_description(tree, page), quote=True)
    image = _page_image(tree)
    tags = [
        f'<meta name="description" content="{description}">' if description else "",
        '<meta property="og:type" content="website">',
        f'<meta property="og:title" content="{title}">',
        f'<meta property="og:description" content="{description}">' if description else "",
        f'<meta property="og:image" content="{escape(image, quote=True)}">' if image else "",
        f'<meta name="twitter:card" content="{"summary_large_image" if image else "summary"}">',
        f'<meta name="theme-color" content="{escape(pairs.get("--accent", ""), quote=True)}">',
        f'<link rel="icon" href="{escape(page.logo_image, quote=True)}">' if page.logo_image else "",
    ]
    return "".join(tags)


def _split_pages(tree: LayoutNode, page: PageStyle, current: str | None
                 ) -> tuple[LayoutNode, str, dict[str, str] | None, dict[str, str], dict[str, str]]:
    pages = site_pages.active(page)
    if not pages:
        anchors, link_targets = _section_anchors(tree)
        return tree, "", None, anchors, link_targets
    slug = site_pages.current_slug(page, current)
    page_links = {_slug(p.name): site_pages.page_href(p.slug) for p in pages}
    for text in {n.text for n in tree.walk() if n.type in {"link", "button"} and n.text}:
        linked = site_pages.page_for_link(page, text)
        if linked is not None:
            page_links[_slug(text)] = site_pages.page_href(linked.slug)
    anchors, link_targets = _section_anchors(tree, page_links)
    owner = site_pages.assignment(tree, page)
    anchor_page: dict[str, str] = {}
    for child in tree.children:
        for node in child.walk() if child.id in owner else ():
            if node.id in anchors:
                anchor_page[anchors[node.id]] = owner[child.id]
    for node_id, target in list(link_targets.items()):
        other = anchor_page.get(target)
        if other is not None and other != slug:
            link_targets[node_id] = f"{PAGE_LINK}{site_pages.page_href(other)}#{target}"
    name = next(p.name for p in pages if p.slug == slug)
    description = next(p.description for p in pages if p.slug == slug)
    this_page = {"name": name, "slug": slug, "description": description}
    return site_pages.page_tree(tree, page, slug), site_pages.page_href(slug), this_page, anchors, link_targets


def _render_document(tree: LayoutNode, page: PageStyle, pairs: dict[str, str],
                     project_id: str | None = None, current: str | None = None) -> str:
    tree, here, this_page, anchors, link_targets = _split_pages(tree, page, current)
    token = current_page_var.set(here if this_page else None)
    try:
        return _render_page(tree, page, pairs, project_id, anchors, link_targets, this_page)
    finally:
        current_page_var.reset(token)


def _render_page(tree: LayoutNode, page: PageStyle, pairs: dict[str, str], project_id: str | None,
                 anchors: dict[str, str], link_targets: dict[str, str], this_page: dict[str, str] | None) -> str:
    title = escape(page.title or "My site")
    if this_page and this_page["slug"]:
        title = escape(f"{this_page['name']} | {page.title or 'My site'}")
        page = page.model_copy(update={"description": this_page["description"]})
    render = lambda node, layout: _render(node, layout, anchors, link_targets, page.logo_image, project_id)
    sidebars = [c for c in tree.children if c.type == "sidebar"]
    if sidebars:
        main = tree.model_copy(update={"children": [c for c in tree.children if c.type != "sidebar"]})
        side = "".join(render(c, "column") for c in sidebars)
        body = f'<div class="with-sidebar">{side}<main id="top" class="page">{render(main, "column")}</main></div>'
    elif tree.children:
        body = f'<main id="top" class="page">{render(tree, "column")}</main>'
    else:
        body = ('<div class="empty"><h2>Describe your website in the chat below</h2>'
                "<p>For example: a website for a small bakery with a menu, prices, "
                "customer reviews and a contact form, warm colors.</p></div>")
    lang, direction = _page_language(tree, page)
    return (
        f"<!doctype html><html lang=\"{lang}\" dir=\"{direction}\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>{title}</title>{_head_meta(tree, page, pairs, title)}<style>{_css_vars(pairs)}{BASE_CSS}</style>"
        f"{_page_css(page)}</head>"
        f"<body>{body}</body></html>"
    )
