from __future__ import annotations

import re

from app.schemas import is_sensitive_field

_BLOCKED_CODE = re.compile(
    r"\bfetch\s*\(|\bXMLHttpRequest\b|\bWebSocket\b|\bEventSource\b|\bsendBeacon\b|\bimportScripts\b"
    r"|\bRTCPeerConnection\b|\bnew\s+(Image|Worker|SharedWorker|Function)\b|\beval\s*\(|\bFunction\s*\(|\bimport\s*\("
    r"|\blocation\s*(=(?!=)|\.\s*(href|assign|replace)\b|\[)|\b(top|parent|opener)\s*\.\s*location\b|\bwindow\s*\.\s*open\b"
    r"|<\s*(iframe|link|meta|base|object|embed)\b"
    r"|<\s*(img|source|video|audio)\b[^>]*\bsrc\s*=\s*[\"'`]?\s*(https?:)?//",
    re.IGNORECASE,
)
_PASSWORD_INPUT = re.compile(r"type\s*=\s*[\"'`]?\s*password", re.IGNORECASE)
_FIELD_LABEL = re.compile(r"\b(?:name|placeholder|id|aria-label)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|`([^`]*)`|([^\s>]+))",
                          re.IGNORECASE)


def widget_code_allowed(code: str) -> bool:
    if _BLOCKED_CODE.search(code) or _PASSWORD_INPUT.search(code):
        return False
    for match in _FIELD_LABEL.finditer(code):
        label = next((group for group in match.groups() if group), "")
        if is_sensitive_field(label):
            return False
    return True
