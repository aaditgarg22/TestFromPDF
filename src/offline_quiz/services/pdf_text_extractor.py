"""Text-only PDF extraction with page references and clear failure states."""

from pathlib import Path

import pymupdf

from offline_quiz.data.models import (
    ExtractedPage,
    PdfExtractionStatus,
    PdfTextExtraction,
)


class PdfTextError(Exception):
    """Base class for expected PDF extraction failures."""


class InvalidPdfError(PdfTextError):
    """Raised when a selected file is not a readable PDF."""


class PasswordProtectedPdfError(PdfTextError):
    """Raised when a PDF requires a password to read its text."""


def extract_pdf_text(path: str | Path) -> PdfTextExtraction:
    """Extract selectable text from each page; never perform OCR."""
    try:
        document = pymupdf.open(path)
    except (pymupdf.FileDataError, RuntimeError, ValueError) as error:
        raise InvalidPdfError(
            "This file is not a readable PDF. Choose a valid .pdf file."
        ) from error

    try:
        if not document.is_pdf:
            raise InvalidPdfError(
                "This file is not a readable PDF. Choose a valid .pdf file."
            )
        if document.needs_pass:
            raise PasswordProtectedPdfError(
                "This PDF is password-protected and cannot be read yet."
            )

        pages = tuple(
            ExtractedPage(page_number=index + 1, text=page.get_text("text").strip())
            for index, page in enumerate(document)
        )
    except (pymupdf.FileDataError, RuntimeError, ValueError) as error:
        raise InvalidPdfError(
            "Text could not be extracted from this PDF."
        ) from error
    finally:
        document.close()

    text_page_count = sum(bool(page.text.strip()) for page in pages)
    if not text_page_count:
        message = (
            "This PDF has no pages."
            if not pages
            else (
                "No selectable text was found. Scanned or image-only PDFs "
                "are not supported."
            )
        )
        return PdfTextExtraction(
            status=PdfExtractionStatus.NO_TEXT,
            pages=pages,
            page_count=len(pages),
            text_page_count=0,
            message=message,
        )

    return PdfTextExtraction(
        status=PdfExtractionStatus.EXTRACTED,
        pages=pages,
        page_count=len(pages),
        text_page_count=text_page_count,
        message="Selectable text extracted; questions still need review.",
    )
