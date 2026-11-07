from __future__ import annotations

import re

from app.schemas import is_sensitive_field

_BLOCKED_SCRIPT = re.compile(
    r"\bfetch\s*\(|\bXMLHttpRequest\b|\bWebSocket\b|\bEventSource\b|\bsendBeacon\b|\bimportScripts\b"
    r"|\bRTCPeerConnection\b|\bnew\s+(Image|Worker|SharedWorker|Function)\b|\beval\s*\(|\bFunction\s*\(|\bimport\s*\("
    r"|\blocation\s*(=(?!=)|\.\s*(href|assign|replace)\b|\[)|\b(top|parent|opener)\s*\.\s*location\b|\bwindow\s*\.\s*open\b"
)
_BLOCKED_MARKUP = re.compile(
    r"<\s*(iframe|link|meta|base|object|embed)\b"
    r"|<\s*(img|source|video|audio)\b[^>]*\bsrc\s*=\s*[\"'`]?\s*(https?:)?//",
    re.IGNORECASE,
)
_PASSWORD_INPUT = re.compile(r"type\s*=\s*[\"'`]?\s*password", re.IGNORECASE)
_FIELD_TAG = re.compile(r"<\s*(?:input|select|textarea)\b[^>]*>", re.IGNORECASE)
_FIELD_LABEL = re.compile(r"\b(?:name|placeholder|id|aria-label)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|`([^`]*)`|([^\s>]+))",
                          re.IGNORECASE)


def widget_refusal(code: str) -> str | None:
    found = _BLOCKED_SCRIPT.search(code) or _BLOCKED_MARKUP.search(code) or _PASSWORD_INPUT.search(code)
    if found:
        return found.group(0)
    for tag in _FIELD_TAG.findall(code):
        for match in _FIELD_LABEL.finditer(tag):
            label = next((group for group in match.groups() if group), "")
            if is_sensitive_field(label):
                return label
    return None


def widget_code_allowed(code: str) -> bool:
    return widget_refusal(code) is None
