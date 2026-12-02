"""Convert PDF pages into passages with enough metadata to cite them."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from pypdf import PdfReader

from inspect_pdf import chunk_page

OCR_DOCUMENT_SECONDS = 120


class DocumentError(Exception):
    """A document could not be indexed."""


def ocr_timeout(deadline: float) -> float:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise DocumentError("OCR exceeded the time limit for this PDF.")
    return min(60, remaining)


def ocr_page(path: Path, page: int, deadline: float) -> str:
    # OCR operates on pixels. Render just this page so the page number stays
    # the same and we don't redo extraction on pages with usable text.
    with TemporaryDirectory() as directory:
        image = Path(directory) / "page"
        language = os.getenv("IDMS_OCR_LANG", "eng+fra")
        try:
            subprocess.run(
                ["pdftoppm", "-f", str(page), "-l", str(page), "-r", "200",
                 "-png", "-singlefile", str(path), str(image)],
                capture_output=True, check=True, timeout=ocr_timeout(deadline),
            )
            result = subprocess.run(
                ["tesseract", str(image.with_suffix(".png")), "stdout", "-l", language],
                capture_output=True, check=True, text=True, timeout=ocr_timeout(deadline),
            )
        except FileNotFoundError as error:
            raise DocumentError("Scanned PDFs require pdftoppm and Tesseract on PATH.") from error
        except subprocess.CalledProcessError as error:
            raise DocumentError(
                f"OCR failed on page {page}. Check the PDF and Tesseract language data ({language})."
            ) from error
        except subprocess.TimeoutExpired as error:
            if monotonic() >= deadline:
                raise DocumentError("OCR exceeded the time limit for this PDF.") from error
            raise DocumentError(f"OCR timed out on page {page}.") from error
        return result.stdout


def extract_passages(path: Path) -> tuple[int, list[int], list[tuple[int, str]]]:
    deadline = monotonic() + OCR_DOCUMENT_SECONDS
    with path.open("rb") as source:
        reader = PdfReader(source)
        if reader.is_encrypted:
            raise DocumentError("Password-protected PDFs are unsupported.")
        page_count = len(reader.pages)
        if page_count > 100:
            raise DocumentError("Choose a PDF with at most 100 pages.")

        ocr_pages = []
        passages = []
        for number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            # A truly empty page can be skipped. An image-only page needs OCR.
            # Inline images are also exposed through pypdf's page.images.
            if not text.strip() and len(page.images):
                text = ocr_page(path, number, deadline)
                ocr_pages.append(number)
            passages.extend((number, chunk) for chunk in chunk_page(text))

    if not passages:
        raise DocumentError("No readable text was found in this PDF.")
    return page_count, ocr_pages, passages



def render_preview_page(path: Path, page: int) -> bytes:
    """Render a bounded, local PNG for the in-workspace PDF preview."""
    try:
        result = subprocess.run(
            ["pdftoppm", "-f", str(page), "-l", str(page), "-scale-to", "1400", "-png", "-singlefile", str(path)],
            capture_output=True, check=True, timeout=15,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise DocumentError("Could not render this PDF page.") from error
    if not result.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
        raise DocumentError("Could not render this PDF page.")
    return result.stdout
