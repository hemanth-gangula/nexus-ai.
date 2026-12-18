from typing import Protocol

import httpx

from app.core.config import get_settings


class N8nTriggerError(Exception):
    pass


class HttpPoster(Protocol):
    """The minimal shape app/services/automation_service.py depends on -
    satisfied by both a real httpx client and any test fake. Mirrors the
    ChatClient injection pattern used for Groq (app/ai/groq_client.py)."""

    async def post(self, url: str, json: dict) -> dict: ...


class HttpxPoster:
    def __init__(self, timeout_seconds: float = 15.0):
        self._timeout = timeout_seconds

    async def post(self, url: str, json: dict) -> dict:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            try:
                response = await client.post(url, json=json)
            except httpx.RequestError as exc:
                raise N8nTriggerError(f"Could not reach n8n at {url}: {exc}") from exc

        if response.status_code >= 400:
            raise N8nTriggerError(f"n8n webhook returned {response.status_code}: {response.text[:500]}")
        try:
            return response.json()
        except ValueError:
            return {"raw_response": response.text}


def get_n8n_poster() -> HttpPoster | None:
    settings = get_settings()
    if not settings.n8n_base_url:
        return None
    return HttpxPoster()


def build_webhook_url(workflow_path: str) -> str:
    settings = get_settings()
    base = settings.n8n_base_url.rstrip("/")
    return f"{base}/webhook/{workflow_path.lstrip('/')}"
