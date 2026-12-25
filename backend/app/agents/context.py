from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import pandas as pd

from app.ai.groq_client import ChatClient


@dataclass
class AgentContext:
    """Bundles the non-serializable dependencies every node needs, kept
    separate from AgentState (which stays a plain, loggable/traceable dict).
    Built per-request in the API layer and closed over by the compiled
    graph's node functions."""

    df: pd.DataFrame | None
    columns: list[dict]
    chat_client: ChatClient | None
    document_search_fn: Callable[[str], Awaitable[dict]]
    # Records a workflow request (pending approval) and returns
    # {"execution_id": ...}. None when the user may not request workflows.
    request_workflow_fn: Callable[[str, dict], Awaitable[dict]] | None = None
    request_blocked_reason: str = field(default="Requesting a workflow needs analyst access.")
