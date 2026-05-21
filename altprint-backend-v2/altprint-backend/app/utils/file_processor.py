"""
Alt Print – Page Count Detection
Automatically detects page count for uploaded files.
Supports: PDF, DOCX, JPG, PNG
"""

import io
from typing import Optional


def detect_page_count(file_bytes: bytes, filename: str) -> int:
    """
    Detect the number of pages/sheets in an uploaded file.

    - PDF  → uses PyPDF2 (fast) with pdfplumber fallback
    - DOCX → uses python-docx to estimate pages from content
    - JPG/PNG → always 1 page per image

    Returns page count (minimum 1).
    """
    ext = filename.rsplit(".", 1)[-1].lower()

    if ext == "pdf":
        return _count_pdf_pages(file_bytes)
    elif ext == "docx":
        return _count_docx_pages(file_bytes)
    elif ext in ("jpg", "jpeg", "png"):
        return 1
    else:
        return 1


def _count_pdf_pages(file_bytes: bytes) -> int:
    """Count PDF pages using PyPDF2, fallback to pdfplumber."""
    # Try PyPDF2 first (faster)
    try:
        import PyPDF2
        reader = PyPDF2.PdfReader(io.BytesIO(file_bytes))
        count = len(reader.pages)
        if count > 0:
            return count
    except Exception:
        pass

    # Fallback: pdfplumber
    try:
        import pdfplumber
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            count = len(pdf.pages)
            if count > 0:
                return count
    except Exception:
        pass

    return 1


def _count_docx_pages(file_bytes: bytes) -> int:
    """
    Estimate DOCX page count.
    python-docx doesn't expose page count directly (it's a rendered property),
    so we estimate: roughly 500 words per A4 page at standard font size.
    """
    try:
        from docx import Document
        doc = Document(io.BytesIO(file_bytes))

        # Count all text content
        full_text = []
        for para in doc.paragraphs:
            full_text.append(para.text)
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    full_text.append(cell.text)

        total_text = " ".join(full_text)
        word_count = len(total_text.split())

        # Also count explicit page breaks as definite page separators
        page_breaks = total_text.count("\x0c")  # form feed character

        estimated_pages = max(1, (word_count // 500) + page_breaks)
        return estimated_pages
    except Exception:
        return 1


def get_file_metadata(file_bytes: bytes, filename: str) -> dict:
    """
    Extract full metadata from an uploaded file.
    Returns: page_count, file_size_bytes, file_type, mime_type
    """
    ext = filename.rsplit(".", 1)[-1].lower()
    mime_map = {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
    }
    return {
        "page_count": detect_page_count(file_bytes, filename),
        "file_size_bytes": len(file_bytes),
        "file_type": ext,
        "mime_type": mime_map.get(ext, "application/octet-stream"),
    }
