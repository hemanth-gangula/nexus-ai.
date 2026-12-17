def chunk_pages(pages: list[dict], chunk_size: int = 800, overlap: int = 120) -> list[dict]:
    """Splits each page's text into overlapping character-window chunks,
    carrying the source page number through so citations can point back
    to a specific page, not just a document."""
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")

    chunks = []
    chunk_index = 0
    step = chunk_size - overlap

    for page in pages:
        text = page["text"].strip()
        if not text:
            continue

        if len(text) <= chunk_size:
            chunks.append({"text": text, "page_number": page["page_number"], "chunk_index": chunk_index})
            chunk_index += 1
            continue

        start = 0
        while start < len(text):
            piece = text[start : start + chunk_size].strip()
            if piece:
                chunks.append(
                    {"text": piece, "page_number": page["page_number"], "chunk_index": chunk_index}
                )
                chunk_index += 1
            start += step

    return chunks
