"""Thin wrapper around the Groq SDK. Every caller takes `client` as a
parameter rather than importing a global - this is what lets the AI
service's logic be unit-tested with a fake client, with zero real network
calls or API keys, while production code paths use the real SDK.

Rate limits and model fallback (added with Module 13): Groq limits each
model separately (on the free plan: 100 requests/day and 8,000
tokens/minute per model). On a 429 the client:
- waits and retries the same model once if Groq says the wait is short
  (the per-minute token window), otherwise
- puts that model on cooldown until Groq's `retry-after` and moves on to
  the next model in `GROQ_FALLBACK_MODELS`,
- raises `AIQuotaExceededError` (shown to users as "AI limit reached, try
  again in ...") when every model is cooling down.
The model that actually answered is returned with the usage, so the
observability trace records every fallback.
"""

import re
import threading
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Protocol

from groq import APIConnectionError, Groq, InternalServerError, RateLimitError

from app.core.config import get_settings

# Waits up to this long are served by retrying the same model; longer ones
# (a daily quota) switch to the next model instead of making the user wait.
SHORT_WAIT_LIMIT_SECONDS = 5.0
DEFAULT_COOLDOWN_SECONDS = 60.0
_THINK_BLOCK = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)


class ChatClient(Protocol):
    """The minimal shape app/services/ai_service.py depends on - satisfied
    by both the real `groq.Groq` client and any test fake."""

    def complete(self, system_prompt: str, user_prompt: str) -> str: ...


class AIQuotaExceededError(RuntimeError):
    """Every configured model is rate-limited right now."""

    def __init__(self, retry_after_seconds: float | None, models: list[str]):
        self.retry_after_seconds = retry_after_seconds
        self.models = models
        wait = f" Try again in {format_wait(retry_after_seconds)}." if retry_after_seconds else ""
        super().__init__(f"The AI usage limit has been reached for every configured model.{wait}")


def format_wait(seconds: float | None) -> str:
    if seconds is None:
        return "a while"
    seconds = int(round(seconds))
    if seconds < 90:
        return f"{max(seconds, 1)} seconds"
    if seconds < 90 * 60:
        return f"{round(seconds / 60)} minutes"
    return f"{round(seconds / 3600, 1):g} hours"


def _retry_after_seconds(exc: RateLimitError) -> float | None:
    try:
        value = exc.response.headers.get("retry-after")
        return float(value) if value is not None else None
    except (AttributeError, TypeError, ValueError):
        return None


class GroqChatClient:
    def __init__(
        self,
        client: Groq,
        model: str,
        fallback_models: list[str] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._client = client
        self._models = list(dict.fromkeys([model, *(fallback_models or [])]))
        self._clock = clock
        self._sleep = sleep
        # Shared across requests (this client is a process-wide singleton), so
        # once a model's daily quota is gone nobody waits on it again.
        self._cooldown_until: dict[str, float] = {}
        self._lock = threading.Lock()

    @property
    def model(self) -> str:
        return self._models[0]

    @property
    def models(self) -> list[str]:
        return list(self._models)

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        return self.complete_detailed(system_prompt, user_prompt)[0]

    def model_status(self) -> list[dict]:
        """Each configured model and how long it is still rate-limited (0 = available)."""
        with self._lock:
            now = self._clock()
            return [
                {
                    "model": m,
                    "role": "primary" if i == 0 else "fallback",
                    "cooldown_seconds": max(0, round(self._cooldown_until.get(m, 0) - now)),
                }
                for i, m in enumerate(self._models)
            ]

    def _create(self, model: str, system_prompt: str, user_prompt: str):
        return self._client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0,
        )

    def _cool_down(self, model: str, seconds: float | None) -> None:
        with self._lock:
            self._cooldown_until[model] = self._clock() + (seconds or DEFAULT_COOLDOWN_SECONDS)

    def complete_detailed(self, system_prompt: str, user_prompt: str) -> tuple[str, dict]:
        """Like `complete`, plus usage and which model answered. Returned rather
        than stored on `self`, because this client is shared by concurrent
        requests."""
        for model in self._models:
            with self._lock:
                if self._cooldown_until.get(model, 0) > self._clock():
                    continue
            for attempt in range(2):
                try:
                    response = self._create(model, system_prompt, user_prompt)
                except RateLimitError as exc:
                    wait = _retry_after_seconds(exc)
                    if attempt == 0 and wait is not None and wait <= SHORT_WAIT_LIMIT_SECONDS:
                        self._sleep(wait)
                        continue
                    self._cool_down(model, wait)
                    break
                except (APIConnectionError, InternalServerError):
                    if attempt == 0:  # one quick retry on transient network/5xx errors
                        self._sleep(0.5)
                        continue
                    raise
                return self._parse(response, model)

        with self._lock:
            now = self._clock()
            pending = [until - now for until in self._cooldown_until.values() if until > now]
        raise AIQuotaExceededError(min(pending) if pending else None, self.models)

    def _parse(self, response, model: str) -> tuple[str, dict]:
        text = response.choices[0].message.content or ""
        # Some fallback models (e.g. Qwen) can inline their reasoning.
        text = _THINK_BLOCK.sub("", text).strip()
        usage = response.usage
        details: dict = {
            "model": getattr(response, "model", None) or model,
            "fallback_from": self.model if model != self.model else None,
        }
        if usage is not None:
            details.update(
                prompt_tokens=usage.prompt_tokens,
                completion_tokens=usage.completion_tokens,
                total_tokens=usage.total_tokens,
            )
        return text, details


@lru_cache
def get_chat_client() -> ChatClient | None:
    settings = get_settings()
    if not settings.groq_configured:
        return None
    # Retries are handled above (rate-limit aware), not by the SDK, whose
    # default backoff silently made a rate-limited request take ~14s.
    sdk = Groq(api_key=settings.groq_api_key, base_url=settings.groq_api_base, max_retries=0)
    return GroqChatClient(sdk, settings.groq_model, settings.groq_fallback_models_list)
