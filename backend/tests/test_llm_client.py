import asyncio

import httpx
import pytest

from app.config import Settings
from app.llm.client import LLMClient, LLMError, parse_json


def test_parse_json_variants():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Sure! {"a": {"b": "}"}} trailing') == {"a": {"b": "}"}}
    with pytest.raises(LLMError):
        parse_json("no json here")


def _client(handler, **kw):
    cfg = Settings(openrouter_api_key="k", llm_max_retries=3, **kw)
    return LLMClient(cfg, httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def test_retry_on_429_then_success(monkeypatch):
    calls = []

    async def no_sleep(_):
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)

    def handler(request):
        calls.append(request)
        if len(calls) < 2:
            return httpx.Response(429, json={"error": {"message": "slow down"}})
        return httpx.Response(200, json={"model": "m1", "choices": [{"message": {"content": '{"ok": true}'}}]})

    res = asyncio.run(_client(handler).complete("chat", [{"role": "user", "content": "hi"}], use_cache=False))
    assert res.json() == {"ok": True} and res.model == "m1" and len(calls) == 2


def test_invalid_model_is_dropped(monkeypatch):
    import app.config as mod
    monkeypatch.setitem(mod.MODELS, "chat", ["bad/model:free", "openrouter/free"])
    bodies = []

    def handler(request):
        import json
        body = json.loads(request.content)
        bodies.append(body)
        if "models" in body:
            return httpx.Response(400, json={"error": {"code": 400, "message": "bad/model:free is not a valid model ID"}})
        return httpx.Response(200, json={"model": "x", "choices": [{"message": {"content": "{}"}}]})

    res = asyncio.run(_client(handler).complete("chat", [{"role": "user", "content": "hi"}], use_cache=False))
    assert res.model == "x" and bodies[-1]["model"] == "openrouter/free"


def test_disabled_without_key():
    client = LLMClient(Settings(openrouter_api_key=""))
    with pytest.raises(LLMError) as e:
        asyncio.run(client.complete("chat", []))
    assert e.value.code == "ai_disabled"


def test_complete_json_retries_bad_format(monkeypatch):
    replies = iter(["Sure! Here you go: reply=done", '{"reply": "ok"}'])

    def handler(request):
        return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": next(replies)}}]})

    data, res = asyncio.run(_client(handler).complete_json("chat", [{"role": "user", "content": "x"}],
                                                            use_cache=False))
    assert data == {"reply": "ok"}


def test_stream_parses_sse():
    from app.llm.client import StreamInfo
    body = (": OPENROUTER PROCESSING\n\n"
            'data: {"model": "m1", "choices": [{"delta": {"content": "{\\"reply\\": "}}]}\n\n'
            'data: {"model": "m1", "choices": [{"delta": {"content": "\\"hi\\"}"}}]}\n\n'
            "data: [DONE]\n\n")

    def handler(request):
        return httpx.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})

    async def run():
        info = StreamInfo()
        parts = [d async for d in _client(handler).stream("chat", [{"role": "user", "content": "x"}], info)]
        return parts, info

    parts, info = asyncio.run(run())
    assert parts == ['{"reply": ', '"hi"}'] and info.text == '{"reply": "hi"}' and info.model == "m1"
