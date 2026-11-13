from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.llm.client import LLMClient, LLMError
from app.pipeline.edit import _build_node, strip_invented_images
from app.llm.prompts import ENRICH_SYSTEM, outline
from app.schemas import CONTAINER_TYPES, NODE_TYPES, Addition, LayoutNode, NodePatch

log = logging.getLogger("sketch2site.ai")

MAX_DRAWING_ADDITIONS = 8
MAX_DRAWING_NODES = 40


@dataclass
class EnrichResult:
    patches: dict[str, NodePatch] = field(default_factory=dict)
    additions: list[Addition] = field(default_factory=list)
    title: str | None = None
    model: str = ""


def _history_text(history: list[dict]) -> str:
    if not history:
        return "(no conversation yet)"
    return "\n".join(f"{m['role']}: {m['text']}" for m in history[-8:])


def build_messages(tree: LayoutNode, focus: set[str], history: list[dict],
                   png_b64: str | None) -> list[dict]:
    text = (
        f"Layout tree:\n{outline(tree, focus)}\n\n"
        f"Conversation:\n{_history_text(history)}\n\n"
        "Return the JSON patch for the FOCUS nodes."
    )
    content: list[dict] = [{"type": "text", "text": text}]
    if png_b64:
        content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{png_b64}"}})
    return [{"role": "system", "content": ENRICH_SYSTEM}, {"role": "user", "content": content}]


def validate_additions(raw: dict, tree: LayoutNode, focus: set[str], known_text: str) -> list[Addition]:
    additions: list[Addition] = []
    entries = raw.get("add")
    if not isinstance(entries, list):
        return additions
    index = {n.id: n for n in tree.walk()}
    budget = [MAX_DRAWING_NODES]
    for entry in entries[:MAX_DRAWING_ADDITIONS]:
        if not isinstance(entry, dict):
            continue
        inside = entry.get("inside")
        parent = index.get(inside)
        if parent is None or inside not in focus or parent.type not in CONTAINER_TYPES or parent.type == "page":
            continue
        cleaned, _ = strip_invented_images({"op": "add", "node": entry.get("node")}, known_text)
        node = _build_node(cleaned.get("node"), 2, budget)
        if node is not None:
            additions.append(Addition(node=node, position="bottom", inside=inside))
    return additions


def validate_patches(raw: dict, tree: LayoutNode, focus: set[str]) -> EnrichResult:
    result = EnrichResult()
    title = raw.get("title")
    if isinstance(title, str) and title.strip():
        result.title = title.strip()[:80]

    nodes = raw.get("nodes")
    if not isinstance(nodes, dict):
        return result
    index = {n.id: n for n in tree.walk()}
    for node_id, patch in nodes.items():
        node = index.get(node_id)
        if node is None or node_id not in focus or not isinstance(patch, dict) or node.type == "page":
            continue
        new_type = patch.get("type")
        if (new_type not in NODE_TYPES or new_type in {"page", "placeholder", "html", "widget", "group"}
                or new_type == node.type):
            new_type = None
        elif (new_type in CONTAINER_TYPES) != (node.type in CONTAINER_TYPES) and node.children:
            new_type = None
        text = patch.get("text")
        text = text.strip()[:300] if isinstance(text, str) and text.strip() else None
        if node.type in CONTAINER_TYPES:
            text = None
        if node.type in {"map", "video"} and node.text:
            new_type, text = None, None
        if node.text and text and text != node.text:
            if abs(len(text) - len(node.text)) > max(3, len(node.text) // 4):
                text = None
        try:
            p = NodePatch(type=new_type, text=text, style=patch.get("style") or {})
        except Exception:  # noqa: BLE001
            continue
        if not p.is_empty():
            result.patches[node_id] = p
    return result


async def enrich(client: LLMClient, tree: LayoutNode, focus: set[str], history: list[dict],
                 png_b64: str | None) -> EnrichResult:
    if not focus:
        return EnrichResult()
    messages = build_messages(tree, focus, history, png_b64)
    try:
        raw, res = await client.complete_json("vision", messages, temperature=0.2, max_tokens=8000)
    except LLMError as exc:
        if exc.code == "bad_json":
            log.warning("enrich: invalid JSON, keeping instant tree")
            return EnrichResult()
        raise
    out = validate_patches(raw, tree, focus)
    out.additions = validate_additions(raw, tree, focus, " ".join(m["text"] for m in history))
    out.model = res.model
    return out
