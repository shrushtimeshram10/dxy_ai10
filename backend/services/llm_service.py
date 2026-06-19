"""Unified LLM client — Gemini (preferred) or OpenAI, with cache & quota handling."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from typing import Any

import httpx

from config import settings


def _analysis_cache_stats() -> dict:
    try:
        from services.analysis_cache import get_cache_stats
        return get_cache_stats()
    except Exception:
        return {}


class LLMQuotaExceeded(Exception):
    def __init__(self, retry_after: int = 0, message: str = ""):
        self.retry_after = retry_after
        self.message = message or "API quota exceeded"
        super().__init__(self.message)


class LLMError(Exception):
    pass


_quota_blocked_until: float = 0.0
_response_cache: dict[str, tuple[float, str]] = {}
_last_call_at: float = 0.0
_call_timestamps: list[float] = []


def llm_configured() -> bool:
    return bool(
        settings.gemini_api_key
        or settings.openai_api_key
    )


def llm_provider() -> str:
    if settings.gemini_api_key:
        return "gemini"

    if settings.openai_api_key:
        return "openai"

    return "rules"


def is_quota_blocked() -> bool:
    return time.time() < _quota_blocked_until


def get_llm_status() -> dict[str, Any]:

    blocked_for = max(
        0,
        int(_quota_blocked_until - time.time())
    )

    _prune_call_log()

    return {
        "configured": llm_configured(),
        "provider": llm_provider(),
        "quota_blocked": is_quota_blocked(),
        "quota_retry_in_seconds": blocked_for,
        "calls_last_hour": len(_call_timestamps),
        "calls_hourly_limit": settings.ai_max_calls_per_hour,
        "prompt_cache_entries": len(_response_cache),
        **_analysis_cache_stats(),
    }


def _prune_call_log():

    cutoff = time.time() - 3600

    while (
        _call_timestamps
        and _call_timestamps[0] < cutoff
    ):
        _call_timestamps.pop(0)


def _hourly_limit_reached():

    _prune_call_log()

    return (
        len(_call_timestamps)
        >= settings.ai_max_calls_per_hour
    )


def _record_call():

    _call_timestamps.append(
        time.time()
    )


def _cache_key(prefix: str, text: str):

    digest = hashlib.sha256(
        text.encode()
    ).hexdigest()[:20]

    return f"{prefix}:{digest}"


def _get_cached(key):

    item = _response_cache.get(key)

    if not item:
        return None

    expiry, value = item

    if time.time() > expiry:
        del _response_cache[key]
        return None

    return value


def _set_cached(
    key,
    value,
    ttl_seconds
):

    _response_cache[key] = (
        time.time() + ttl_seconds,
        value
    )


async def _throttle():

    global _last_call_at

    gap = settings.ai_min_call_interval_seconds

    elapsed = (
        time.time()
        - _last_call_at
    )

    if elapsed < gap:
        await asyncio.sleep(
            gap - elapsed
        )

    _last_call_at = time.time()


def _set_quota_block(seconds):

    global _quota_blocked_until

    _quota_blocked_until = (
        time.time()
        + max(seconds, 60)
    )


async def generate_text(
    prompt: str,
    *,
    temperature: float = 0.5,
    max_tokens: int = 500,
    cache_ttl: int | None = None,
    cache_prefix: str = "text",
):

    ttl = (
        cache_ttl
        if cache_ttl is not None
        else settings.ai_analysis_fresh_ttl_seconds
    )

    key = _cache_key(
        cache_prefix,
        prompt
    )

    cached = _get_cached(key)

    if cached:
        return cached


    if is_quota_blocked():

        raise LLMQuotaExceeded(
            int(
                _quota_blocked_until
                - time.time()
            ),
            "Gemini cooldown active"
        )


    if _hourly_limit_reached():

        raise LLMQuotaExceeded(
            settings.ai_quota_cooldown_seconds,
            "Hourly AI limit reached"
        )


    await _throttle()


    if settings.gemini_api_key:

        result = await _gemini_generate(
            prompt,
            temperature,
            max_tokens
        )

    elif settings.openai_api_key:

        result = await _openai_generate(
            prompt,
            temperature,
            max_tokens
        )

    else:

        raise LLMError(
            "No API key configured"
        )


    if ttl > 0:
        _set_cached(
            key,
            result,
            ttl
        )


    _record_call()

    return result



async def generate_json(
    prompt: str,
    *,
    temperature=0.2,
    max_tokens=400,
    cache_ttl=None,
    cache_prefix="json"
):

    text = await generate_text(
        prompt
        + "\nReturn ONLY JSON.",
        temperature=temperature,
        max_tokens=max_tokens,
        cache_ttl=cache_ttl,
        cache_prefix=cache_prefix
    )

    text = text.strip()

    text = re.sub(
        r"^```json|```$",
        "",
        text
    )

    return json.loads(text)



async def _gemini_generate(
    prompt,
    temperature,
    max_tokens
):

    model = (
        settings.gemini_model
        or "gemini-1.5-flash"
    )


    print(
        "Using Gemini model:",
        model
    )
    print("CURRENT MODEL:", settings.gemini_model)
    print("KEY START:", settings.gemini_api_key[:8])


    url = (
        "https://generativelanguage.googleapis.com/"
        f"v1beta/models/{model}:generateContent"
    )


    payload = {

        "contents": [
            {
                "parts": [
                    {
                        "text": prompt
                    }
                ]
            }
        ],

        "generationConfig": {

            "temperature": temperature,

            "maxOutputTokens": max_tokens
        }
    }


    async with httpx.AsyncClient(
        timeout=45
    ) as client:


        response = await client.post(

            url,

            params={
                "key":
                settings.gemini_api_key
            },

            json=payload
        )


    if response.status_code == 429:

        message = _extract_error_message(
            response
        )

        print(
            "Gemini quota error:",
            message
        )

        retry = _parse_retry_after(
            response
        )

        _set_quota_block(
            retry
        )

        raise LLMQuotaExceeded(
            retry,
            message
        )


    if response.status_code != 200:

        raise LLMError(
            _extract_error_message(
                response
            )
        )


    data = response.json()


    return (
        data["candidates"][0]
        ["content"]
        ["parts"][0]
        ["text"]
        .strip()
    )



def _parse_retry_after(response):

    try:

        body = response.json()

        for detail in body.get(
            "error",
            {}
        ).get(
            "details",
            []
        ):

            if detail.get(
                "@type",
                ""
            ).endswith(
                "RetryInfo"
            ):

                return int(
                    float(
                        detail
                        .get(
                            "retryDelay",
                            "60s"
                        )
                        .replace(
                            "s",
                            ""
                        )
                    )
                )

    except Exception:

        pass


    return 60



def _extract_error_message(response):

    try:

        return (
            response.json()
            .get("error", {})
            .get(
                "message",
                response.text
            )
        )

    except Exception:

        return response.text



async def _openai_generate(
    prompt,
    temperature,
    max_tokens
):

    from openai import AsyncOpenAI


    client = AsyncOpenAI(
        api_key=settings.openai_api_key
    )


    result = await client.chat.completions.create(

        model="gpt-4o-mini",

        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ],

        temperature=temperature,

        max_tokens=max_tokens
    )


    return (
        result
        .choices[0]
        .message
        .content
        .strip()
    )
    