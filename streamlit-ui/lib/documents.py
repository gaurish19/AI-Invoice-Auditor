"""Turns an original invoice file into PNG page images for the Review page.

PDFs are rasterised on the server instead of embedded in an iframe: browsers such as
Chrome block PDF data URIs inside frames, which left the preview blank.
"""

import fitz  # PyMuPDF

DEFAULT_DPI = 110
MAX_PAGES = 5


def pdf_to_page_images(data: bytes, dpi: int = DEFAULT_DPI, max_pages: int = MAX_PAGES) -> tuple[list[bytes], int]:
    """Return (PNG bytes for up to max_pages pages, total page count)."""
    with fitz.open(stream=data, filetype="pdf") as doc:
        total = doc.page_count
        images = [
            doc.load_page(i).get_pixmap(dpi=dpi).tobytes("png")
            for i in range(min(total, max_pages))
        ]
    return images, total
