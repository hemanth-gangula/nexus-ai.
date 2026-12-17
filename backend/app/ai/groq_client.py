"""Thin wrapper around the Groq SDK. Every caller takes `client` as a
parameter rather than importing a global - this is what lets the AI
service's logic be unit-tested with a fake client, with zero real network
calls or API keys, while production code paths use the real SDK."""

from functools import lru_cache
from typing import Protocol

from groq import Groq

from app.core.config import get_settings


class ChatClient(Protocol):
    """The minimal shape app/services/ai_service.py depends on - satisfied
    by both the real `groq.Groq` client and any test fake."""

    def complete(self, system_prompt: str, user_prompt: str) -> str: ...


class GroqChatClient:
    def __init__(self, client: Groq, model: str):
        self._client = client
        self._model = model

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        response = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0,
        )
        return response.choices[0].message.content or ""


@lru_cache
def get_chat_client() -> ChatClient | None:
    settings = get_settings()
    if not settings.groq_configured:
        return None
    return GroqChatClient(Groq(api_key=settings.groq_api_key, base_url=settings.groq_api_base), settings.groq_model)
