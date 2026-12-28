"""Grounded question answering over retrieved document excerpts.

Retrieval is done by `RagService.search`; this module only turns the
retrieved excerpts into an answer. It never calls the model when nothing
was retrieved, so an empty document library can't produce an invented
answer, and it reports which excerpts the answer cites so the caller can
show (and check) the sources behind every claim.
"""

from app.ai.groq_client import ChatClient
from app.observability.tracing import llm_purpose
from app.rag.context_assembly import (
    RAG_SYSTEM_PROMPT,
    build_grounded_user_prompt,
    normalize_citations,
    parse_cited_excerpts,
)
from app.rag.multi_document import documents_used


def answer_from_excerpts(client: ChatClient | None, question: str, excerpts: list[dict]) -> dict:
    base = {
        "question": question,
        "answer": None,
        "excerpts": excerpts,
        "cited_excerpts": [],
        "invalid_citations": [],
        "documents": documents_used(excerpts, []),
    }
    if client is None:
        return {**base, "blocked": True, "blocked_reason": "groq_not_configured", "no_excerpts": False}
    if not excerpts:
        return {**base, "blocked": False, "blocked_reason": None, "no_excerpts": True}

    with llm_purpose("rag.answer"):
        answer = client.complete(RAG_SYSTEM_PROMPT, build_grounded_user_prompt(question, excerpts)).strip()
    answer = normalize_citations(answer)
    valid, invalid = parse_cited_excerpts(answer, len(excerpts))
    return {
        **base,
        "blocked": False,
        "blocked_reason": None,
        "no_excerpts": False,
        "answer": answer,
        "cited_excerpts": valid,
        "invalid_citations": invalid,
        "documents": documents_used(excerpts, valid),
    }
