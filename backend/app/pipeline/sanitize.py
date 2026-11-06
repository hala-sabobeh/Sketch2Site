from __future__ import annotations

import re

_SCRIPT = re.compile(r"<\s*script\b[^>]*>.*?<\s*/\s*script\s*>", re.IGNORECASE | re.DOTALL)
_SCRIPT_OPEN = re.compile(r"<\s*/?\s*script\b[^>]*>", re.IGNORECASE)
_DANGEROUS_TAGS = re.compile(r"<\s*/?\s*(iframe|object|embed|base|meta\s+http-equiv)\b[^>]*>", re.IGNORECASE)
_EVENT_ATTR = re.compile(r"\s+on[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE)
_JS_URL = re.compile(r"(href|src|action)\s*=\s*([\"']?)\s*javascript:[^\"'>\s]*\2", re.IGNORECASE)


_WIDGET_FRAME = re.compile(
    r'<iframe sandbox="allow-scripts allow-forms" src="/api/public/widget/[\w-]+#[\w-]+"'
    r'(?: (?!on)[a-z-]+="[^"<>]*")*></iframe>'
)


def sanitize_html(html: str) -> str:
    frames: list[str] = []

    def stash(match: re.Match) -> str:
        frames.append(match.group(0))
        return f"\x00widget{len(frames) - 1}\x00"

    html = _WIDGET_FRAME.sub(stash, html)
    html = _strip_active_content(html)
    for index, frame in enumerate(frames):
        html = html.replace(f"\x00widget{index}\x00", frame)
    return html


def _strip_active_content(html: str) -> str:
    html = _SCRIPT.sub("", html)
    html = _SCRIPT_OPEN.sub("", html)
    html = _DANGEROUS_TAGS.sub("", html)
    html = _EVENT_ATTR.sub("", html)
    html = _JS_URL.sub(r'\1="#"', html)
    return html
