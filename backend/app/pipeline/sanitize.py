from __future__ import annotations

import html as html_lib
import re

_SCRIPT = re.compile(r"<\s*script\b[^>]*>.*?<\s*/\s*script\s*>", re.IGNORECASE | re.DOTALL)
_SCRIPT_OPEN = re.compile(r"<\s*/?\s*script\b[^>]*>", re.IGNORECASE)
_DANGEROUS_TAGS = re.compile(r"<\s*/?\s*(iframe|object|embed|base|meta\s+http-equiv)\b[^>]*>", re.IGNORECASE)
_TAG = re.compile(r"""<[a-zA-Z][^\s>/]*(?:"[^"]*"|'[^']*'|[^'">])*>""")
_TAG_NAME = re.compile(r"<[a-zA-Z][^\s>/]*")
_ATTR = re.compile(r"""([^\s=/>"']+)(\s*=\s*("[^"]*"|'[^']*'|[^\s>]+))?""")
_URL_ATTRS = {"href", "src", "action", "formaction"}

_WIDGET_FRAME = re.compile(
    r'<iframe sandbox="allow-scripts allow-forms" src="/api/public/widget/[\w-]+#[\w-]+"'
    r'(?: (?!on)[a-z-]+="[^"<>]*")*></iframe>'
)
_EMBED_FRAME = re.compile(
    r'<iframe sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-presentation" '
    r'src="https://(?:www\.youtube-nocookie\.com/embed/[\w-]{11}|maps\.google\.com/maps\?q=[\w%+.~-]*&amp;output=embed)" '
    r'title="[^"<>]*" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen'
    r'(?: (?!on)[a-z-]+(?:="[^"<>]*")?)*></iframe>'
)


def sanitize_html(html: str) -> str:
    frames: list[str] = []

    def stash(match: re.Match) -> str:
        frames.append(match.group(0))
        return f"\x00widget{len(frames) - 1}\x00"

    html = _WIDGET_FRAME.sub(stash, html)
    html = _EMBED_FRAME.sub(stash, html)
    html = _strip_active_content(html)
    for index, frame in enumerate(frames):
        html = html.replace(f"\x00widget{index}\x00", frame)
    return html


def _is_script_url(raw: str) -> bool:
    value = html_lib.unescape(raw.strip("\"'"))
    return re.sub(r"[\s\x00-\x1f]", "", value).lower().startswith("javascript:")


def _clean_attr(match: re.Match) -> str:
    name = match.group(1).lower()
    if name.startswith("on"):
        return ""
    if name in _URL_ATTRS and match.group(3) and _is_script_url(match.group(3)):
        return f'{match.group(1)}="#"'
    return match.group(0)


def _clean_tag(match: re.Match) -> str:
    tag = match.group(0)
    name = _TAG_NAME.match(tag).group(0)
    return name + _ATTR.sub(_clean_attr, tag[len(name):])


def _strip_active_content(html: str) -> str:
    html = _SCRIPT.sub("", html)
    html = _SCRIPT_OPEN.sub("", html)
    html = _DANGEROUS_TAGS.sub("", html)
    return _TAG.sub(_clean_tag, html)
