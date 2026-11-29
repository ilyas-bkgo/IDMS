import argparse
from collections.abc import Iterator
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError


def chunk_page(text: str, max_words: int = 150) -> Iterator[str]:
    """Split one page into passages of up to max_words words."""
    words = text.split()
    for start in range(0, len(words), max_words):
        yield " ".join(words[start : start + max_words])


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect passages from a PDF.")
    parser.add_argument("pdf", type=Path, help="Path to a PDF with selectable text")
    args = parser.parse_args()

    try:
        reader = PdfReader(args.pdf)
        if reader.is_encrypted:
            parser.exit(1, "Cannot inspect an encrypted PDF.\n")

        for page_number, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            if not page_text.strip():
                print(f"{args.pdf.name} | page {page_number} | no text extracted\n")
                continue

            for passage_number, passage in enumerate(chunk_page(page_text), start=1):
                print(f"{args.pdf.name} | page {page_number} | passage {passage_number}")
                print(passage, end="\n\n")
    except (OSError, PdfReadError) as error:
        parser.exit(1, f"Could not read {args.pdf}: {error}\n")


if __name__ == "__main__":
    main()
