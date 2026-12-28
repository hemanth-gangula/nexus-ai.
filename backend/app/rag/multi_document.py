"""Answers that draw on several documents.

Plain top-k retrieval lets one long document take every slot: asked how
2024 revenue compared with the budget, the five best passages may all come
from the annual report, and the budget never reaches the model. Here each
document that is relevant to the question keeps at least its best passage,
and the remaining slots go to the best passages overall.

A document counts as relevant when its best passage has a positive
cross-encoder score (ms-marco logits: relevant passages score above 0,
unrelated ones far below), or, without a reranker, when its best passage
ranks within twice the number of slots. Documents the person picked
explicitly always count, as long as they have any text.
"""

RELEVANT_RERANK_SCORE = 0.0


def select_excerpts(ranked: list[dict], top_k: int, required_documents: set[str] | None = None) -> list[dict]:
    """The top_k passages to answer from, best first, with each relevant
    document represented. `ranked` is best first; `required_documents` are
    document ids the person chose, each kept if any passage of it is in
    `ranked`."""
    if top_k <= 0 or not ranked:
        return []
    required = required_documents or set()

    best_per_document: dict[str, tuple[int, dict]] = {}
    for position, chunk in enumerate(ranked):
        best_per_document.setdefault(chunk["document_id"], (position, chunk))

    def relevant(document_id: str, position: int, chunk: dict) -> bool:
        if document_id in required:
            return True
        if chunk.get("rerank_score") is not None:
            return chunk["rerank_score"] > RELEVANT_RERANK_SCORE
        return position < top_k * 2

    reserved = [
        chunk
        for document_id, (position, chunk) in best_per_document.items()
        if relevant(document_id, position, chunk)
    ][:top_k]  # already in rank order, so the strongest documents win if there are more than top_k

    chosen = {id(c) for c in reserved}
    for chunk in ranked:
        if len(chosen) >= top_k:
            break
        chosen.add(id(chunk))
    # Back in rank order, so excerpt [1] is still the best passage.
    return [c for c in ranked if id(c) in chosen]


def missing_documents(ranked: list[dict], document_ids: set[str]) -> set[str]:
    """Chosen documents with no passage among the ranked candidates."""
    return document_ids - {c["document_id"] for c in ranked}


def documents_used(excerpts: list[dict], cited: list[int]) -> list[dict]:
    """Per document, which excerpt numbers came from it and which of those
    the answer cites, in the order the documents first appear."""
    cited_set = set(cited)
    by_document: dict[str, dict] = {}
    for number, chunk in enumerate(excerpts, start=1):
        entry = by_document.setdefault(
            chunk["document_id"],
            {"document_id": chunk["document_id"], "document_name": chunk["document_name"], "excerpts": [], "cited": []},
        )
        entry["excerpts"].append(number)
        if number in cited_set:
            entry["cited"].append(number)
    return list(by_document.values())
