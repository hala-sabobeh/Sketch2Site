import json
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


def test_invalid_json_is_requested_again_from_the_start(monkeypatch):
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        content = '{"reply": "half' if len(bodies) == 1 else '{"reply": "whole", "edits": []}'
        return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": content}}]})

    messages = [{"role": "system", "content": "rules"}, {"role": "user", "content": "build it"}]
    data, _ = asyncio.run(_client(handler).complete_json("chat", messages, use_cache=False))
    retry = bodies[1]["messages"]
    assert data == {"reply": "whole", "edits": []}
    assert [m["role"] for m in retry] == ["system", "user"]
    assert retry[-1]["content"].startswith("build it") and "from the beginning" in retry[-1]["content"]
    assert all("half" not in m["content"] for m in retry)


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


async def _drain(client):
    from app.llm.client import StreamInfo

    info = StreamInfo()
    return "".join([d async for d in client.stream("chat", [{"role": "user", "content": "hi"}], info)])


STREAM_OK = 'data: {"model": "m", "choices": [{"delta": {"content": "ok"}}]}\n\ndata: [DONE]\n\n'


def test_stream_turns_reasoning_off_and_names_one_model():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, text=STREAM_OK)

    assert asyncio.run(_drain(_client(handler))) == "ok"
    assert bodies[0]["reasoning"] == {"enabled": False}
    assert bodies[0]["model"] and "models" not in bodies[0]


def test_stream_retries_with_reasoning_when_a_model_requires_it():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if "reasoning" in body:
            return httpx.Response(400, json={"error": {"message": "Reasoning is mandatory for this endpoint"}})
        return httpx.Response(200, text=STREAM_OK)

    assert asyncio.run(_drain(_client(handler))) == "ok"
    assert len(bodies) == 2


def test_complete_retries_with_reasoning_when_a_model_requires_it():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if "reasoning" in body:
            return httpx.Response(400, json={"error": {"message": "Reasoning is mandatory for this endpoint"}})
        return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": "ok"}}]})

    client = _client(handler)
    res = asyncio.run(client.complete("chat", [{"role": "user", "content": "hi"}], use_cache=False))
    assert res.text == "ok" and len(bodies) == 2


def test_stream_moves_to_the_next_model_when_one_fails_before_any_output(monkeypatch):
    import app.config as mod

    monkeypatch.setitem(mod.MODELS, "chat", ["first/model:free", "second/model:free"])
    seen = []

    def handler(request):
        model = json.loads(request.content)["model"]
        seen.append(model)
        if model == "first/model:free":
            return httpx.Response(429, json={"error": {"message": "rate limited"}})
        return httpx.Response(200, text=STREAM_OK)

    assert asyncio.run(_drain(_client(handler))) == "ok"
    assert seen == ["first/model:free", "second/model:free"]


def test_stream_does_not_switch_models_after_output_has_started(monkeypatch):
    import app.config as mod

    monkeypatch.setitem(mod.MODELS, "chat", ["first/model:free", "second/model:free"])
    partial = 'data: {"model": "m", "choices": [{"delta": {"content": "par"}}]}\n\ndata: {"error": {"message": "dropped"}}\n\n'
    seen = []

    def handler(request):
        seen.append(json.loads(request.content)["model"])
        return httpx.Response(200, text=partial)

    with pytest.raises(LLMError):
        asyncio.run(_drain(_client(handler)))
    assert seen == ["first/model:free"]


def test_stream_retries_when_the_reasoning_error_arrives_inside_the_stream():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if "reasoning" in body:
            return httpx.Response(200, text='data: {"error": {"message": "Reasoning is mandatory for this endpoint"}}\n\n')
        return httpx.Response(200, text=STREAM_OK)

    assert asyncio.run(_drain(_client(handler))) == "ok"
    assert len(bodies) == 2


def test_chat_models_prefer_free_and_end_with_a_paid_fallback():
    from app.config import MODELS

    chat = MODELS["chat"]
    assert all(m.endswith(":free") for m in chat[:-1]) and not chat[-1].endswith(":free")


def test_free_daily_limit_skips_free_models_until_it_resets(monkeypatch):
    import time as clock
    from app.llm.client import LLMClient, free_limit_reset
    from app.config import Settings
    detail = ('{"error":{"message":"Rate limit exceeded: free-models-per-day","code":429,'
              '"metadata":{"headers":{"X-RateLimit-Reset":"%d"}}}}' % ((clock.time() + 3600) * 1000))
    client = LLMClient(Settings(openrouter_api_key="k"))
    assert client._models("chat")[0].endswith(":free")
    error = client._rate_limit_error(429, detail)
    assert error.code == "free_daily_limit"
    assert 3500 < client.free_limit_until() - clock.time() < 3700
    assert client._models("chat") == ["deepseek/deepseek-v4-flash"]
    assert client._rate_limit_error(429, "slow down").code == "rate_limited"
    assert free_limit_reset("no header", now=100.0) == 86_400.0
