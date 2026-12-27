from __future__ import annotations

import asyncio
import json
import logging
import time

from app.api.images import image_data_url, image_file
from app.ml import photo_match
from app.config import settings
from app.limits import limiter
from app.pipeline import web_reader
from app.llm.client import LLMError, StreamInfo, is_free_model, llm, parse_json
from app.pipeline import ai_enrich, edit
from app import site_setup
from app.pipeline.tree_diff import changed_sections, diff_trees
from app.realtime.session import CHAT_LABEL, ProjectSession, manager

log = logging.getLogger("sketch2site.ai")
DRAFT_INTERVAL_S = 0.12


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
    except Exception:  # noqa: BLE001
        log.exception("AI pass crashed")
        await session.broadcast({"type": "ai.status", "state": "error", "seq": seq,
                                 "message": "The drawing could not be polished this time."})
        return

    async with session.lock:
        if session.seq != seq:
            await session.broadcast({"type": "ai.status", "state": "cancelled", "seq": seq})
            return
        existing = {n.id for n in session.instant.walk()}
        for node_id, patch in result.patches.items():
            if node_id in existing:
                session.ai_overlay.nodes[node_id] = patch
        session.ai_overlay.additions = [
            add for add in session.ai_overlay.additions
            if add.inside in existing and add.inside not in focus
        ] + result.additions
        if result.title and not session.ai_overlay.page.title:
            session.ai_overlay.page.title = result.title
        session.last_ai_tree = tree
        await asyncio.to_thread(session.persist)
        await session.broadcast(session.preview_payload("preview.ai"))
    await session.broadcast({"type": "ai.status", "state": "done", "seq": seq, "model": result.model,
                             "changed": len(result.patches) + len(result.additions)})


def start_chat(session: ProjectSession, text: str, images: list[str] | tuple[str, ...] = ()) -> None:
    task = asyncio.create_task(_guarded_chat(session, text, tuple(images)))
    session.chat_tasks.add(task)
    task.add_done_callback(session.chat_tasks.discard)
    task.add_done_callback(lambda _: manager.release_if_idle(session))


async def _guarded_chat(session: ProjectSession, text: str, images: tuple[str, ...] = ()) -> None:
    try:
        await asyncio.wait_for(_run_chat(session, text, images), settings.chat_timeout_s)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        timed_out = isinstance(exc, TimeoutError)
        if timed_out:
            log.warning("chat turn took longer than %ss and was stopped", settings.chat_timeout_s)
        else:
            log.exception("chat turn failed")
        session.dirty = True
        await asyncio.to_thread(session.persist)
        reply = edit.fallback_text("timed_out" if timed_out else "crashed", text)
        await asyncio.to_thread(session.add_message, "assistant", reply)
        await session.broadcast({"type": "chat.reply", "text": reply, "is_question": False, "applied": 0,
                                 "error": True})
        await session.broadcast({"type": "ai.status", "state": "error", "seq": session.seq, "message": reply})


async def _run_chat(session: ProjectSession, text: str, attached: tuple[str, ...] = ()) -> None:
    history = await asyncio.to_thread(session.history, edit.HISTORY_LIMIT)
    stored = edit.with_attachments(text, attached)
    await asyncio.to_thread(session.add_message, "user", stored)
    if not settings.ai_available:
        reply = "AI is off. Add your OPENROUTER_API_KEY to backend/.env and restart the server."
        await asyncio.to_thread(session.add_message, "assistant", reply)
        await session.broadcast({"type": "chat.reply", "text": reply, "is_question": False, "applied": 0})
        return

    await session.broadcast({"type": "ai.status", "state": "thinking", "seq": session.seq})
    tree, page = session.composed()
    images = [url for url in await asyncio.to_thread(lambda: [image_data_url(a) for a in attached]) if url]
    task_name = "chat_vision" if images else "chat"
    readings = await _read_links(session, text)
    context = web_reader.describe(readings)
    tables = await asyncio.to_thread(site_setup.tables_note, session.project_id)
    context = "\n\n".join(part for part in (tables, context) if part)
    arabic, latin = edit.letter_counts(" ".join(n.text or "" for n in tree.walk()))
    arabic_site = edit.speaks_arabic(text) or arabic > latin
    light = edit.is_plain_question(text, attached)
    log.info("answering with the %s prompt", "short" if light else "full")
    if light:
        messages = edit.ask_messages(tree, history, text, session.facts, tables)
    else:
        messages = edit.build_messages(tree, page, session.theme_id, history, text, images, attached, context,
                                       session.facts, session.undone)
    applied = 0
    received = 0
    skipped = 0
    widget_style_refused = 0
    undone = False
    photos_removed = 0
    lost_photos: dict[str, int] = {}
    problems: list[str] = []
    learned: dict[str, str] = {}
    known_text = " ".join([stored, edit.page_media(tree, page), *(m["text"] for m in history),
                           *(src for r in readings for src in r.images)])

    last_shown = 0.0

    streamed: set[str] = set()

    async def apply(ops: list[dict]) -> None:
        nonlocal applied, last_shown, skipped, widget_style_refused, undone, photos_removed
        for op in ops:
            streamed.add(json.dumps(op, sort_keys=True))
            op, removed = edit.strip_invented_images(op, known_text)
            photos_removed += removed
            if removed and op.get("op") == "html":
                continue
            if op.get("op") == "table":
                problem = await asyncio.to_thread(site_setup.table_from_chat, session.project_id, op, arabic_site)
                if problem:
                    skipped += 1
                    problems.append(problem)
                else:
                    applied += 1
                    await session.tables_changed()
                continue
            if op.get("op") == "facts":
                learned.update(edit.clean_facts(op.get("facts") if isinstance(op.get("facts"), dict) else op))
                continue
            if op.get("op") == "undo":
                async with session.lock:
                    version = await asyncio.to_thread(session.undo_last)
                if version:
                    undone = True
                    applied += 1
                    await session.broadcast({"type": "canvas.load", "doc": session.doc})
                    await session.broadcast(session.preview_payload("preview.update"))
                    await session.broadcast({"type": "versions.changed"})
                else:
                    skipped += 1
                continue
            wait = settings.edit_pace_s - (time.monotonic() - last_shown)
            if wait > 0 and applied:
                await asyncio.sleep(wait)
            async with session.lock:
                current, _ = session.composed()
                outcome = edit.apply_edits([op], session.user_overlay, current)
                if outcome.theme_id:
                    session.apply_theme(outcome.theme_id)
                skipped += outcome.skipped
                problems.extend(outcome.problems)
                if outcome.skipped:
                    for address in (a for a in attached if a in json.dumps(op)):
                        lost_photos[address] = lost_photos.get(address, 0) + 1
                widget_style_refused += outcome.widget_style_refused
                if outcome.applied:
                    applied += outcome.applied
                    await session.broadcast(session.preview_payload("preview.ai"))
                    last_shown = time.monotonic()

    before_turn = session.user_overlay.model_copy(deep=True)
    partial = None
    info = StreamInfo()
    raw: dict | None = None
    stream_error: LLMError | None = None
    try:
        extractor = edit.EditStream()
        buffer = ""
        shown_draft = ""
        last_draft_at = 0.0
        async for delta in llm.stream(task_name, messages, info, max_tokens=3000 if light else 12000, json_mode=False):
            buffer += delta
            draft = edit.partial_reply(buffer)
            if draft and draft != shown_draft and time.monotonic() - last_draft_at >= DRAFT_INTERVAL_S:
                shown_draft, last_draft_at = draft, time.monotonic()
                await session.broadcast({"type": "chat.delta", "text": draft})
            ops = extractor.feed(buffer)
            if ops and not light:
                received += len(ops)
                await apply(ops)
        try:
            raw = parse_json(info.text)
            if light and raw.get("needs_page"):
                log.info("question needs the full page, asking again with it")
                raw, info.text = None, ""
        except LLMError:
            raw = None
            answer = edit.complete_reply(info.text) if light and '"needs_page": true' not in info.text else None
            if answer:
                log.warning("repaired the short answer from %s instead of asking again", info.model)
                raw = {"reply": answer, "is_question": False, "edits": []}
    except LLMError as exc:
        stream_error = exc
        log.warning("chat stream failed (%s), falling back", exc)

    reply: str
    is_question = False
    suggestions: list[str] = []
    model = info.model
    if raw is None and not undone and info.text.rstrip().endswith("}"):
        salvaged = edit.salvage_edits(info.text)
        if salvaged and len(salvaged) >= received:
            late = [op for op in salvaged if json.dumps(op, sort_keys=True) not in streamed]
            log.warning("repaired the broken reply from %s: %s more edits", info.model, len(late))
            received += len(late)
            await apply(late)
            recovered, was_question = edit.recover_reply(info.text)
            raw = {"reply": recovered, "is_question": was_question, "edits": []}
    if raw is None and received and not undone:
        log.warning("reply from %s could not be parsed after %s edits, asking again", info.model, received)
        async with session.lock:
            partial = (session.user_overlay, applied, received)
            session.user_overlay = before_turn
            applied = received = 0
            problems.clear()
    if raw is None and received == 0:
        try:
            result = await edit.run_chat(llm, tree, page, session.theme_id, history, text, images, attached, context, session.facts, session.undone)
        except LLMError as exc:
            if partial is not None:
                result = edit.ChatResult(reply="")
            else:
                reply = _friendly(exc if stream_error is None or exc.code != "ai_disabled" else stream_error)
                await asyncio.to_thread(session.add_message, "assistant", reply)
                await session.broadcast({"type": "chat.reply", "text": reply, "is_question": False, "applied": 0,
                                         "error": True})
                await session.broadcast({"type": "ai.status", "state": "error", "seq": session.seq, "message": reply})
                return
        if result.edits:
            received = len(result.edits)
            await apply(result.edits)
        if partial is not None and applied < partial[1]:
            log.warning("second reply applied %s edits, fewer than the %s from the broken one; keeping those",
                        applied, partial[1])
            async with session.lock:
                session.user_overlay, applied, received = partial
            await session.broadcast(session.preview_payload("preview.ai"))
            result = edit.ChatResult(reply=edit.fallback_text("incomplete", text), model=result.model)
        reply, is_question, model = result.reply, result.is_question, result.model
        suggestions = result.suggestions
        learned.update(result.facts)
    else:
        if raw is None:
            recovered, was_question = edit.recover_reply(info.text)
            raw = {"reply": recovered, "is_question": was_question}
        reply = raw.get("reply") if isinstance(raw.get("reply"), str) and raw.get("reply").strip() else ""
        is_question = bool(raw.get("is_question"))
        suggestions = edit.clean_suggestions(raw.get("suggestions"))
        learned.update(edit.clean_facts(raw.get("facts")))
        if not light and raw.get("edits") and isinstance(raw["edits"], list) and len(raw["edits"]) > received:
            late = [e for e in raw["edits"][received:] if isinstance(e, dict)]
            received += len(late)
            await apply(late)
        if not reply:
            reply = edit.fallback_text("dropped" if stream_error else "done", text)

    if not received and not is_question and edit.claims_change(reply):
        log.warning("reply from %s claims a change but sent no edits, asking again", model)
        try:
            retry = await edit.run_chat(llm, tree, page, session.theme_id, history,
                                        f"{text}\n\n{edit.MISSING_EDITS_NOTE}", images, attached, context,
                                        session.facts, session.undone)
        except LLMError:
            retry = None
        if retry is not None and retry.edits:
            received = len(retry.edits)
            await apply(retry.edits)
            reply, suggestions, model = retry.reply, retry.suggestions, retry.model
        elif retry is not None and retry.reply and not edit.claims_change(retry.reply):
            reply, suggestions, is_question = retry.reply, retry.suggestions, retry.is_question
        else:
            reply, suggestions = edit.fallback_text("failed", text), []
    if problems and not undone and not is_question:
        failed = problems[:]
        log.warning("%s edits from %s did not apply, asking for a fix: %s", len(failed), model, failed)
        problems.clear()
        skipped -= len(failed)
        async with session.lock:
            current, current_page = session.composed()
        try:
            fix = await edit.run_chat(llm, current, current_page, session.theme_id, history,
                                      f"{text}\n\n{edit.fix_note(failed)}", images, attached, context, session.facts, session.undone)
        except LLMError:
            fix = None
        if fix is not None and fix.edits:
            received += len(fix.edits)
            await apply(fix.edits)
        else:
            skipped += len(failed)
    target = edit.translation_target(text)
    if target and applied and not undone and not is_question:
        async with session.lock:
            current, current_page = session.composed()
        leftovers = edit.untranslated(current, target)
        if leftovers:
            log.warning("%s parts are still not in %s, asking once more for them", len(leftovers), target)
            try:
                finish = await edit.run_chat(llm, current, current_page, session.theme_id, history,
                                             f"{text}\n\n{edit.translate_note(current, leftovers, target)}", images, attached,
                                             context, session.facts, session.undone)
            except LLMError:
                finish = None
            if finish is not None and finish.edits:
                received += len(finish.edits)
                await apply(finish.edits)
    if lost_photos and not undone and not is_question:
        async with session.lock:
            current, _ = session.composed()
        missing = [a for a in lost_photos if a not in current.model_dump_json()]
        if missing and (placed := await _place_lost_photos(session, missing)):
            applied += placed
            skipped = max(0, skipped - sum(lost_photos[a] for a in missing))
    if attached and applied and not undone:
        async with session.lock:
            current, _ = session.composed()
            dropped = edit.drop_repeated_photos(session.user_overlay, current, {n.id for n in tree.walk()}, attached, text)
        if dropped:
            log.info("took one attached photo off %s new parts it was copied onto", dropped)
            await session.broadcast(session.preview_payload("preview.ai"))
    known_facts = edit.remember_facts(session.facts, text, learned)
    if known_facts != session.facts:
        session.facts = known_facts
        session.dirty = True
        if not applied:
            await asyncio.to_thread(session.persist)
    if is_question:
        suggestions = []
    for address in edit.photos_to_place(text, attached):
        async with session.lock:
            current, _ = session.composed()
            if address not in current.model_dump_json() and edit.place_photo(address, session.user_overlay, current):
                applied += 1
                await session.broadcast(session.preview_payload("preview.ai"))
    if applied and not undone:
        async with session.lock:
            current, _ = session.composed()
            hidden = edit.hide_drawn_duplicates(session.user_overlay, current)
        if hidden:
            log.info("hid %s drawn boxes that the new sections repeat", len(hidden))
            await session.broadcast(session.preview_payload("preview.ai"))
    if applied and len(attached) >= 2 and settings.photo_matching:
        await _match_photos(session, attached)
    if applied and not undone:
        async with session.lock:
            await asyncio.to_thread(session.create_version, f"{CHAT_LABEL} {text[:80]}")
        await session.broadcast({"type": "versions.changed"})
    if photos_removed and not applied:
        reply = edit.fallback_text("needs_photo", text)
        suggestions = []
    elif received and not applied:
        reply = edit.fallback_text("failed", text)
        suggestions = []
    elif photos_removed:
        reply += " " + edit.fallback_text("needs_photo", text)
    elif skipped:
        reply += " " + edit.fallback_text("partial", text, count=skipped)
    await asyncio.to_thread(session.add_message, "assistant", reply)
    await session.broadcast({"type": "chat.reply", "text": reply, "is_question": is_question,
                             "suggestions": suggestions, "applied": applied})
    await session.broadcast({"type": "ai.status", "state": "done", "seq": session.seq, "model": model})
    await _tell_about_free_limit(session, model)


async def _place_lost_photos(session: ProjectSession, photos: list[str]) -> int:
    """Photos the model tried to place on parts that do not exist go on the cards they show."""
    if not settings.photo_matching:
        return 0
    async with session.lock:
        current, _ = session.composed()
    cards = edit.cards_without_photos(current)
    files = [image_file(address) for address in photos]
    if not cards or not all(files):
        return 0
    try:
        pairs = await asyncio.to_thread(photo_match.assign, files, [name for _, name in cards])
    except Exception:  # noqa: BLE001
        log.exception("photo matching failed, leaving the photos out")
        return 0
    if not pairs:
        return 0
    placed = 0
    async with session.lock:
        current, _ = session.composed()
        for photo, card in pairs:
            placed += edit.put_photo_on_cards(photos[photo], cards[card][0], session.user_overlay, current)
    if placed:
        log.info("placed %s photos the model could not, on the cards they show", len(pairs))
        await session.broadcast(session.preview_payload("preview.ai"))
    return placed


async def _match_photos(session: ProjectSession, attached: tuple[str, ...]) -> None:
    current, _ = session.composed()
    slots = edit.photo_slots(current, attached)
    files = [image_file(address) for address, _ in slots]
    if len(slots) < 2 or not all(files):
        return
    try:
        order = await asyncio.to_thread(photo_match.rematch, files, [words for _, words in slots])
    except Exception:  # noqa: BLE001
        log.exception("photo matching failed, keeping the photos where they are")
        return
    if not order:
        return
    moves = {slots[slot][0]: slots[photo][0] for slot, photo in enumerate(order) if photo != slot}
    async with session.lock:
        current, _ = session.composed()
        swapped = edit.swap_photos(session.user_overlay, current, moves)
    if swapped:
        log.info("moved %s photos to the cards that match them", len(moves))
        await session.broadcast(session.preview_payload("preview.ai"))


FREE_NOTICES: dict[str, float] = {}


def _clock(stamp: float) -> str:
    return time.strftime("%H:%M", time.localtime(stamp))


async def _tell_about_free_limit(session: ProjectSession, model: str | None) -> None:
    until = llm.free_limit_until()
    if not until or not model or is_free_model(model) or FREE_NOTICES.get(session.project_id) == until:
        return
    FREE_NOTICES[session.project_id] = until
    await session.broadcast({"type": "notice", "text": "The free AI limit for today is used up, so the assistant "
                             f"is using the low-cost model until {_clock(until)}.",
                             "until": _clock(until)})


async def _read_links(session: ProjectSession, text: str) -> list[web_reader.PageReading]:
    links = web_reader.find_links(text)
    if not links:
        return []
    if not limiter.allow(f"links:{session.project_id}", settings.link_reads_per_hour, 3600):
        return [web_reader.PageReading(url=url, error="the hourly limit for reading links was reached")
                for url in links]
    await session.broadcast({"type": "chat.delta", "text": edit.fallback_text("reading", text, url=links[0])})
    return await web_reader.read_pages(links)


def _friendly(exc: LLMError) -> str:
    until = llm.free_limit_until()
    if exc.code == "free_daily_limit" and until:
        return f"The free AI limit for today is used up. It comes back at {_clock(until)}. Your site is safe."
    return {
        "rate_limited": "The free model is rate limited right now. Try again in a minute.",
        "daily_limit": "The AI limit for today was reached. Your site is safe, and you can continue tomorrow.",
        "ai_disabled": "AI is off. Add your OPENROUTER_API_KEY to backend/.env.",
        "network": "Could not reach the AI provider. Check your internet connection.",
    }.get(exc.code, f"AI error: {str(exc)[:160]}")
