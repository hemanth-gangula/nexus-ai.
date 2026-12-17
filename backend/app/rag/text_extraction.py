import io

import pandas as pd
import pypdf
from docx import Document as DocxDocument

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".csv"}


class UnsupportedDocumentTypeError(Exception):
    pass


class DocumentParseError(Exception):
    pass


def _extract_pdf(raw_bytes: bytes) -> list[dict]:
    try:
        reader = pypdf.PdfReader(io.BytesIO(raw_bytes))
        return [
            {"page_number": i + 1, "text": page.extract_text() or ""}
            for i, page in enumerate(reader.pages)
        ]
    except Exception as exc:  # noqa: BLE001
        raise DocumentParseError(f"Could not read PDF: {exc}") from exc


def _extract_docx(raw_bytes: bytes) -> list[dict]:
    try:
        doc = DocxDocument(io.BytesIO(raw_bytes))
        text = "\n".join(p.text for p in doc.paragraphs)
    except Exception as exc:  # noqa: BLE001
        raise DocumentParseError(f"Could not read DOCX: {exc}") from exc
    # DOCX has no fixed "pages" concept at the file-format level - treated
    # as one logical page; chunking still splits it into manageable pieces.
    return [{"page_number": 1, "text": text}]


def _extract_txt(raw_bytes: bytes) -> list[dict]:
    try:
        text = raw_bytes.decode("utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        raise DocumentParseError(f"Could not read TXT: {exc}") from exc
    return [{"page_number": 1, "text": text}]


def _extract_csv(raw_bytes: bytes) -> list[dict]:
    try:
        df = pd.read_csv(io.BytesIO(raw_bytes))
    except Exception as exc:  # noqa: BLE001
        raise DocumentParseError(f"Could not read CSV: {exc}") from exc
    # Render as readable text so chunking/embedding treats it like prose
    # rather than needing a separate code path.
    text = df.to_string(index=False)
    return [{"page_number": 1, "text": text}]


def extract_pages(filename: str, raw_bytes: bytes) -> list[dict]:
    lower = filename.lower()
    if lower.endswith(".pdf"):
        pages = _extract_pdf(raw_bytes)
    elif lower.endswith(".docx"):
        pages = _extract_docx(raw_bytes)
    elif lower.endswith(".txt"):
        pages = _extract_txt(raw_bytes)
    elif lower.endswith(".csv"):
        pages = _extract_csv(raw_bytes)
    else:
        raise UnsupportedDocumentTypeError(
            f"'{filename}' has an unsupported extension. Supported: {sorted(SUPPORTED_EXTENSIONS)}"
        )

    if not any(p["text"].strip() for p in pages):
        raise DocumentParseError(f"No extractable text found in '{filename}'")
    return pages
