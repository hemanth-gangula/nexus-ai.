import pytest

from app.rag.chunking import chunk_pages


def test_short_page_becomes_a_single_chunk():
    pages = [{"page_number": 1, "text": "short text"}]
    chunks = chunk_pages(pages, chunk_size=800, overlap=120)
    assert len(chunks) == 1
    assert chunks[0]["text"] == "short text"
    assert chunks[0]["page_number"] == 1
    assert chunks[0]["chunk_index"] == 0


def test_long_page_splits_into_overlapping_chunks():
    text = "word " * 500  # 2500 chars, well over chunk_size
    pages = [{"page_number": 1, "text": text}]
    chunks = chunk_pages(pages, chunk_size=800, overlap=120)
    assert len(chunks) > 1
    assert all(c["page_number"] == 1 for c in chunks)
    # chunk_index must increment contiguously starting at 0
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))


def test_page_number_is_preserved_across_multiple_pages():
    pages = [
        {"page_number": 1, "text": "first page content"},
        {"page_number": 2, "text": "second page content"},
    ]
    chunks = chunk_pages(pages, chunk_size=800, overlap=120)
    assert [c["page_number"] for c in chunks] == [1, 2]


def test_empty_page_produces_no_chunks():
    pages = [{"page_number": 1, "text": "   "}]
    chunks = chunk_pages(pages, chunk_size=800, overlap=120)
    assert chunks == []


def test_rejects_overlap_not_smaller_than_chunk_size():
    with pytest.raises(ValueError):
        chunk_pages([{"page_number": 1, "text": "x"}], chunk_size=100, overlap=100)
