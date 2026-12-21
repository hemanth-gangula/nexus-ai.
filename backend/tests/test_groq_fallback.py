"""Rate-limit handling and model fallback in GroqChatClient - with a fake
SDK, so no real Groq calls or quota are used."""

from types import SimpleNamespace

import httpx
import pytest
from groq import RateLimitError

from app.ai.groq_client import AIQuotaExceededError, GroqChatClient, format_wait
from app.observability.tracing import LLMTrace, TracingChatClient, llm_purpose


def rate_limited(retry_after: float | None):
    headers = {"retry-after": str(retry_after)} if retry_after is not None else {}
    response = httpx.Response(429, headers=headers, request=httpx.Request("POST", "https://api.groq.com/x"))
    return RateLimitError("rate limited", response=response, body=None)


def ok(text="OK", model=None):
    return SimpleNamespace(
        model=model,
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=2, total_tokens=12),
    )


class FakeSDK:
    """Scripted per-model outcomes: each entry is a response or an exception."""

    def __init__(self, script: dict[str, list]):
        self.script = {m: list(v) for m, v in script.items()}
        self.calls: list[str] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, model, messages, temperature):
        self.calls.append(model)
        outcome = self.script[model].pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class Clock:
    def __init__(self):
        self.now = 1000.0
        self.slept: list[float] = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def make(script, fallbacks=("small",)):
    clock = Clock()
    sdk = FakeSDK(script)
    return GroqChatClient(sdk, "big", list(fallbacks), clock=clock, sleep=clock.sleep), sdk, clock


def test_short_rate_limit_waits_and_retries_same_model():
    client, sdk, clock = make({"big": [rate_limited(1.5), ok("hi")]})
    text, details = client.complete_detailed("s", "u")
    assert text == "hi"
    assert sdk.calls == ["big", "big"]
    assert clock.slept == [1.5]
    assert details["model"] == "big" and details["fallback_from"] is None
    assert details["total_tokens"] == 12


def test_long_rate_limit_falls_back_and_remembers_the_cooldown():
    client, sdk, clock = make({"big": [rate_limited(3600)], "small": [ok("from small"), ok("again")]})
    text, details = client.complete_detailed("s", "u")
    assert text == "from small"
    assert details == {**details, "model": "small", "fallback_from": "big"}
    assert clock.slept == []  # never made the user wait an hour

    # The primary is skipped (not even called) while cooling down...
    client.complete("s", "u")
    assert sdk.calls == ["big", "small", "small"]
    assert client.model_status() == [
        {"model": "big", "role": "primary", "cooldown_seconds": 3600},
        {"model": "small", "role": "fallback", "cooldown_seconds": 0},
    ]

    # ...and used again once the cooldown is over.
    clock.now += 3601
    sdk.script["big"] = [ok("big is back")]
    assert client.complete("s", "u") == "big is back"


def test_all_models_limited_raises_a_clear_error_with_the_soonest_reset():
    client, _, _ = make({"big": [rate_limited(7200)], "small": [rate_limited(600)]})
    with pytest.raises(AIQuotaExceededError) as info:
        client.complete("s", "u")
    assert info.value.retry_after_seconds == 600
    assert "Try again in 10 minutes" in str(info.value)


def test_missing_retry_after_uses_a_default_cooldown():
    client, _, _ = make({"big": [rate_limited(None)], "small": [ok()]})
    client.complete("s", "u")
    assert client.model_status()[0]["cooldown_seconds"] == 60


def test_inline_reasoning_is_stripped():
    client, _, _ = make({"big": [ok("<think>let me think about SQL</think>\nSELECT 1")]})
    assert client.complete("s", "u") == "SELECT 1"


def test_format_wait():
    assert format_wait(30) == "30 seconds"
    assert format_wait(600) == "10 minutes"
    assert format_wait(18 * 3600) == "18 hours"


def test_tracing_records_purpose_model_fallback_and_errors():
    client, _, _ = make({"big": [rate_limited(3600)], "small": [ok("x"), rate_limited(3600)]})
    trace = LLMTrace()
    traced = TracingChatClient(client, trace)
    with llm_purpose("nl_sql.generate_sql"):
        traced.complete("s", "u")
    with llm_purpose("nl_sql.explain"), pytest.raises(AIQuotaExceededError):
        traced.complete("s", "u")
    first, second = trace.calls
    assert (first.purpose, first.model, first.fallback_from, first.status) == ("nl_sql.generate_sql", "small", "big", "ok")
    assert first.total_tokens == 12
    assert (second.purpose, second.status) == ("nl_sql.explain", "error")
    assert "AIQuotaExceededError" in second.error_message


def test_tracing_works_with_simple_clients_without_usage():
    class Plain:
        def complete(self, s, u):
            return "plain"

    trace = LLMTrace()
    assert TracingChatClient(Plain(), trace).complete("s", "u") == "plain"
    assert trace.calls[0].model == "Plain"
    assert trace.calls[0].purpose == "unspecified"
    assert trace.total_tokens is None
