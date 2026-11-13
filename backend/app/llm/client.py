from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import re
import time
from collections import deque
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.config import Settings, settings
from app.llm import cache

log = logging.getLogger("sketch2site.llm")

RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class LLMError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class LLMResult:
    text: str
    model: str
    latency_ms: int
    cached: bool = False

    def json(self) -> dict[str, Any]:
        return parse_json(self.text)


@dataclass
class StreamInfo:
    model: str = ""
    text: str = ""
    chunks: list[str] = field(default_factory=list)


CALL_LOG: deque[dict[str, Any]] = deque(maxlen=200)
JSON_RETRY_NOTE = ("Your last answer to this was not valid JSON. Write the complete JSON object again from the "
                   "beginning, with every edit, and escape any double quote inside a string.")
DAILY_WINDOW_S = 86_400.0
FREE_DAILY_MARK = "free-models-per-day"
RESET_RE = re.compile(r'X-RateLimit-Reset\W+(\d{10,13})', re.IGNORECASE)


def is_free_model(model: str) -> bool:
    return model.endswith(":free") or model == "openrouter/free"


def free_limit_reset(detail: str, now: float | None = None) -> float:
    now = time.time() if now is None else now
    match = RESET_RE.search(detail)
    if match:
        stamp = int(match.group(1))
        stamp = stamp / 1000 if stamp > 10**12 else stamp
        if stamp > now:
            return float(stamp)
    return (int(now // DAILY_WINDOW_S) + 1) * DAILY_WINDOW_S


def parse_json(text: str) -> dict[str, Any]:
    cleaned = re.sub(r"```(?:json)?", "", text).strip()
    start = cleaned.find("{")
    if start < 0:
        raise LLMError("bad_json", "model reply contains no JSON object")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(cleaned)):
        ch = cleaned[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    value = json.loads(cleaned[start:i + 1])
                except json.JSONDecodeError as exc:
                    raise LLMError("bad_json", f"invalid JSON from model: {exc}") from exc
                if not isinstance(value, dict):
                    raise LLMError("bad_json", "expected a JSON object")
                return value
    raise LLMError("bad_json", "unterminated JSON object in model reply")


def _cache_key(task: str, provider: str, models: list[str], messages: list[dict]) -> str:
    raw = json.dumps({"t": task, "p": provider, "m": models, "msg": messages}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


class LLMClient:
    def __init__(self, cfg: Settings = settings, http: httpx.AsyncClient | None = None):
        self.cfg = cfg
        self._http = http
        self._budget: deque[float] = deque()
        self.free_until = 0.0

    def free_limit_until(self) -> float | None:
        return self.free_until if self.free_until > time.time() else None

    def _models(self, task: str) -> list[str]:
        models = list(self.cfg.models_for(task))
        if self.free_limit_until():
            paid = [m for m in models if not is_free_model(m)]
            if paid:
                return paid
        return models

    def _rate_limit_error(self, status: int, detail: str) -> LLMError:
        if status == 429 and FREE_DAILY_MARK in detail:
            self.free_until = free_limit_reset(detail)
            log.warning("free model daily limit reached until %s", time.strftime("%H:%M", time.localtime(self.free_until)))
            return LLMError("free_daily_limit", f"HTTP 429: {detail[:300]}")
        code = "rate_limited" if status == 429 else "provider_error"
        return LLMError(code, f"HTTP {status}: {detail[:300]}")

    @property
    def http(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=self.cfg.llm_timeout_s)
        return self._http

    def _spend_budget(self) -> None:
        now = time.monotonic()
        while self._budget and now - self._budget[0] >= DAILY_WINDOW_S:
            self._budget.popleft()
        if len(self._budget) >= self.cfg.llm_calls_per_day:
            raise LLMError("daily_limit", "the daily AI limit for this server was reached")
        self._budget.append(now)

    async def aclose(self) -> None:
        if self._http is not None:
            await self._http.aclose()

    async def complete_json(self, task: str, messages: list[dict], *, temperature: float = 0.2,
                            max_tokens: int = 4000, use_cache: bool = True) -> tuple[dict[str, Any], LLMResult]:
        models = self._models(task) if self.cfg.ai_available else []
        key = _cache_key(task + ":json", self.cfg.provider, models, messages)
        if use_cache and models:
            hit = await asyncio.to_thread(cache.get, key)
            if hit is not None:
                text, model = hit
                self._record(task, model, 0, True, cached=True)
                return parse_json(text), LLMResult(text=text, model=model, latency_ms=0, cached=True)

        res = await self.complete(task, messages, temperature=temperature, max_tokens=max_tokens,
                                  use_cache=False, json_mode=True)
        try:
            data = parse_json(res.text)
        except LLMError:
            log.warning("invalid JSON from %s, asking again. Reply started with: %r", res.model, res.text[:200])
            retry = messages[:-1] + [{
                **messages[-1],
                "content": f"{messages[-1]['content']}\n\n{JSON_RETRY_NOTE}",
            }]
            res = await self.complete(task, retry, temperature=0.1, max_tokens=max_tokens,
                                      use_cache=False, json_mode=True)
            data = parse_json(res.text)
        if use_cache:
            await asyncio.to_thread(cache.put, key, task, res.text, res.model)
        return data, res

    async def complete(self, task: str, messages: list[dict], *, temperature: float = 0.2,
                       max_tokens: int = 2000, use_cache: bool = True, json_mode: bool = False) -> LLMResult:
        if not self.cfg.ai_available:
            raise LLMError("ai_disabled", "AI is not configured (set OPENROUTER_API_KEY in .env)")
        models = self._models(task)
        key = _cache_key(task, self.cfg.provider, models, messages)

        if use_cache:
            hit = await asyncio.to_thread(cache.get, key)
            if hit is not None:
                text, model = hit
                self._record(task, model, 0, True, cached=True)
                return LLMResult(text=text, model=model, latency_ms=0, cached=True)

        self._spend_budget()
        started = time.perf_counter()
        try:
            if self.cfg.provider == "ollama":
                text, model = await self._ollama(models, messages, temperature, max_tokens, json_mode)
            else:
                text, model = await self._openrouter(models, messages, temperature, max_tokens, json_mode)
        except LLMError as exc:
            self._record(task, ",".join(models), int((time.perf_counter() - started) * 1000), False, error=exc.code)
            raise
        latency = int((time.perf_counter() - started) * 1000)
        self._record(task, model, latency, True)
        if use_cache:
            await asyncio.to_thread(cache.put, key, task, text, model)
        return LLMResult(text=text, model=model, latency_ms=latency)

    async def stream(self, task: str, messages: list[dict], info: StreamInfo, *, temperature: float = 0.3,
                     max_tokens: int = 8000, json_mode: bool = True) -> AsyncIterator[str]:
        if not self.cfg.ai_available:
            raise LLMError("ai_disabled", "AI is not configured (set OPENROUTER_API_KEY in .env)")
        self._spend_budget()
        models = self._models(task)
        body: dict[str, Any] = {"messages": messages, "temperature": temperature,
                                "max_tokens": max_tokens, "stream": True}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if self.cfg.provider == "ollama":
            url, headers = f"{self.cfg.ollama_base_url}/chat/completions", {}
            models = models[:1]
        else:
            url = f"{self.cfg.openrouter_base_url}/chat/completions"
            headers = {"Authorization": f"Bearer {self.cfg.openrouter_api_key}",
                       "HTTP-Referer": "http://localhost:5173", "X-Title": "Sketch2Site"}
            if self.cfg.disable_reasoning:
                body["reasoning"] = {"enabled": False}

        started = time.perf_counter()
        ok = False
        try:
            for position, model in enumerate(models):
                try:
                    async for delta in self._stream_one(url, headers, {**body, "model": model}, info):
                        yield delta
                    break
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    if info.chunks or position == len(models) - 1:
                        raise LLMError("network", f"stream failed: {exc}") from exc
                    log.warning("stream with %s failed before any output (%s), trying the next model", model, exc)
                except LLMError as exc:
                    if info.chunks or position == len(models) - 1:
                        raise
                    log.warning("stream with %s failed before any output (%s), trying the next model", model, exc)
            info.text = "".join(info.chunks)
            ok = bool(info.text.strip())
            if not ok:
                raise LLMError("empty", "model returned an empty reply")
        finally:
            self._record(task, info.model or ",".join(models), int((time.perf_counter() - started) * 1000), ok,
                         error=None if ok else "stream")


    async def _stream_one(self, url: str, headers: dict, body: dict, info: StreamInfo) -> AsyncIterator[str]:
        for _ in range(2):
            retry = False
            async with self.http.stream("POST", url, headers=headers, json=body) as resp:
                if resp.status_code != 200:
                    detail = (await resp.aread()).decode(errors="replace")
                    if "reasoning" in body and "reasoning" in detail[:300].lower():
                        body = {k: v for k, v in body.items() if k != "reasoning"}
                        retry = True
                    else:
                        raise self._rate_limit_error(resp.status_code, detail)
                else:
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            event = json.loads(data)
                        except ValueError:
                            continue
                        if "error" in event:
                            err = event["error"]
                            message = str(err.get("message", err) if isinstance(err, dict) else err)
                            if "reasoning" in body and "reasoning" in message.lower() and not info.chunks:
                                body = {k: v for k, v in body.items() if k != "reasoning"}
                                retry = True
                                break
                            raise LLMError("provider_error", message)
                        info.model = event.get("model") or info.model
                        for choice in event.get("choices") or []:
                            delta = (choice.get("delta") or {}).get("content")
                            if delta:
                                info.chunks.append(delta)
                                yield delta
            if not retry:
                return

    async def _openrouter(self, models: list[str], messages: list[dict], temperature: float,
                          max_tokens: int, json_mode: bool = False) -> tuple[str, str]:
        headers = {
            "Authorization": f"Bearer {self.cfg.openrouter_api_key}",
            "HTTP-Referer": "http://localhost:5173",
            "X-Title": "Sketch2Site",
        }
        url = f"{self.cfg.openrouter_base_url}/chat/completions"
        no_reasoning = self.cfg.disable_reasoning
        while True:
            body: dict[str, Any] = {"messages": messages, "temperature": temperature, "max_tokens": max_tokens}
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            if no_reasoning:
                body["reasoning"] = {"enabled": False}
            if len(models) == 1:
                body["model"] = models[0]
            else:
                body["models"] = models
            try:
                return await self._post_with_retries(url, headers, body)
            except LLMError as exc:
                if no_reasoning and "reasoning" in str(exc).lower():
                    no_reasoning = False
                    continue
                if json_mode and "response_format" in str(exc).lower():
                    json_mode = False
                    continue
                if exc.code == "invalid_model" and len(models) > 1:
                    bad = next((m for m in models if m in str(exc)), models[0])
                    log.warning("dropping unavailable model %s", bad)
                    models = [m for m in models if m != bad]
                    continue
                raise

    async def _ollama(self, models: list[str], messages: list[dict], temperature: float,
                      max_tokens: int, json_mode: bool = False) -> tuple[str, str]:
        url = f"{self.cfg.ollama_base_url}/chat/completions"
        last: LLMError | None = None
        for model in models:
            body: dict[str, Any] = {"model": model, "messages": messages, "temperature": temperature,
                                    "max_tokens": max_tokens}
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            try:
                return await self._post_with_retries(url, {}, body)
            except LLMError as exc:
                last = exc
                log.warning("ollama model %s failed: %s", model, exc)
        raise last or LLMError("no_models", "no models configured")

    async def _post_with_retries(self, url: str, headers: dict, body: dict) -> tuple[str, str]:
        attempts = max(self.cfg.llm_max_retries, 1)
        for attempt in range(attempts):
            delay = min(2 ** attempt + random.random(), 20.0)
            try:
                resp = await self.http.post(url, headers=headers, json=body)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt == attempts - 1:
                    raise LLMError("network", f"request failed: {exc}") from exc
                await asyncio.sleep(delay)
                continue

            if resp.status_code in RETRYABLE_STATUS:
                if attempt == attempts - 1 or FREE_DAILY_MARK in resp.text:
                    raise self._rate_limit_error(resp.status_code, resp.text)
                retry_after = resp.headers.get("retry-after")
                if retry_after and retry_after.isdigit():
                    delay = min(float(retry_after), 20.0)
                await asyncio.sleep(delay)
                continue

            data = self._parse_body(resp)
            if "error" in data:
                err = data["error"] if isinstance(data["error"], dict) else {"message": str(data["error"])}
                msg = str(err.get("message", "unknown error"))
                code = err.get("code")
                status = code if isinstance(code, int) else resp.status_code
                if "model" in msg.lower() and ("valid" in msg.lower() or "not found" in msg.lower() or "no endpoints" in msg.lower()):
                    raise LLMError("invalid_model", msg)
                if status in RETRYABLE_STATUS and attempt < attempts - 1:
                    await asyncio.sleep(delay)
                    continue
                raise LLMError("provider_error", msg)
            if resp.status_code >= 400:
                raise LLMError("provider_error", f"HTTP {resp.status_code}: {resp.text[:300]}")
            try:
                text = data["choices"][0]["message"]["content"] or ""
            except (KeyError, IndexError, TypeError) as exc:
                raise LLMError("bad_response", f"unexpected response shape: {str(data)[:300]}") from exc
            if not text.strip():
                if attempt < attempts - 1:
                    await asyncio.sleep(delay)
                    continue
                raise LLMError("empty", "model returned an empty reply")
            return text, str(data.get("model", body.get("model", "unknown")))
        raise LLMError("provider_error", "retries exhausted")

    @staticmethod
    def _parse_body(resp: httpx.Response) -> dict[str, Any]:
        try:
            data = resp.json()
        except ValueError:
            return {"error": {"message": f"non-JSON response (HTTP {resp.status_code}): {resp.text[:200]}"}}
        return data if isinstance(data, dict) else {"error": {"message": "unexpected response"}}

    @staticmethod
    def _record(task: str, model: str, latency_ms: int, ok: bool, *, cached: bool = False,
                error: str | None = None) -> None:
        entry = {"at": time.time(), "task": task, "model": model, "latency_ms": latency_ms,
                 "ok": ok, "cached": cached, "error": error}
        CALL_LOG.append(entry)
        log.info("llm task=%s model=%s latency=%sms ok=%s cached=%s error=%s",
                 task, model, latency_ms, ok, cached, error)


llm = LLMClient()
