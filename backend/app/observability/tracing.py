"""LLM call tracing (Module 13).

`TracingChatClient` wraps any `ChatClient` and records one `LLMCallRecord`
per `complete()` call - purpose, model, latency, token usage (when the
provider reports it), and errors - into an in-memory list owned by the
request. The API layer persists those records afterwards, so services
stay unaware of the database and every existing fake client in tests
keeps working unchanged.

The purpose of a call ("nl_sql.generate_sql", "agents.plan", ...) is set
by the calling code with `llm_purpose(...)`, via a context variable, so
the wrapper doesn't have to guess from prompt text.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from app.ai.groq_client import ChatClient

_current_purpose: ContextVar[str] = ContextVar("llm_purpose", default="unspecified")

# Previews keep the trace useful for debugging without storing whole prompts
# (which embed dataset rows) indefinitely.
PREVIEW_CHARS = 500


@contextmanager
def llm_purpose(purpose: str) -> Iterator[None]:
    token = _current_purpose.set(purpose)
    try:
        yield
    finally:
        _current_purpose.reset(token)


@dataclass
class LLMCallRecord:
    purpose: str
    model: str
    latency_ms: int
    status: str  # "ok" | "error"
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    error_message: str | None = None
    response_preview: str | None = None
    fallback_from: str | None = None  # set when a fallback model answered


@dataclass
class LLMTrace:
    calls: list[LLMCallRecord] = field(default_factory=list)

    @property
    def total_tokens(self) -> int | None:
        known = [c.total_tokens for c in self.calls if c.total_tokens is not None]
        return sum(known) if known else None

    def sum_of(self, attr: str) -> int | None:
        known = [getattr(c, attr) for c in self.calls if getattr(c, attr) is not None]
        return sum(known) if known else None


class TracingChatClient:
    def __init__(self, inner: ChatClient, trace: LLMTrace, model: str | None = None):
        self._inner = inner
        self.trace = trace
        self._model = model or getattr(inner, "model", None) or type(inner).__name__

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        started = time.perf_counter()
        purpose = _current_purpose.get()
        try:
            detailed = getattr(self._inner, "complete_detailed", None)
            if detailed is not None:
                text, usage = detailed(system_prompt, user_prompt)
            else:
                text, usage = self._inner.complete(system_prompt, user_prompt), None
        except Exception as exc:
            self.trace.calls.append(
                LLMCallRecord(
                    purpose=purpose,
                    model=self._model,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    status="error",
                    error_message=f"{type(exc).__name__}: {exc}"[:1000],
                )
            )
            raise
        usage = usage or {}
        self.trace.calls.append(
            LLMCallRecord(
                purpose=purpose,
                model=usage.get("model") or self._model,
                fallback_from=usage.get("fallback_from"),
                latency_ms=int((time.perf_counter() - started) * 1000),
                status="ok",
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                total_tokens=usage.get("total_tokens"),
                response_preview=text[:PREVIEW_CHARS],
            )
        )
        return text
