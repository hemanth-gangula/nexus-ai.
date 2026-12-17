from collections.abc import Awaitable, Callable
from dataclasses import dataclass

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
