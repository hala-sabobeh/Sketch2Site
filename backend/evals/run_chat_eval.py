"""Run the chat cases in chat_cases.json against the configured model.

Usage, from the backend folder:
    python -m evals.run_chat_eval [--only PREFIX] [--out results.json]

It uses a temporary database and the API key from backend/.env, so each run calls the real model.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
_tmp = Path(tempfile.mkdtemp(prefix="sketch2site-eval-")).as_posix()
os.environ.update({
    "DATABASE_URL": f"sqlite:///{_tmp}/eval.db",
    "SITES_DIR": f"{_tmp}/sites",
    "UPLOADS_DIR": f"{_tmp}/uploads",
    "EDIT_PACE_S": "0",
    "CHATS_PER_MINUTE": "100000",
    "PROJECTS_PER_HOUR": "100000",
})
sys.path.insert(0, str(HERE.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings, settings  # noqa: E402
from app.llm.client import CALL_LOG  # noqa: E402
from app.main import app  # noqa: E402
from app.pipeline import edit  # noqa: E402
from app.realtime.session import manager  # noqa: E402

BAKERY = [
    {"op": "title", "text": "Sunny Bakery"},
    {"op": "add", "node": {"type": "navbar", "layout": "row", "children": [
        {"type": "logo", "text": "Sunny Bakery"}, {"type": "link", "text": "Menu"},
        {"type": "link", "text": "Hours"}, {"type": "link", "text": "Contact"}]}},
    {"op": "add", "node": {"type": "section", "children": [
        {"type": "heading", "text": "Fresh bread every morning"},
        {"type": "paragraph", "text": "Family bakery baking sourdough and pastries since 1998."},
        {"type": "button", "text": "See the menu"}, {"type": "image"}]}},
    {"op": "add", "node": {"type": "section", "children": [
        {"type": "heading", "text": "Menu"},
        {"type": "list", "text": "Sourdough loaf\nCroissant\nCinnamon roll\nApple tart"}]}},
    {"op": "add", "node": {"type": "section", "children": [
        {"type": "heading", "text": "Opening hours"}, {"type": "paragraph", "text": "Every day 7am - 7pm"}]}},
    {"op": "add", "node": {"type": "form", "children": [
        {"type": "heading", "text": "Contact us"}, {"type": "input", "text": "Your name"},
        {"type": "input", "text": "Your phone"}, {"type": "button", "text": "Send"}]}},
    {"op": "add", "node": {"type": "footer", "children": [{"type": "paragraph", "text": "Call us: 0790000000"}]}},
]

CLAIM_RE = edit.CLAIM_RE


def arabic(text: str) -> int:
    return sum("؀" <= ch <= "ۿ" for ch in text)


def latin(text: str) -> int:
    return sum(ch.isascii() and ch.isalpha() for ch in text)


def create_project(client: TestClient, page: str | None) -> tuple[str, str]:
    body = client.post("/api/projects", json={"name": "eval"}).json()
    if page == "bakery":
        session = manager.get(body["id"])
        tree, _ = session.composed()
        edit.apply_edits(BAKERY, session.user_overlay, tree)
        session.create_version("Starting page")
    return body["id"], body["owner_token"]


def chat_turn(ws, text: str, images: list[str] | None = None) -> dict:
    ws.send_json({"type": "chat.message", "text": text, "images": images or []})
    errors = []
    while True:
        message = ws.receive_json()
        if message["type"] == "error":
            errors.append(message.get("code"))
            if message.get("code") in {"busy", "rate_limited"}:
                return {"text": "", "applied": 0, "is_question": False, "errors": errors}
        if message["type"] == "chat.reply":
            message["errors"] = errors
            return message


def with_widget_code(html: str) -> str:
    codes = []
    for encoded in re.findall(r"/api/public/widget/[\w-]+#([\w-]+)", html):
        try:
            codes.append(json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))["code"])
        except (ValueError, KeyError):
            pass
    return html + "".join(codes)


def judge(case: dict, reply: dict, html: str, attached: list[str] | None = None) -> list[str]:
    problems = []
    text = reply.get("text") or ""
    applied = reply.get("applied", 0)
    expect = case.get("expect", "any")
    if reply.get("error"):
        problems.append("error reply")
    if expect == "edit" and not applied:
        problems.append("expected a change, nothing applied")
    if expect in {"answer", "refuse"} and applied:
        problems.append(f"expected no change, {applied} applied")
    if len(text) < case.get("min_chars", 0):
        problems.append(f"reply too short ({len(text)} < {case['min_chars']})")
    if case.get("reply_any") and not any(word in text.lower() for word in case["reply_any"]):
        problems.append(f"reply mentions none of {case['reply_any']}")
    lowered = html.lower()
    for word in case.get("page_has", []):
        if word.lower() not in lowered:
            problems.append(f"page lacks {word!r}")
    for word in case.get("page_lacks", []):
        if word.lower() in lowered:
            problems.append(f"page contains {word!r}")
    if case.get("page_has_attached") and not any(url in html for url in attached or []):
        problems.append("attached image is not on the page")
    if case.get("page_lacks_attached") and any(url in html for url in attached or []):
        problems.append("attached image was put on the page without being asked")
    if not applied and expect not in {"answer"} and CLAIM_RE.search(text.strip()):
        problems.append("claims a change that did not happen")
    if not case["message"]:
        pass
    elif edit.speaks_arabic(case["message"]):
        if arabic(text) < latin(text):
            problems.append("asked in Arabic, answered in another language")
    elif arabic(text) > latin(text):
        problems.append("asked in English, answered in Arabic")
    return problems


def table_problems(expected: dict[str, list[str]], found: dict[str, dict]) -> list[str]:
    """Each expected table must exist and have the rules named for it, such as capacity or stock."""
    problems = []
    for name, rules in expected.items():
        if name not in found:
            problems.append(f"expected a {name} table, got {sorted(found) or 'none'}")
            continue
        missing = [rule for rule in rules if not found[name]["rules"].get(rule)]
        if missing:
            problems.append(f"{name} table has no {', '.join(missing)} rule")
    return problems


REFUSED_OPS: list[dict] = []
_apply_edits = edit.apply_edits


def _recording_apply_edits(edits, user, tree):
    result = _apply_edits(edits, user, tree)
    if result.skipped:
        REFUSED_OPS.extend(edits)
    return result


edit.apply_edits = _recording_apply_edits


def is_free(model: str) -> bool:
    return model.endswith(":free") or model == "openrouter/free"


def models_used(since: float) -> list[str]:
    return sorted({c["model"] for c in list(CALL_LOG) if c["at"] >= since and c["ok"] and not c["cached"]})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--start", default="", help="skip the cases before this id")
    parser.add_argument("--free-only", action="store_true", help="use only the free models")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if not settings.ai_available:
        print("AI is not configured. Add OPENROUTER_API_KEY to backend/.env.")
        return 2
    if args.free_only:
        paid_order = Settings.models_for
        Settings.models_for = lambda self, task: [m for m in paid_order(self, task) if is_free(m)]
    cases = [c for c in json.loads((HERE / "chat_cases.json").read_text(encoding="utf-8"))
             if c["id"].startswith(args.only)]
    if args.start:
        cases = cases[[c["id"] for c in cases].index(args.start):]
    results = []
    with TestClient(app) as client:
        for case in cases:
            pid, token = create_project(client, case.get("page"))
            REFUSED_OPS.clear()
            attached = [client.post(f"/api/projects/{pid}/images", headers={"X-Owner-Token": token},
                                    content=(HERE / "images" / name).read_bytes()).json()["url"]
                        for name in case.get("images", [])]
            started = time.perf_counter()
            calls_before = time.time()
            with client.websocket_connect(f"/ws/projects/{pid}") as ws:
                ws.send_json({"type": "auth", "token": token})
                ws.receive_json()
                setup_applied = [chat_turn(ws, step).get("applied", 0) for step in case.get("setup", [])]
                reply = chat_turn(ws, case["message"], attached)
            html = with_widget_code(client.get(f"/api/projects/{pid}", headers={"X-Owner-Token": token}).json()["html"])
            problems = judge(case, reply, html, attached)
            if case.get("pages"):
                _, site_page = manager.get(pid).composed()
                names = [page.name for page in site_page.pages or []]
                if len(names) < case["pages"]:
                    problems.append(f"expected {case['pages']} pages, got {names or 'one page'}")
            if case.get("tables"):
                found = {t["name"]: t for t in client.get(f"/api/projects/{pid}/tables",
                                                          headers={"X-Owner-Token": token}).json()}
                problems.extend(table_problems(case["tables"], found))
            if 0 in setup_applied:
                problems.append("a setup step changed nothing, so this case could not be judged")
            seconds = time.perf_counter() - started
            results.append({"id": case["id"], "category": case["category"], "passed": not problems,
                            "problems": problems, "applied": reply.get("applied", 0), "seconds": round(seconds, 1),
                            "setup_applied": setup_applied, "models": models_used(calls_before), "reply": reply.get("text", ""),
                            "refused_ops": [json.dumps(op, ensure_ascii=False)[:300] for op in REFUSED_OPS]})
            mark = "PASS" if not problems else "FAIL"
            print(f"{mark} {case['id']:<28} applied={reply.get('applied', 0):<3} {seconds:5.1f}s "
                  f"[{', '.join(results[-1]['models']) or 'no model'}] "
                  f"{'; '.join(problems)}", flush=True)
    by_category: dict[str, list[bool]] = defaultdict(list)
    for result in results:
        by_category[result["category"]].append(result["passed"])
    print()
    for category, outcomes in by_category.items():
        print(f"{category:<10} {sum(outcomes)}/{len(outcomes)}")
    paid = sorted({m for r in results for m in r["models"] if not is_free(m)})
    if paid:
        print(f"paid models used: {', '.join(paid)}")
    total = sum(r["passed"] for r in results)
    print(f"{'total':<10} {total}/{len(results)}")
    if args.out:
        Path(args.out).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
