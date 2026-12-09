from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PyPdfError


def extract_pdf_lines(raw: bytes):
    """Return page/line/passages and any image-only pages."""
    reader = PdfReader(BytesIO(raw))
    if reader.is_encrypted:
        raise ValueError("encrypted PDF requires an unlocked copy")
    lines = []
    scans = []
    for page_number, page in enumerate(reader.pages, 1):
        text = page.extract_text()
        if not text.strip() and len(page.images):
            scans.append(page_number)
        lines.extend(
            (page_number, line_number, passage)
            for line_number, passage in enumerate(text.splitlines(), 1)
        )
    return lines, scans, len(reader.pages)


PDF_ERRORS = (PyPdfError, ValueError, TypeError, KeyError, OSError, NotImplementedError)
