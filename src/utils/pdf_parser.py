import logging
from pathlib import Path

import pdfplumber

logger = logging.getLogger(__name__)


def extract_text_from_cv(cv_path: str | Path) -> str:
    """Extract text from a CV file (supports .md, .txt, and .pdf)."""
    cv_path = Path(cv_path)
    if not cv_path.exists():
        raise FileNotFoundError(f"CV not found at {cv_path}")

    if cv_path.suffix in (".md", ".txt"):
        text = cv_path.read_text(encoding="utf-8")
        logger.info(f"Read {len(text)} characters from {cv_path.name}")
        return text

    if cv_path.suffix == ".pdf":
        return _extract_from_pdf(cv_path)

    raise ValueError(f"Unsupported CV format: {cv_path.suffix}")


def _extract_from_pdf(pdf_path: Path) -> str:
    """Extract all text content from a PDF file."""
    text_parts = []
    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages):
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
            else:
                logger.warning(f"No text extracted from page {i + 1} of {pdf_path}")

    if not text_parts:
        raise ValueError(f"No text could be extracted from {pdf_path}")

    full_text = "\n\n".join(text_parts)
    logger.info(f"Extracted {len(full_text)} characters from {len(text_parts)} pages")
    return full_text
