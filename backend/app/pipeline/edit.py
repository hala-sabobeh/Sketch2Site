from __future__ import annotations

import json
import logging
import uuid
from datetime import date
from dataclasses import dataclass, field
from typing import Any

from app.llm.client import LLMClient, LLMError
from app.llm.prompts import CHAT_SYSTEM, outline, page_summary
from app.pipeline.themes import THEMES
from app.pipeline.custom_html import MAX_HTML
from app.pipeline.safe_css import clean_declarations
from app.schemas import (CONTAINER_TYPES, NODE_TYPES, Addition, LayoutNode, NodePatch, Overlay,
                         PageStyle, clean_style)

log = logging.getLogger("sketch2site.chat")

MAX_ADDED_NODES = 60
MAX_DEPTH = 5


@dataclass
class ChatResult:
    reply: str
    is_question: bool = False
    edits: list[dict] = field(default_factory=list)
    model: str = ""


@dataclass
class ApplyResult:
    applied: int = 0
    skipped: int = 0
    theme_id: str | None = None


def build_messages(tree: LayoutNode, page: PageStyle, theme_id: str, history: list[dict],
                   message: str) -> list[dict]:
    msgs: list[dict] = [{"role": "system", "content": CHAT_SYSTEM}]
    for m in history[-10:]:
        msgs.append({"role": "assistant" if m["role"] == "assistant" else "user", "content": m["text"]})
    msgs.append({
        "role": "user",
        "content": f"Current year: {date.today().year}\nCurrent page ({page_summary(page, theme_id)}):\n{outline(tree)}\n\nUser: {message}",
    })
    return msgs


async def run_chat(client: LLMClient, tree: LayoutNode, page: PageStyle, theme_id: str,
                   history: list[dict], message: str) -> ChatResult:
    messages = build_messages(tree, page, theme_id, history, message)
    try:
        raw, res = await client.complete_json("chat", messages, temperature=0.3, max_tokens=8000,
                                              use_cache=False)
    except LLMError as exc:
        if exc.code == "bad_json":
            return ChatResult(reply="The free model replied in the wrong format twice. Please try again; "
                                    "if it keeps happening, pin a different model in backend/app/config.py.")
        raise
    reply = raw.get("reply") if isinstance(raw.get("reply"), str) else ""
    edits = raw.get("edits") if isinstance(raw.get("edits"), list) else []
    return ChatResult(reply=reply.strip() or "Done.", is_question=bool(raw.get("is_question")),
                      edits=[e for e in edits if isinstance(e, dict)], model=res.model)


def _new_id() -> str:
    return f"u:{uuid.uuid4().hex[:8]}"


def _build_node(spec: Any, depth: int, budget: list[int]) -> LayoutNode | None:
    if not isinstance(spec, dict) or depth > MAX_DEPTH or budget[0] <= 0:
        return None
    node_type = spec.get("type")
    if node_type not in NODE_TYPES or node_type in {"page", "placeholder"}:
        return None
    budget[0] -= 1
    text = spec.get("text")
    layout = spec.get("layout") if spec.get("layout") in {"row", "column"} else None
    html = spec.get("html")
    node = LayoutNode(id=_new_id(), type=node_type, layout=layout,
                      text=text.strip()[:2000] if isinstance(text, str) and text.strip() else None,
                      style=clean_style(spec.get("style") if isinstance(spec.get("style"), dict) else {}),
                      css=clean_declarations(spec.get("css")) if spec.get("css") else {},
                      html=html[:MAX_HTML] if isinstance(html, str) and html.strip() else None)
    if node_type == "html" and not node.html:
        return None
    if node_type == "heading":
        level = spec.get("level")
        node.props["level"] = level if isinstance(level, int) and 1 <= level <= 4 else (1 if depth == 1 else 2)
    if node_type in {"section", "card", "form"}:
        node.props["min_h"] = 0
    if node_type == "image":
        node.props["min_h"] = 220
    if node_type in CONTAINER_TYPES:
        for child in spec.get("children") or []:
            built = _build_node(child, depth + 1, budget)
            if built is not None:
                node.children.append(built)
    return node


def apply_edits(edits: list[dict], user: Overlay, tree: LayoutNode) -> ApplyResult:
    result = ApplyResult()
    ids = {n.id for n in tree.walk()}
    budget = [MAX_ADDED_NODES]

    def patch_for(node_id: str) -> NodePatch:
        return user.nodes.setdefault(node_id, NodePatch())

    for op in edits:
        kind = op.get("op")
        target = op.get("target")
        ok = False
        try:
            if kind == "style" and target == "page":
                style = op.get("style") or {}
                incoming = PageStyle(**{k: style.get(k) for k in ("accent", "bg", "color", "font")})
                for key, value in incoming.model_dump().items():
                    if value is not None:
                        setattr(user.page, key, value)
                        ok = True
            elif kind == "reset":
                user.nodes.clear()
                user.additions.clear()
                user.page = PageStyle()
                ids = {n.id for n in tree.walk() if not n.id.startswith("u:")}
                ok = True
            elif kind == "css" and target == "page":
                sheet = op.get("css")
                if isinstance(sheet, str) and sheet.strip():
                    user.page.css = ((user.page.css or "") + "\n" + sheet)[-20_000:]
                    ok = True
            elif kind == "css" and target in ids:
                decls = clean_declarations(op.get("css"))
                if decls:
                    p = patch_for(target)
                    p.css = {**p.css, **decls}
                    ok = True
            elif kind == "html" and target in ids and target != "page" and isinstance(op.get("html"), str):
                patch_for(target).html = op["html"][:MAX_HTML]
                ok = True
            elif kind == "style" and target in ids:
                style = clean_style(op.get("style") if isinstance(op.get("style"), dict) else {})
                if style:
                    p = patch_for(target)
                    p.style = {**p.style, **style}
                    ok = True
            elif kind == "text" and target in ids and isinstance(op.get("text"), str):
                patch_for(target).text = op["text"].strip()[:2000]
                ok = True
            elif kind == "retype" and target in ids and op.get("type") in NODE_TYPES - {"page", "placeholder", "html"}:
                patch_for(target).type = op["type"]
                ok = True
            elif kind == "remove" and target in ids and target != "page":
                before = len(user.additions)
                user.additions = [a for a in user.additions if a.node.id != target]
                if len(user.additions) == before:
                    patch_for(target).hidden = True
                ok = True
            elif kind == "add":
                node = _build_node(op.get("node"), 1, budget)
                if node is not None:
                    after = op.get("after") if op.get("after") in ids else None
                    inside = op.get("inside") if op.get("inside") in ids else None
                    position = "top" if op.get("position") == "top" else "bottom"
                    user.additions.append(Addition(node=node, position=position, after=after, inside=inside))
                    ids.update(n.id for n in node.walk())
                    ok = True
            elif kind == "title" and isinstance(op.get("text"), str):
                user.page.title = PageStyle(title=op["text"]).title
                ok = True
            elif kind == "theme" and op.get("theme_id") in THEMES:
                result.theme_id = op["theme_id"]
                ok = True
        except Exception as exc:  # noqa: BLE001
            log.warning("skipping edit %s: %s", op, exc)
            ok = False
        if ok:
            result.applied += 1
        else:
            result.skipped += 1

    user.nodes = {k: v for k, v in user.nodes.items() if not v.is_empty()}
    return result


class EditStream:
    def __init__(self) -> None:
        self.pos = -1
        self.done = False

    def feed(self, text: str) -> list[dict]:
        if self.done:
            return []
        if self.pos < 0:
            key = text.find('"edits"')
            if key < 0:
                return []
            bracket = text.find("[", key)
            if bracket < 0:
                return []
            self.pos = bracket + 1
        found: list[dict] = []
        i = self.pos
        n = len(text)
        while i < n:
            ch = text[i]
            if ch in " \t\r\n,":
                i += 1
                continue
            if ch == "]":
                self.done = True
                self.pos = i + 1
                break
            if ch != "{":
                i += 1
                continue
            end = _object_end(text, i)
            if end < 0:
                break
            try:
                obj = json.loads(text[i:end])
                if isinstance(obj, dict):
                    found.append(obj)
            except ValueError:
                pass
            i = end
        self.pos = i
        return found


def _object_end(text: str, start: int) -> int:
    depth, in_str, esc = 0, False, False
    for j in range(start, len(text)):
        ch = text[j]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return j + 1
    return -1
