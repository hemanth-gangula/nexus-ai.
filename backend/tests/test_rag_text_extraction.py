import io

import pytest
from docx import Document as DocxDocument

from app.rag.text_extraction import DocumentParseError, UnsupportedDocumentTypeError, extract_pages


def test_extract_txt():
    pages = extract_pages("notes.txt", b"hello world\nsecond line")
    assert len(pages) == 1
    assert "hello world" in pages[0]["text"]
    assert pages[0]["page_number"] == 1


def test_extract_csv_renders_as_readable_text():
    pages = extract_pages("data.csv", b"region,revenue\nEast,100\nWest,200\n")
    assert "East" in pages[0]["text"]
    assert "revenue" in pages[0]["text"]


def test_extract_docx():
    buffer = io.BytesIO()
    doc = DocxDocument()
    doc.add_paragraph("This is a test paragraph.")
    doc.add_paragraph("Second paragraph with more content.")
    doc.save(buffer)

    pages = extract_pages("report.docx", buffer.getvalue())
    assert "test paragraph" in pages[0]["text"]
    assert "Second paragraph" in pages[0]["text"]


def test_rejects_unsupported_extension():
    with pytest.raises(UnsupportedDocumentTypeError):
        extract_pages("archive.zip", b"PK\x03\x04")


def test_rejects_empty_text():
    with pytest.raises(DocumentParseError):
        extract_pages("empty.txt", b"   \n  \n")


def test_rejects_corrupt_docx():
    with pytest.raises(DocumentParseError):
        extract_pages("broken.docx", b"not a real docx file")
