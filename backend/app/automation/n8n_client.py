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
    # "Ask the AI agents" answers only after several LLM calls, so allow time.
    def __init__(self, timeout_seconds: float = 90.0):
        self._timeout = timeout_seconds

    async def post(self, url: str, json: dict) -> dict:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            try:
                response = await client.post(url, json=json)
            except httpx.TimeoutException as exc:
                raise N8nTriggerError(f"n8n did not answer within {self._timeout:.0f} seconds ({url}).") from exc
            except httpx.RequestError as exc:
                raise N8nTriggerError(
                    f"n8n isn't reachable at {_base_of(url)}. Start n8n (see workflows/n8n/README.md) and try again."
                ) from exc

        if response.status_code == 404:
            raise N8nTriggerError(
                f"n8n is running, but no active workflow listens on {url}. "
                "Import the workflow from workflows/n8n/ and switch it to Active."
            )
        if response.status_code >= 400:
            raise N8nTriggerError(f"n8n webhook returned {response.status_code}: {response.text[:300]}")
        try:
            return response.json()
        except ValueError:
            return {"raw_response": response.text}


def get_n8n_poster() -> HttpPoster | None:
    settings = get_settings()
    if not settings.n8n_base_url:
        return None
    return HttpxPoster()


def _base_of(url: str) -> str:
    return url.split("/webhook/")[0]


async def check_n8n() -> dict:
    """Whether n8n answers its health endpoint. Never raises."""
    settings = get_settings()
    base = settings.n8n_base_url.rstrip("/")
    if not base:
        return {"configured": False, "reachable": False, "detail": "N8N_BASE_URL is not set."}
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            response = await client.get(f"{base}/healthz")
    except httpx.HTTPError:
        return {"configured": True, "reachable": False, "detail": f"n8n isn't reachable at {base}."}
    if response.status_code >= 400:
        return {"configured": True, "reachable": False, "detail": f"n8n at {base} answered {response.status_code}."}
    return {"configured": True, "reachable": True, "detail": f"Connected to n8n at {base}."}


def build_webhook_url(workflow_path: str) -> str:
    settings = get_settings()
    base = settings.n8n_base_url.rstrip("/")
    return f"{base}/webhook/{workflow_path.lstrip('/')}"
