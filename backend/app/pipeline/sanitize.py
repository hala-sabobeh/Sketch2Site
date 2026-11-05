from __future__ import annotations

import re

_SCRIPT = re.compile(r"<\s*script\b[^>]*>.*?<\s*/\s*script\s*>", re.IGNORECASE | re.DOTALL)
_SCRIPT_OPEN = re.compile(r"<\s*/?\s*script\b[^>]*>", re.IGNORECASE)
_DANGEROUS_TAGS = re.compile(r"<\s*/?\s*(iframe|object|embed|base|meta\s+http-equiv)\b[^>]*>", re.IGNORECASE)
_EVENT_ATTR = re.compile(r"\s+on[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE)
_JS_URL = re.compile(r"(href|src|action)\s*=\s*([\"']?)\s*javascript:[^\"'>\s]*\2", re.IGNORECASE)


def sanitize_html(html: str) -> str:
    html = _SCRIPT.sub("", html)
    html = _SCRIPT_OPEN.sub("", html)
    html = _DANGEROUS_TAGS.sub("", html)
    html = _EVENT_ATTR.sub("", html)
    html = _JS_URL.sub(r'\1="#"', html)
    return html
