from __future__ import annotations

import asyncio
import logging
import time

from app.config import settings
from app.llm.client import LLMError, StreamInfo, llm, parse_json
from app.pipeline import ai_enrich, edit
from app.pipeline.tree_diff import changed_sections, diff_trees
from app.realtime.session import ProjectSession

log = logging.getLogger("sketch2site.ai")


def _focus_ids(session: ProjectSession) -> set[str]:
    tree = session.instant
    d = diff_trees(session.last_ai_tree, tree)
    sections = changed_sections(tree, d)
    focus: set[str] = set()
    for top in tree.children:
        if top.id in sections:
            focus.update(n.id for n in top.walk())
    return focus


async def schedule_ai(session: ProjectSession) -> None:
    session.cancel_ai()
    if not settings.ai_available:
        await session.broadcast({"type": "ai.status", "state": "disabled", "seq": session.seq})
        return
    focus = _focus_ids(session)
    if not focus:
        await session.broadcast({"type": "ai.status", "state": "done", "seq": session.seq})
        return
    session.ai_task = asyncio.create_task(_run_enrich(session, session.seq, focus))


async def _run_enrich(session: ProjectSession, seq: int, focus: set[str]) -> None:
    tree = session.instant
    history = await asyncio.to_thread(session.history, 8)
    await session.broadcast({"type": "ai.status", "state": "polishing", "seq": seq})
    try:
        result = await ai_enrich.enrich(llm, tree, focus, history, session.png)
    except asyncio.CancelledError:
        await session.broadcast({"type": "ai.status", "state": "cancelled", "seq": seq})
        raise
    except LLMError as exc:
        log.warning("AI pass failed: %s", exc)
        await session.broadcast({"type": "ai.status", "state": "error", "seq": seq, "message": _friendly(exc)})
        return

    async with session.lock:
        if session.seq != seq:
            await session.broadcast({"type": "ai.status", "state": "cancelled", "seq": seq})
            return
        existing = {n.id for n in session.instant.walk()}
        for node_id, patch in result.patches.items():
            if node_id in existing:
                session.ai_overlay.nodes[node_id] = patch
        if result.title and not session.ai_overlay.page.title:
            session.ai_overlay.page.title = result.title
        session.last_ai_tree = tree
        await asyncio.to_thread(session.persist)
        await session.broadcast(session.preview_payload("preview.ai"))
    await session.broadcast({"type": "ai.status", "state": "done", "seq": seq, "model": result.model,
                             "changed": len(result.patches)})


def start_chat(session: ProjectSession, text: str) -> None:
    task = asyncio.create_task(_run_chat(session, text))
    session.chat_tasks.add(task)
    task.add_done_callback(session.chat_tasks.discard)


async def _run_chat(session: ProjectSession, text: str) -> None:
    history = await asyncio.to_thread(session.history, 10)
    await asyncio.to_thread(session.add_message, "user", text)
    if not settings.ai_available:
        reply = "AI is off. Add your OPENROUTER_API_KEY to backend/.env and restart the server."
        await asyncio.to_thread(session.add_message, "assistant", reply)
        await session.broadcast({"type": "chat.reply", "text": reply, "is_question": False, "applied": 0})
        return

    await session.broadcast({"type": "ai.status", "state": "thinking", "seq": session.seq})
    tree, page = session.composed()
    messages = edit.build_messages(tree, page, session.theme_id, history, text)
    applied = 0
    received = 0

    last_shown = 0.0

    async def apply(ops: list[dict]) -> None:
        nonlocal applied, last_shown
        for op in ops:
            wait = settings.edit_pace_s - (time.monotonic() - last_shown)
            if wait > 0 and applied:
                await asyncio.sleep(wait)
            async with session.lock:
                current, _ = session.composed()
                outcome = edit.apply_edits([op], session.user_overlay, current)
                if outcome.theme_id:
                    session.apply_theme(outcome.theme_id)
                if outcome.applied:
                    applied += outcome.applied
                    await session.broadcast(session.preview_payload("preview.ai"))
                    last_shown = time.monotonic()

    info = StreamInfo()
    raw: dict | None = None
    stream_error: LLMError | None = None
    try:
        extractor = edit.EditStream()
        buffer = ""
        async for delta in llm.stream("chat", messages, info, max_tokens=12000, json_mode=False):
            buffer += delta
            ops = extractor.feed(buffer)
            if ops:
                received += len(ops)
                await apply(ops)
        try:
            raw = parse_json(info.text)
        except LLMError:
            raw = None
    except LLMError as exc:
        stream_error = exc
        log.warning("chat stream failed (%s), falling back", exc)

    reply: str
    is_question = False
    model = info.model
    if raw is None and received == 0:
        try:
            result = await edit.run_chat(llm, tree, page, session.theme_id, history, text)
        except LLMError as exc:
            reply = _friendly(exc if stream_error is None or exc.code != "ai_disabled" else stream_error)
            await asyncio.to_thread(session.add_message, "assistant", reply)
            await session.broadcast({"type": "chat.reply", "text": reply, "is_question": False, "applied": 0,
                                     "error": True})
            await session.broadcast({"type": "ai.status", "state": "error", "seq": session.seq, "message": reply})
            return
        if result.edits:
            received = len(result.edits)
            await apply(result.edits)
        reply, is_question, model = result.reply, result.is_question, result.model
    else:
        raw = raw or {}
        reply = raw.get("reply") if isinstance(raw.get("reply"), str) and raw.get("reply").strip() else ""
        is_question = bool(raw.get("is_question"))
        if raw.get("edits") and isinstance(raw["edits"], list) and len(raw["edits"]) > received:
            await apply([e for e in raw["edits"][received:] if isinstance(e, dict)])
        if not reply:
            reply = "Done." if not stream_error else "The connection dropped, but I applied what was finished."

    if applied:
        async with session.lock:
            await asyncio.to_thread(session.create_version, f"Chat: {text[:80]}")
        await session.broadcast({"type": "versions.changed"})
    elif received:
        reply += " (Note: that change could not be applied to the page. Try wording it differently.)"
    await asyncio.to_thread(session.add_message, "assistant", reply)
    await session.broadcast({"type": "chat.reply", "text": reply, "is_question": is_question, "applied": applied})
    await session.broadcast({"type": "ai.status", "state": "done", "seq": session.seq, "model": model})


def _friendly(exc: LLMError) -> str:
    return {
        "rate_limited": "The free model is rate limited right now. Try again in a minute.",
        "ai_disabled": "AI is off. Add your OPENROUTER_API_KEY to backend/.env.",
        "network": "Could not reach the AI provider. Check your internet connection.",
    }.get(exc.code, f"AI error: {str(exc)[:160]}")
