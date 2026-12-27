from __future__ import annotations

import json
import unicodedata
import logging
import re
import uuid
from datetime import date
from html import escape
from dataclasses import dataclass, field
from typing import Any

from app.llm.client import LLMClient, LLMError
from app.live_values import live_spec
from app.llm.prompts import ASK_SYSTEM, CHAT_SYSTEM, outline, page_summary
from app.ml import request_model
from app.pipeline import site_pages
from app.pipeline.themes import THEMES
from app.pipeline.custom_html import MAX_HTML, safe_image_src
from app.pipeline.safe_css import clean_declarations
from app.pipeline.widget_policy import widget_code_allowed, widget_refusal
from app.site_data import NAME_PATTERN
from app.schemas import (CONTAINER_TYPES, NODE_TYPES, Addition, LayoutNode, Move, NodePatch, Overlay,
                         PageStyle, clean_style, is_sensitive_field)

log = logging.getLogger("sketch2site.chat")

MAX_ADDED_NODES = 60
MAX_DEPTH = 5
DEFAULT_WIDGET_HEIGHT = 420
LIVE_CODE_RE = re.compile(r"<script\b|\son[a-z]+\s*=", re.IGNORECASE)
WIDGET_BOX_PROPERTIES = {"height", "min-height", "max-height", "width", "max-width"}
HISTORY_LIMIT = 40
HISTORY_CHARS = 4000
ARABIZI_WORDS = {
    "bdi", "biddi", "baddi", "badi", "bdy", "bde", "bidi", "ykon", "ykoon", "yekon", "khali", "khalli", "5ali",
    "khaleh", "ghayer", "ghayyer", "3'ayer", "3ayez", "3ayz", "mesh", "msh", "kaman", "kteer", "shway", "shwai",
    "halla", "hala2", "akbar", "as8ar", "asghar", "loono", "lono", "ahmar", "azra2",
    "sheel", "shil", "dayef", "deef", "7ot", "7ott", "3ashan", "3shan", "shu", "shou", "eshi", "ishi",
}
REPLY_START_RE = re.compile(r'"reply"\s*:\s*"')
JSON_ESCAPES = {"n": "\n", "t": "\t", "r": "", "b": "", "f": "", '"': '"', "\\": "\\", "/": "/"}
REPLY_RE = re.compile(r'"reply"\s*:\s*"(.*?)"\s*,\s*"is_question"\s*:\s*(true|false)', re.DOTALL)
TRUSTED_IMAGE_PREFIX = "https://i.ytimg.com/"
IMG_TAG_RE = re.compile(r'<img\b[^>]*?\bsrc\s*=\s*["\']?(https?://[^"\'\s>]+)[^>]*>', re.IGNORECASE)
CSS_URL_RE = re.compile(r'url\(\s*["\']?(https?://[^"\')\s]+)', re.IGNORECASE)
UPLOADED_PHOTO_RE = re.compile(r"/api/public/images/[\w-]+/[0-9a-f]{32}\.(?:png|jpg|webp|gif)")
ATTACHMENT_PREFIX = "[image] "
IMAGE_ONLY_MESSAGE = "(The user sent the attached images without a message.)"
TEXT_KEYS = ("text", "content", "label", "title", "value")
IMAGE_SOURCE_KEYS = ("src", "url", "image", "text")
IMAGE_ADDRESS_RE = re.compile(r"^(https://|http://|/api/public/images/)\S+$", re.IGNORECASE)
CSS_URL_DECL_RE = re.compile(r'[a-z-]+\s*:[^;{}]*url\(\s*["\']?(https?://[^"\')\s]+)[^;{}]*;?', re.IGNORECASE)


@dataclass
class ChatResult:
    reply: str
    is_question: bool = False
    edits: list[dict] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    model: str = ""
    facts: dict[str, str] = field(default_factory=dict)


@dataclass
class ApplyResult:
    applied: int = 0
    skipped: int = 0
    widget_style_refused: int = 0
    theme_id: str | None = None
    problems: list[str] = field(default_factory=list)


def is_arabic(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06ff" for ch in text)


def is_arabizi(text: str) -> bool:
    words = set(re.findall(r"[a-z0-9]+", text.lower()))
    return bool(words & ARABIZI_WORDS)


def speaks_arabic(text: str) -> bool:
    return is_arabic(text) or is_arabizi(text)


def reply_language(message: str) -> str:
    if speaks_arabic(message):
        return "Arabic, in Arabic script"
    letters = [ch for ch in message if ch.isalpha()]
    if letters and all(unicodedata.name(ch, "").startswith("LATIN") for ch in letters):
        return ("English, unless the latest message is clearly written in another language that uses Latin letters, "
                "then that language")
    return "the same language as the user's latest message, even if earlier messages used another language"


def _decode_json_text(body: str) -> str:
    try:
        return json.loads(f'"{body}"')
    except ValueError:
        return body.replace('\\"', '"').replace("\\n", "\n")


def recover_reply(raw_text: str) -> tuple[str, bool]:
    match = REPLY_RE.search(raw_text)
    if match is None:
        return "", False
    return _decode_json_text(match.group(1)).strip(), match.group(2) == "true"


CLOSED_REPLY_RE = re.compile(r'"reply"\s*:\s*"((?:[^"\\]|\\.)*)"', re.DOTALL)


def complete_reply(raw_text: str) -> str | None:
    """The reply text when it arrived in full, even if the JSON around it is broken."""
    match = CLOSED_REPLY_RE.search(raw_text)
    if match is None:
        return None
    reply = _decode_json_text(match.group(1)).strip()
    return reply or None


def partial_reply(text: str) -> str | None:
    start = REPLY_START_RE.search(text)
    if start is None:
        return None
    out: list[str] = []
    i, n = start.end(), len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            break
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        if i + 1 >= n:
            break
        code = text[i + 1]
        if code == "u":
            if i + 6 > n:
                break
            try:
                out.append(chr(int(text[i + 2:i + 6], 16)))
            except ValueError:
                pass
            i += 6
            continue
        out.append(JSON_ESCAPES.get(code, code))
        i += 2
    return "".join(out)


def page_media(tree: LayoutNode, page: PageStyle) -> str:
    """The html and css of the current page, so photos already on it count as known."""
    parts = [page.css or ""]
    for node in tree.walk():
        parts.extend([node.html or "", *node.css.values(), *node.style.values()])
    return " ".join(parts)


def strip_invented_images(op: dict, known_text: str) -> tuple[dict, int]:
    removed = 0

    def known(url: str) -> bool:
        return url in known_text or url.startswith(TRUSTED_IMAGE_PREFIX)

    def clean_html(html: str) -> str:
        nonlocal removed

        def drop_tag(match: re.Match) -> str:
            nonlocal removed
            if known(match.group(1)):
                return match.group(0)
            removed += 1
            return ""

        return IMG_TAG_RE.sub(drop_tag, clean_css_text(html))

    def clean_css_text(css: str) -> str:
        nonlocal removed

        def drop_declaration(match: re.Match) -> str:
            nonlocal removed
            if known(match.group(1)):
                return match.group(0)
            removed += 1
            return ""

        return CSS_URL_DECL_RE.sub(drop_declaration, css)

    def clean_css(css: object) -> object:
        nonlocal removed
        if isinstance(css, str):
            return clean_css_text(css)
        if not isinstance(css, dict):
            return css
        kept = {}
        for key, value in css.items():
            urls = CSS_URL_RE.findall(value) if isinstance(value, str) else []
            if any(not known(url) for url in urls):
                removed += 1
            else:
                kept[key] = value
        return kept

    def clean_node(node: object) -> object:
        nonlocal removed
        if not isinstance(node, dict):
            return node
        out = dict(node)
        if out.get("type") == "image":
            for key in IMAGE_SOURCE_KEYS:
                value = out.get(key)
                if isinstance(value, str) and IMAGE_ADDRESS_RE.match(value.strip()) and not known(value.strip()):
                    del out[key]
                    removed += 1
        if isinstance(out.get("html"), str):
            out["html"] = clean_html(out["html"])
        if "css" in out:
            out["css"] = clean_css(out["css"])
        if isinstance(out.get("children"), list):
            out["children"] = [clean_node(child) for child in out["children"]]
        return out

    return clean_node(op) if "node" not in op else {**clean_node(op), "node": clean_node(op["node"])}, removed


CLAIM_RE = re.compile(
    r"^(done|added|updated|changed|built|made|removed|created)\b"
    r"|\bI(?:'ve| have)? (?:added|updated|changed|built|made|removed|created|replaced)\b"
    r"|(?:^|\s)(?:تم|ضفت|أضفت|غيرت|غيّرت|عدلت|عدّلت|بنيت|حذفت|شلت|جعلت|عملت|عملتلك|حطيت)(?:\s|$)",
    re.IGNORECASE,
)
MISSING_EDITS_NOTE = ("Your last answer said the page was changed but its edits list was empty, so nothing changed. "
                      "Answer again with every edit needed. If you cannot make the change, say so plainly.")


def claims_change(reply: str) -> bool:
    return bool(CLAIM_RE.search(reply.strip()))


FALLBACKS = {
    "done": ("Done. The page is updated.", "تم، وتحدّثت الصفحة."),
    "needs_photo": ("I don't have that photo yet, so I left the image placeholder as it is. "
                    "Use Add photo at the top of the app, or send me an https link, and I'll add it.",
                    "لسا ما عندي هاي الصورة، فخليت مكان الصورة زي ما هو. استخدم زر إضافة صورة فوق، أو ابعتلي رابط https، وبضيفها."),
    "dropped": ("The connection dropped, but I applied what was finished.",
                "انقطع الاتصال، بس طبّقت اللي خلص."),
    "failed": ("I could not apply that change to the page, so nothing changed. Please try describing it differently.",
               "ما قدرت أطبّق هاد التعديل، فما تغيّر شي. ممكن توصفه بطريقة تانية؟"),
    "incomplete": ("The model's reply was cut off, so only part of this was applied. Please ask again.",
                   "رد النموذج انقطع، فانطبق جزء من طلبك بس. اطلب مرة تانية لو سمحت."),
    "crashed": ("Something went wrong while I was working on that. Anything already on the page is saved. "
                "Please try again.",
                "صار خطأ وأنا بشتغل على طلبك. اللي ظهر بالصفحة محفوظ. جرّب مرة تانية."),
    "timed_out": ("The AI took too long to answer, so I stopped waiting. Anything already on the page is saved. "
                  "Please send it again.",
                  "الذكاء الاصطناعي طوّل كتير بالرد، فوقفت. اللي ظهر بالصفحة محفوظ. ابعت طلبك مرة تانية."),
    "slow_down": ("That's a lot of requests in a short time. Please wait a minute.",
                  "طلبات كتير بوقت قصير. استنى دقيقة لو سمحت."),
    "reading": ("Reading {url}...", "عم بقرأ {url}..."),
    "busy": ("I'm still working on your last request. Send this again when it finishes.",
             "لسا بشتغل على طلبك السابق. ابعت هاد الطلب لما يخلص."),
    "partial": ("Note: {count} of these changes could not be applied.",
                "ملاحظة: في {count} من هاي التعديلات ما انطبقت."),
}


def fallback_text(kind: str, message: str, **values: object) -> str:
    english, arabic = FALLBACKS[kind]
    return (arabic if speaks_arabic(message) else english).format(**values)


def with_attachments(text: str, addresses: list[str] | tuple[str, ...]) -> str:
    return "\n".join([*([text] if text else []), *(f"{ATTACHMENT_PREFIX}{a}" for a in addresses)])


DRAWING_NOTE = ("Note: the page so far is only the user's drawing. If this message asks for a site or for "
                "sections, build it on the drawing: give each drawn box its real content by its shape: id (text "
                "ops, or add with inside), keep the drawn order, use a drawn top bar as the navbar, and add the "
                "other sections after the drawn ones. Remove a drawn box only when nothing fits it. Never add a "
                "second hero, heading or map that repeats a drawn box: put that content inside the drawn box.")


def is_only_drawing(tree: LayoutNode) -> bool:
    ids = [node.id for node in tree.walk() if node is not tree]
    return any(i.startswith("shape:") for i in ids) and not any(i.startswith("u:") for i in ids)


FACT_KEYS = ("business", "phone", "whatsapp", "email", "address", "hours", "prices", "social", "other")
FACT_LIMITS = {"prices": 800, "other": 600}
PHONE_RE = re.compile(r"(?<![\w/])(?:\+|0)\d[\d ().-]{6,18}\d(?![\w/])")
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
FIX_NOTE = ("Some edits in your answer to this message did not apply:\n{problems}\n"
            "The current page above already includes the edits that worked. Send only the edits that finish "
            "the request, using ids from the current page. Keep \"reply\" to one short sentence.")
KNOWN_OPS = {"css", "style", "reset", "html", "text", "retype", "remove", "add", "move", "title", "pages",
             "description", "theme", "undo", "facts", "table", "connect", "live"}
LIVE_TYPES = {"heading", "paragraph", "button", "link"}
TABLE_NAME_RE = re.compile(NAME_PATTERN)


def clean_facts(raw: object) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    facts: dict[str, str] = {}
    for key in FACT_KEYS:
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            value = str(value)
        if isinstance(value, str) and value.strip():
            facts[key] = " ".join(value.split())[:FACT_LIMITS.get(key, 200)]
    return facts


def facts_in_text(message: str) -> dict[str, str]:
    facts: dict[str, str] = {}
    phone = next((m.group(0) for m in PHONE_RE.finditer(message)
                  if sum(ch.isdigit() for ch in m.group(0)) >= 8), None)
    if phone:
        facts["phone"] = phone.strip()
    email = EMAIL_RE.search(message)
    if email:
        facts["email"] = email.group(0)
    return facts


def remember_facts(known: dict[str, str], message: str, given: dict[str, str]) -> dict[str, str]:
    found = {**facts_in_text(message), **given}
    return {**known, **found} if found else known


def facts_note(facts: dict[str, str]) -> str:
    if not facts:
        return ""
    lines = "\n".join(f"- {key}: {facts[key]}" for key in FACT_KEYS if key in facts)
    return ("Business facts the owner gave earlier. Use them exactly wherever they belong, keep them the same "
            "across the page, and never invent other contact details:\n" + lines)


def undone_note(undone: list[str]) -> str:
    lines = "\n".join(f"- {request[:160]}" for request in undone)
    return ("The user undid what you did for these recent requests, newest first. Do not make those changes again "
            "unless the user asks for them again, and take a different approach to similar requests:\n" + lines)


def fix_note(problems: list[str]) -> str:
    return FIX_NOTE.format(problems="\n".join(f"- {p}" for p in problems[:8]))


TRANSLATE_RE = re.compile(r"\btranslate\b|ترجم|\btarjem", re.IGNORECASE)
TO_ENGLISH_RE = re.compile(r"english|انجليزي|إنجليزي|انكليزي|ingleezi|inglizi", re.IGNORECASE)
TO_ARABIC_RE = re.compile(r"arabic|عربي|العربية|3arabi|arabi\b", re.IGNORECASE)
TEXT_TYPES = {"heading", "paragraph", "button", "link", "list", "quote", "input", "card", "section"}
MAX_LEFTOVERS = 30
TRANSLATE_NOTE = ("These parts of the site are NOT translated yet; they are still in {source}. Send one edit for "
                  "each of them that translates it to {target}: a text edit for plain parts, and an html edit "
                  "with the full translated html for parts marked html. Keep names, prices, phone numbers, tags, "
                  "classes, styles and {{left}} exactly as they are. Send only these edits and keep \"reply\" to one short "
                  "sentence.\n{items}")
NOTE_HTML_CHARS = 700


def translation_target(message: str) -> str | None:
    if not TRANSLATE_RE.search(message):
        return None
    if TO_ENGLISH_RE.search(message):
        return "English"
    if TO_ARABIC_RE.search(message) or speaks_arabic(message):
        return "Arabic"
    return None


def letter_counts(text: str) -> tuple[int, int]:
    arabic = sum("؀" <= ch <= "ۿ" for ch in text)
    latin = sum(ch.isascii() and ch.isalpha() for ch in text)
    return arabic, latin


def untranslated(tree: LayoutNode, target: str) -> list[tuple[str, str]]:
    """Parts whose words are still mostly in the other language."""
    found: list[tuple[str, str]] = []
    for node in tree.walk():
        if node.type not in TEXT_TYPES and not node.html:
            continue
        if node.type in {"widget", "map", "video", "image"}:
            continue
        words = " ".join((HTML_TAG_RE.sub(" ", node.html) if node.html else node.text or "").split())
        arabic, latin = letter_counts(words)
        behind = latin > arabic if target == "Arabic" else arabic > latin
        if behind and max(arabic, latin) >= 4:
            found.append((node.id, words[:160]))
    return found[:MAX_LEFTOVERS]


def translate_note(tree: LayoutNode, leftovers: list[tuple[str, str]], target: str) -> str:
    source = "English" if target == "Arabic" else "Arabic"
    lines = []
    for node_id, words in leftovers:
        node = tree.find(node_id)
        if node is not None and node.html and len(node.html) <= NOTE_HTML_CHARS:
            lines.append(f"- [{node_id}] html: {node.html}")
        else:
            lines.append(f"- [{node_id}] text: {words}")
    return TRANSLATE_NOTE.format(source=source, target=target, items="\n".join(lines))


def describe_problem(op: dict, ids: set[str], error: str | None = None) -> str:
    kind = op.get("op")
    target = op.get("target")
    label = f'{kind} on "{target}"' if target else str(kind)
    if error:
        reason = error
    elif kind not in KNOWN_OPS:
        reason = "this op does not exist"
    elif isinstance(target, str) and target != "page" and target not in ids:
        reason = "no element on the current page has this id"
    else:
        reason = "required fields were missing or not allowed for this element"
    return f"{label}: {reason}"[:200]


QUESTION_WORDS = {
    "how", "what", "what's", "whats", "why", "which", "who", "when", "where", "should", "is", "are", "do",
    "does", "can", "could", "would", "will", "explain", "tell", "give", "suggest", "any", "ideas", "tips",
    "كيف", "شو", "ايش", "إيش", "ليش", "لماذا", "ما", "ماذا", "هل", "وين", "أين", "متى", "مين", "قديش", "كم",
    "اقترح", "اقترحلي", "انصحني", "اعطيني", "أعطني", "اشرحلي", "اشرح", "احكيلي",
}
EDIT_WORDS = {
    "add", "change", "make", "put", "remove", "delete", "move", "build", "create", "translate", "replace",
    "update", "insert", "use", "set", "fix", "turn", "show", "hide", "undo", "swap", "rename",
    "bigger", "smaller", "darker", "lighter", "split", "page", "pages",
    "ضيف", "أضف", "اضف", "زيد", "غير", "غيّر", "حط", "ضع", "شيل", "احذف", "امسح", "انقل", "ابني", "اعمل",
    "سوي", "سويلي", "ترجم", "بدل", "عدل", "خلي", "صمم", "كبر", "صغر", "رجع", "قسم", "صفحة", "صفحات",
    "ghayer", "ghayyer", "tghayer", "deef", "dif", "zeed", "7ot", "7otli", "sheel", "kabber", "sagher",
    "e3mal", "3mal", "a3mal", "3mali", "bdi", "badi", "5alli", "khalli", "rajje3", "zabbet", "tarjem",
}
LINK_RE = re.compile(r"https?://|www\.", re.IGNORECASE)
WORD_RE = re.compile(r"[\w'’]+", re.UNICODE)
MAX_QUESTION_CHARS = 600


def keyword_question(message: str, attached: list[str] | tuple[str, ...] = ()) -> bool:
    text = message.strip()
    if not text or attached or len(text) > MAX_QUESTION_CHARS or LINK_RE.search(text) or is_arabizi(text):
        return False
    words = [w.lower().replace("’", "'") for w in WORD_RE.findall(text)]
    if not words or any(w in EDIT_WORDS or w.removeprefix("و") in EDIT_WORDS for w in words):
        return False
    return text.endswith(("?", "؟")) or words[0] in QUESTION_WORDS


def asks_for_change(message: str) -> bool:
    words = [w.lower().replace("’", "'") for w in WORD_RE.findall(message)]
    return any(w in EDIT_WORDS or w.removeprefix("و") in EDIT_WORDS for w in words)


def is_plain_question(message: str, attached: list[str] | tuple[str, ...] = ()) -> bool:
    if keyword_question(message, attached):
        return True
    return not asks_for_change(message) and request_model.is_question(message, attached)

EXCERPT_CHARS = 220
EXCERPTS_TOTAL = 3000
HTML_TAG_RE = re.compile(r"<style\b.*?</style>|<script\b.*?</script>|<[^>]+>", re.IGNORECASE | re.DOTALL)
NO_EXCERPT_TYPES = {"heading", "logo", "image", "map", "video", "widget"}


def _excerpt(node: LayoutNode, heading: str | None) -> str:
    parts = []
    for n in node.walk():
        if n.type in NO_EXCERPT_TYPES:
            continue
        text = HTML_TAG_RE.sub(" ", n.html) if n.html else n.text
        text = " ".join((text or "").split())
        if text and text != heading:
            parts.append(text)
    excerpt = " · ".join(parts)
    return excerpt if len(excerpt) <= EXCERPT_CHARS else excerpt[:EXCERPT_CHARS].rsplit(" ", 1)[0] + "..."


def section_list(tree: LayoutNode) -> str:
    lines, used = [], 0
    for child in tree.children:
        heading = next((n.text for n in child.walk() if n.type in {"heading", "logo"} and n.text), None)
        line = f"- {child.type}" + (f': "{heading[:80]}"' if heading else "")
        excerpt = _excerpt(child, heading) if used < EXCERPTS_TOTAL else ""
        if excerpt:
            line += f" ({excerpt})"
            used += len(excerpt)
        lines.append(line)
    return "\n".join(lines) or "(the page is empty)"


def ask_messages(tree: LayoutNode, history: list[dict], message: str,
                 facts: dict[str, str] | None = None, tables: str = "") -> list[dict]:
    msgs: list[dict] = [{"role": "system", "content": ASK_SYSTEM}]
    for m in history[-HISTORY_LIMIT:]:
        msgs.append({"role": "assistant" if m["role"] == "assistant" else "user",
                     "content": m["text"][:HISTORY_CHARS]})
    request = (f"Current year: {date.today().year}\nReply language: {reply_language(message)}\n"
               f"Sections on the page, with excerpts:\n{section_list(tree)}\n\n")
    if facts:
        request += facts_note(facts) + "\n\n"
    if tables:
        request += tables + "\n\n"
    msgs.append({"role": "user", "content": request + f"User: {message}"})
    return msgs


def build_messages(tree: LayoutNode, page: PageStyle, theme_id: str, history: list[dict],
                   message: str, images: list[str] | None = None,
                   attached: list[str] | tuple[str, ...] = (), context: str = "",
                   facts: dict[str, str] | None = None, undone: list[str] | None = None) -> list[dict]:
    msgs: list[dict] = [{"role": "system", "content": CHAT_SYSTEM}]
    for m in history[-HISTORY_LIMIT:]:
        msgs.append({"role": "assistant" if m["role"] == "assistant" else "user",
                     "content": m["text"][:HISTORY_CHARS]})
    request = (f"Current year: {date.today().year}\nReply language: {reply_language(message)}\n"
               f"Current page ({page_summary(page, theme_id)}):\n{outline(tree)}\n\n")
    pages = site_pages.describe(tree, page)
    if pages:
        request += pages + "\n\n"
    if facts:
        request += facts_note(facts) + "\n\n"
    if undone:
        request += undone_note(undone) + "\n\n"
    request += f"User: {message or IMAGE_ONLY_MESSAGE}"
    if is_only_drawing(tree):
        request += "\n\n" + DRAWING_NOTE
    if attached:
        request += "\nAttached images, in order, with their addresses: " + ", ".join(attached)
    if context:
        request += "\n\n" + context
    content: str | list[dict] = request
    if images:
        content = [{"type": "text", "text": request},
                   *({"type": "image_url", "image_url": {"url": url}} for url in images)]
    msgs.append({"role": "user", "content": content})
    return msgs


async def run_chat(client: LLMClient, tree: LayoutNode, page: PageStyle, theme_id: str,
                   history: list[dict], message: str, images: list[str] | None = None,
                   attached: list[str] | tuple[str, ...] = (), context: str = "",
                   facts: dict[str, str] | None = None, undone: list[str] | None = None) -> ChatResult:
    messages = build_messages(tree, page, theme_id, history, message, images, attached, context, facts, undone)
    try:
        raw, res = await client.complete_json("chat_vision" if images else "chat", messages, temperature=0.3, max_tokens=8000,
                                              use_cache=False)
    except LLMError as exc:
        if exc.code == "bad_json":
            return ChatResult(reply="The free model replied in the wrong format twice. Please try again; "
                                    "if it keeps happening, pin a different model in backend/app/config.py.")
        raise
    reply = raw.get("reply") if isinstance(raw.get("reply"), str) else ""
    edits = raw.get("edits") if isinstance(raw.get("edits"), list) else []
    suggestions = clean_suggestions(raw.get("suggestions"))
    is_question = bool(raw.get("is_question"))
    return ChatResult(reply=reply.strip() or "Done.", is_question=bool(raw.get("is_question")),
                      edits=[e for e in edits if isinstance(e, dict)],
                      suggestions=[] if is_question else suggestions, model=res.model,
                      facts=clean_facts(raw.get("facts")))


def clean_suggestions(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [item.strip()[:120] for item in raw
            if isinstance(item, str) and item.strip()][:3]


def _new_id() -> str:
    return f"u:{uuid.uuid4().hex[:8]}"


def has_live_code(html: object) -> bool:
    return isinstance(html, str) and bool(LIVE_CODE_RE.search(html))


def _widget_height(value: object) -> str:
    height = value if isinstance(value, int) and not isinstance(value, bool) else DEFAULT_WIDGET_HEIGHT
    return f"{min(max(height, 120), 1200)}px"


def _node_text(spec: dict) -> str | None:
    for key in TEXT_KEYS:
        value = spec.get(key)
        if isinstance(value, str) and value.strip():
            return value
    parts = []
    for child in spec.get("children") or []:
        if isinstance(child, str):
            parts.append(child)
        elif isinstance(child, dict) and child.get("type") not in NODE_TYPES:
            found = _node_text(child)
            if found:
                parts.append(found)
    return " ".join(part.strip() for part in parts if part.strip()) or None


def _image_html(address: str, alt: object) -> str:
    label = escape(alt, quote=True) if isinstance(alt, str) else ""
    return (f'<img src="{escape(address, quote=True)}" alt="{label}" '
            'style="display:block;width:100%;height:auto;max-height:560px;object-fit:cover;'
            'border-radius:var(--radius)">')


def _image_address(spec: dict) -> str | None:
    for key in IMAGE_SOURCE_KEYS:
        value = spec.get(key)
        if isinstance(value, str) and IMAGE_ADDRESS_RE.match(value.strip()) and safe_image_src(value.strip()):
            return value.strip()
    return None


def uploaded_photos(message: str) -> list[str]:
    return UPLOADED_PHOTO_RE.findall(message)


PLACE_PHOTO_REQUESTS = {"add this photo to the page", "أضف هذه الصورة إلى الصفحة"}


def photos_to_place(message: str, attached: list[str] | tuple[str, ...] = ()) -> list[str]:
    found = uploaded_photos(message)
    if message.strip().lower() in PLACE_PHOTO_REQUESTS:
        found += [address for address in attached if address not in found]
    return found


CARD_TEXT_TYPES = {"heading", "paragraph", "link", "button", "quote"}


def photo_slots(tree: LayoutNode, addresses: list[str] | tuple[str, ...]) -> list[tuple[str, str]]:
    """Each attached photo that sits in its own card, with that card's text, in page order."""
    parents: dict[str, LayoutNode] = {}
    for node in tree.walk():
        for child in node.children:
            parents[child.id] = node
    slots: list[tuple[str, str]] = []
    seen_photos: set[str] = set()
    seen_cards: set[str] = set()
    for node in tree.walk():
        if node.type != "image" or not node.html:
            continue
        address = next((a for a in addresses if a in node.html), None)
        card = parents.get(node.id)
        while card is not None and card.type != "card":
            card = parents.get(card.id)
        if address is None or card is None or address in seen_photos or card.id in seen_cards:
            continue
        words = " ".join(n.text for n in card.walk() if n.type in CARD_TEXT_TYPES and n.text)
        if words.strip():
            slots.append((address, words.strip()[:120]))
            seen_photos.add(address)
            seen_cards.add(card.id)
    return slots


CARD_NAME_RE = re.compile(r"<h[1-6][^>]*>(.*?)</h[1-6]>", re.IGNORECASE | re.DOTALL)


def _card_name(card: LayoutNode) -> str:
    if card.html:
        match = CARD_NAME_RE.search(card.html)
        words = HTML_TAG_RE.sub(" ", match.group(1)) if match else ""
    else:
        words = next((n.text for n in card.walk() if n.type == "heading" and n.text), "")
    return " ".join(words.split())[:80]


def cards_without_photos(tree: LayoutNode) -> list[tuple[list[str], str]]:
    """Named cards that show no photo yet, with cards of the same name on other pages grouped together."""
    groups: dict[str, tuple[list[str], str]] = {}
    for card in tree.walk():
        if card.type != "card":
            continue
        if card.html and "<img" in card.html.lower():
            continue
        if not card.html and any(n.type == "image" and n.html for n in card.walk()):
            continue
        name = _card_name(card)
        if name:
            groups.setdefault(name.casefold(), ([], name))[0].append(card.id)
    return list(groups.values())


def put_photo_on_cards(address: str, card_ids: list[str], user: Overlay, tree: LayoutNode) -> int:
    ids = {n.id for n in tree.walk()}
    images = {n.id for n in tree.walk() if n.type == "image"}
    placed = 0
    for card_id in card_ids:
        card = tree.find(card_id)
        if card is None:
            continue
        if card.html:
            patch = user.nodes.setdefault(card_id, NodePatch())
            patch.html = _image_html(address, _card_name(card)) + card.html
        else:
            _photo_into(card_id, address, user, tree, lambda node_id: user.nodes.setdefault(node_id, NodePatch()),
                        ids, images)
        placed += 1
    return placed


SAME_PHOTO_EVERYWHERE_RE = re.compile(r"\b(all|every|everywhere)\b|كل", re.IGNORECASE)
REPEATED_PHOTO_LIMIT = 3


def drop_repeated_photos(user: Overlay, tree: LayoutNode, old_ids: set[str], attached: list[str] | tuple[str, ...],
                         message: str) -> int:
    """One attached photo copied onto many new parts was a source to read, such as a printed menu, so take it off."""
    if SAME_PHOTO_EVERYWHERE_RE.search(message):
        return 0
    dropped = 0
    for address in attached:
        tag = re.compile(r"<img\b[^>]*" + re.escape(address) + r"[^>]*>", re.IGNORECASE)
        new = [n for n in tree.walk() if n.id not in old_ids and n.html and address in n.html]
        if len(new) < REPEATED_PHOTO_LIMIT:
            continue
        for node in new:
            patch = user.nodes.setdefault(node.id, NodePatch())
            if node.type == "image":
                patch.hidden = True
            else:
                patch.html = tag.sub("", node.html)
            dropped += 1
    return dropped


def swap_photos(user: Overlay, tree: LayoutNode, moves: dict[str, str]) -> int:
    """Point every image showing an old address at its new address."""
    ops = []
    for node in tree.walk():
        if node.type == "image" and node.html:
            old = next((a for a in moves if a in node.html), None)
            if old is not None:
                ops.append({"op": "text", "target": node.id, "text": moves[old]})
    return apply_edits(ops, user, tree).applied if ops else 0


DRAWN_PREFIX = "shape:"
NEIGHBOURS_CHECKED = 3


def _texts(node: LayoutNode, kinds: set[str]) -> set[str]:
    return {" ".join(n.text.split()).casefold() for n in node.walk() if n.type in kinds and n.text}


def _drawn_top(tree: LayoutNode) -> list[LayoutNode]:
    """Top-level parts of the page, looking through layout groups."""
    parts: list[LayoutNode] = []
    for child in tree.children:
        parts.extend(child.children if child.type == "group" else [child])
    return parts


def drawn_duplicates(tree: LayoutNode) -> list[str]:
    """Drawn boxes that a section added by the chat now repeats: a second map, or a second hero."""
    parts = _drawn_top(tree)
    other_maps = [n for n in tree.walk() if n.type == "map" and not n.id.startswith(DRAWN_PREFIX)]
    found: list[str] = []
    for index, part in enumerate(parts):
        if not part.id.startswith(DRAWN_PREFIX) or part.type in {"navbar", "footer", "sidebar"}:
            continue
        if part.type == "map":
            if other_maps:
                found.append(part.id)
            continue
        if part.type != "section":
            continue
        buttons = _texts(part, {"button"})
        headings = _texts(part, {"heading"})
        size = sum(1 for _ in part.walk())
        for later in parts[index + 1:index + 1 + NEIGHBOURS_CHECKED]:
            if later.id.startswith(DRAWN_PREFIX) or later.type != "section":
                continue
            shared = (buttons & _texts(later, {"button"})) or (headings & _texts(later, {"heading"}))
            if shared and sum(1 for _ in later.walk()) >= size:
                found.append(part.id)
                break
    return found


def hide_drawn_duplicates(user: Overlay, tree: LayoutNode) -> list[str]:
    hidden = drawn_duplicates(tree)
    for node_id in hidden:
        user.nodes.setdefault(node_id, NodePatch()).hidden = True
    return hidden


PHOTO_HOLDERS = {"card", "section", "group"}


def _photo_into(target: str, address: str, user: Overlay, tree: LayoutNode, patch_for, ids: set[str],
                images: set[str]) -> bool:
    """A photo address sent as the text of a card goes in as the card's photo."""
    holder = tree.find(target)
    existing = next((n for n in holder.walk() if n.id in images), None) if holder else None
    if existing is None:
        existing = next((a.node for a in user.additions if a.inside == target and a.node.type == "image"), None)
    if existing is not None:
        patch_for(existing.id).html = _image_html(address, None)
        return True
    photo = LayoutNode(id=_new_id(), type="image", html=_image_html(address, None))
    user.additions.append(Addition(node=photo, position="top", inside=target))
    ids.add(photo.id)
    images.add(photo.id)
    return True


def place_photo(address: str, user: Overlay, tree: LayoutNode) -> bool:
    empty = next((n for n in tree.walk() if n.type == "image" and not n.html), None)
    if empty is not None:
        ops = [{"op": "text", "target": empty.id, "text": address}]
    else:
        navbar = next((c.id for c in tree.children if c.type == "navbar"), None)
        after = navbar or next((c.id for c in tree.children if c.type == "section"), None)
        ops = [{"op": "add", "after": after, "position": "bottom", "node": {"type": "image", "src": address}}]
    return apply_edits(ops, user, tree).applied == 1


def _build_node(spec: Any, depth: int, budget: list[int]) -> LayoutNode | None:
    if not isinstance(spec, dict) or depth > MAX_DEPTH or budget[0] <= 0:
        return None
    node_type = spec.get("type")
    if node_type == "text":
        node_type = "paragraph"
    if node_type not in NODE_TYPES or node_type in {"page", "placeholder"}:
        return None
    if node_type == "html" and has_live_code(spec.get("html")):
        node_type = "widget"
    budget[0] -= 1
    text = _node_text(spec) if node_type not in CONTAINER_TYPES else spec.get("text")
    layout = spec.get("layout") if spec.get("layout") in {"row", "column"} else None
    html = spec.get("html")
    if node_type == "image":
        address = _image_address(spec)
        if address:
            html = _image_html(address, spec.get("alt"))
            text = None
    node = LayoutNode(id=_new_id(), type=node_type, layout=layout,
                      text=text.strip()[:2000] if isinstance(text, str) and text.strip() else None,
                      style=clean_style(spec.get("style") if isinstance(spec.get("style"), dict) else {}),
                      css=clean_declarations(spec.get("css")) if spec.get("css") else {},
                      html=html[:MAX_HTML] if isinstance(html, str) and html.strip() else None)
    if node_type == "input":
        props = spec.get("props") if isinstance(spec.get("props"), dict) else {}
        if not node.text:
            label = spec.get("placeholder") or props.get("placeholder") or props.get("name") or spec.get("name")
            node.text = label.strip()[:2000] if isinstance(label, str) and label.strip() else None
        if is_sensitive_field(f"{text or ''} {props.get('name') or ''}"):
            return None
        input_type = props.get("input_type")
        if input_type in {"text", "email", "tel", "number", "checkbox", "date", "time"}:
            node.props["input_type"] = input_type
        name = props.get("name")
        if isinstance(name, str) and name.strip():
            node.props["name"] = name.strip()[:80]
        if isinstance(props.get("required"), bool):
            node.props["required"] = props["required"]
        if input_type == "checkbox":
            node.props["checkbox"] = True
    if node_type in {"html", "widget"} and not node.html:
        return None
    if node_type == "widget" and not widget_code_allowed(node.html):
        log.warning("refused widget code because of %r", widget_refusal(node.html))
        return None
    if node_type == "widget":
        node.css["height"] = _widget_height(spec.get("height"))
    if node_type == "heading":
        level = spec.get("level")
        node.props["level"] = level if isinstance(level, int) and 1 <= level <= 4 else (1 if depth == 1 else 2)
    if node_type == "form" and (table := _table_name(spec.get("table"))):
        node.props["table"] = table
    if node_type in LIVE_TYPES and (live := _live(spec.get("live"))):
        node.props["live"] = live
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


def _table_name(value: object) -> str | None:
    return value if isinstance(value, str) and TABLE_NAME_RE.fullmatch(value) else None


def _live(value: object) -> dict | None:
    spec = live_spec({"live": value})
    return spec.model_dump(exclude_none=True) if spec is not None else None


def _live_key(live: dict) -> str:
    return json.dumps({k: str(v).casefold() if k == "item" else v for k, v in live.items() if k != "none"},
                      sort_keys=True, ensure_ascii=False)


def _only_outer_box(op: dict) -> bool:
    css = op.get("css")
    return op.get("op") == "css" and isinstance(css, dict) and bool(css) and all(
        key in WIDGET_BOX_PROPERTIES or key.startswith("margin") for key in css)


def _move(user: Overlay, tree: LayoutNode, target: str, op: dict, ids: set[str]) -> bool:
    after = op.get("after") if op.get("after") in ids else None
    inside = op.get("inside") if op.get("inside") in ids else None
    position = op.get("position")
    if after is None and inside is None and position not in {"top", "bottom"}:
        return False
    for index, addition in enumerate(user.additions):
        if addition.node.id == target:
            node, parent = addition.node, None
        else:
            parent = next((p for p in addition.node.walk() if any(c.id == target for c in p.children)), None)
            if parent is None:
                continue
            node = next(c for c in parent.children if c.id == target)
        if {after, inside} & {n.id for n in node.walk()}:
            return False
        if parent is None:
            user.additions.pop(index)
        else:
            parent.children.remove(node)
        user.additions.append(Addition(node=node, position="top" if position == "top" else "bottom",
                                       after=after, inside=inside))
        return True
    drawn = tree.find(target)
    if drawn is None or {after, inside} & {n.id for n in drawn.walk()}:
        return False
    user.moves = [m for m in user.moves if m.target != target][-(MAX_MOVES - 1):]
    user.moves.append(Move(target=target, position="top" if position == "top" else "bottom",
                           after=after, inside=inside))
    return True


MAX_MOVES = 100
ID_PREFIXES = ("u:", "shape:", "grp:")
PHOTO_WORDS = {"img", "image", "photo", "picture", "pic"}


def _resolve_ids(op: dict, ids: set[str]) -> dict:
    fixed = None
    for key in ("target", "after", "inside"):
        value = op.get(key)
        if not isinstance(value, str) or value in ids or value == "page":
            continue
        bare = value.strip().strip("[]").strip()
        match = None
        whole = ":".join(bare.split())
        owner, _, last = whole.rpartition(":")
        guesses = [bare, whole] + ([owner] if last.lower() in PHOTO_WORDS else [])
        for guess in guesses:
            match = guess if guess in ids else next((p + guess for p in ID_PREFIXES if p + guess in ids), None)
            if match:
                break
        if match:
            fixed = fixed or dict(op)
            fixed[key] = match
    return fixed or op


def apply_edits(edits: list[dict], user: Overlay, tree: LayoutNode) -> ApplyResult:
    result = ApplyResult()
    ids = {n.id for n in tree.walk()}
    widgets = {n.id for n in tree.walk() if n.type == "widget"}
    images = {n.id for n in tree.walk() if n.type == "image"}
    holders = {n.id for n in tree.walk() if n.type in PHOTO_HOLDERS}
    forms = {n.id for n in tree.walk() if n.type == "form" and not n.html}
    texts = {n.id for n in tree.walk() if n.type in LIVE_TYPES and not n.html}
    custom_parts = {n.id for n in tree.walk() if n.html and n.type != "page"}
    in_custom = {inner.id: n.id for n in tree.walk() if n.html and n.type != "page"
                 for inner in n.walk() if inner is not n}
    shown_live = {_live_key(n.props["live"]): n.id for n in tree.walk() if isinstance(n.props.get("live"), dict)}
    shared ={n.type for n in tree.children if n.type in site_pages.SHARED_TYPES}
    budget = [MAX_ADDED_NODES]

    def patch_for(node_id: str) -> NodePatch:
        return user.nodes.setdefault(node_id, NodePatch())

    for op in edits:
        op = _resolve_ids(op, ids)
        kind = op.get("op")
        target = op.get("target")
        ok = False
        error = None
        try:
            if kind in {"css", "style"} and target in widgets and not _only_outer_box(op):
                result.widget_style_refused += 1
                continue
            elif kind == "style" and target == "page":
                style = op.get("style") or {}
                incoming = PageStyle(**{k: style.get(k) for k in ("accent", "bg", "color", "font")})
                for key, value in incoming.model_dump().items():
                    if value is not None:
                        setattr(user.page, key, value)
                        ok = True
            elif kind == "reset":
                user.nodes.clear()
                user.additions.clear()
                user.moves.clear()
                user.page = PageStyle(logo_image=user.page.logo_image)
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
            elif (kind == "html" and target in ids and target != "page" and target not in widgets
                  and has_live_code(op.get("html"))):
                widget = _build_node({"type": "widget", "html": op["html"], "height": op.get("height")}, 1, budget)
                if widget is not None:
                    user.additions.append(Addition(node=widget, position="bottom", after=target))
                    patch_for(target).hidden = True
                    ids.add(widget.id)
                    widgets.add(widget.id)
                    ok = True
            elif kind == "html" and target in widgets and not widget_code_allowed(str(op.get("html"))):
                log.warning("refused widget code because of %r", widget_refusal(str(op.get("html"))))
            elif kind == "html" and target in ids and target != "page" and isinstance(op.get("html"), str):
                patch_for(target).html = op["html"][:MAX_HTML]
                ok = True
            elif kind == "style" and target in ids:
                style = clean_style(op.get("style") if isinstance(op.get("style"), dict) else {})
                if style:
                    p = patch_for(target)
                    p.style = {**p.style, **style}
                    ok = True
            elif (kind == "text" and target in images and isinstance(op.get("text"), str)
                  and _image_address({"src": op["text"]})):
                patch_for(target).html = _image_html(op["text"].strip(), None)
                ok = True
            elif (kind == "text" and target in holders and isinstance(op.get("text"), str)
                  and _image_address({"src": op["text"]})):
                ok = _photo_into(target, op["text"].strip(), user, tree, patch_for, ids, images)
            elif kind == "text" and target in ids and isinstance(op.get("text"), str):
                patch_for(target).text = op["text"].strip()[:2000]
                ok = True
            elif kind == "retype" and target in ids and op.get("type") in NODE_TYPES - {"page", "placeholder", "html", "widget"}:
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
                holder = op.get("inside")
                live_parts = [part for part in (node.walk() if node is not None else [])
                              if isinstance(part.props.get("live"), dict)]
                if live_parts and isinstance(holder, str) and (holder in in_custom or holder in custom_parts):
                    outer = in_custom.get(holder, holder)
                    raise ValueError(f"{holder} is custom html, which does not show parts put inside it; "
                                     f"add the live text after {outer} instead")
                for part in live_parts:
                    if _live_key(part.props["live"]) in shown_live:
                        raise ValueError(f"{shown_live[_live_key(part.props['live'])]} already shows this live number")
                inside = op.get("inside") if op.get("inside") in ids else None
                split = bool(site_pages.active(user.page)) or "page" in op
                if node is not None and inside is None and split and node.type in shared:
                    log.info("skipping a second %s, one already shows on every page", node.type)
                    ok = True
                elif node is not None:
                    after = op.get("after") if op.get("after") in ids else None
                    if inside is None and node.type in site_pages.SHARED_TYPES:
                        shared.add(node.type)
                    position = "top" if op.get("position") == "top" else "bottom"
                    user.additions.append(Addition(node=node, position=position, after=after, inside=inside))
                    home = site_pages.find(user.page, op.get("page")) if inside is None else None
                    if home is not None:
                        home.sections.append(node.id)
                    ids.update(n.id for n in node.walk())
                    ok = True
            elif kind == "connect" and target in forms and (table := _table_name(op.get("table"))):
                patch_for(target).props["table"] = table
                ok = True
            elif kind in {"live", "connect"} and target in in_custom:
                raise ValueError(f"it is inside the custom html of {in_custom[target]}, which does not show it; "
                                 f"add a new part after {in_custom[target]} instead")
            elif kind == "live" and target in texts and (live := _live(op.get("live"))):
                if shown_live.get(_live_key(live), target) != target:
                    raise ValueError(f"{shown_live[_live_key(live)]} already shows this live number")
                shown_live[_live_key(live)] = target
                patch = patch_for(target)
                patch.props["live"] = live
                if isinstance(op.get("text"), str) and op["text"].strip():
                    patch.text = op["text"].strip()[:2000]
                ok = True
            elif kind == "move" and target in ids and target != "page":
                ok = _move(user, tree, target, op, ids)
            elif kind == "facts":
                ok = True
            elif kind == "pages" and isinstance(op.get("pages"), list):
                user.page.pages = site_pages.clean_pages(op["pages"])
                ok = True
            elif kind == "title" and isinstance(op.get("text"), str):
                user.page.title = PageStyle(title=op["text"]).title
                ok = True
            elif kind == "description" and isinstance(op.get("text"), str):
                user.page.description = PageStyle(description=op["text"]).description
                ok = user.page.description is not None
            elif kind == "theme" and op.get("theme_id") in THEMES:
                result.theme_id = op["theme_id"]
                ok = True
        except Exception as exc:  # noqa: BLE001
            log.warning("skipping edit %s: %s", op, exc)
            ok = False
            error = (str(exc).splitlines() or [type(exc).__name__])[0][:120]
        if ok:
            result.applied += 1
        else:
            result.skipped += 1
            result.problems.append(describe_problem(op, ids, error))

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


OP_START_RE = re.compile(r'\{\s*"op"\s*:')


def _drop_trailing_comma(out: list[str]) -> None:
    end = len(out)
    while end and out[end - 1] in " \t\r\n":
        end -= 1
    if end and out[end - 1] == ",":
        del out[end - 1:]


def _balanced(fragment: str) -> str | None:
    out: list[str] = []
    closers: list[str] = []
    in_str = escaped = False
    for ch in fragment:
        if in_str:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            closers.append("}" if ch == "{" else "]")
        elif ch in "}]":
            if ch not in closers:
                continue
            while closers:
                _drop_trailing_comma(out)
                closer = closers.pop()
                out.append(closer)
                if closer == ch:
                    break
            if not closers:
                return "".join(out)
            continue
        out.append(ch)
    if in_str or not out:
        return None
    while closers:
        _drop_trailing_comma(out)
        out.append(closers.pop())
    return "".join(out)


def salvage_edits(text: str) -> list[dict]:
    starts = [m.start() for m in OP_START_RE.finditer(text)]
    found: list[dict] = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(text)
        repaired = _balanced(text[start:end])
        if repaired is None:
            continue
        try:
            op = json.loads(repaired)
        except ValueError:
            continue
        if isinstance(op, dict):
            found.append(op)
    return found
