"""Document text extraction (PDF/MD/TXT) and configurable chunking strategies."""

from pathlib import Path
import re
from typing import Literal

from pydantic import BaseModel
import pymupdf

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 100

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "application/pdf",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".txt": "text/plain",
}

ALLOWED_MIME_TYPES: set[str] = {
    "application/pdf",
    "text/markdown",
    "text/x-markdown",
    "text/plain",
}

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")


class IngestionError(Exception):
    """Domain error with an HTTP status code for invalid uploaded documents."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class ExtractedPage(BaseModel):
    """Extracted text for a single 1-indexed document page."""

    page_number: int
    text: str


class RawChunk(BaseModel):
    """Unpersisted chunk produced by paragraph or fixed chunking."""

    chunk_index: int
    page_number: int
    section_heading: str | None = None
    char_start: int
    char_end: int
    text: str


def _detect_mime_type(filename: str, content_type: str | None) -> str:
    ext = Path(filename).suffix.lower()
    if ext in ALLOWED_EXTENSIONS:
        if content_type and content_type.lower().split(";")[0].strip() not in (
            *ALLOWED_MIME_TYPES,
            "application/octet-stream",
        ):
            raise IngestionError(400, f"Unsupported content type: {content_type}")
        return ALLOWED_EXTENSIONS[ext]

    if content_type:
        base_ct = content_type.lower().split(";")[0].strip()
        if base_ct in ALLOWED_MIME_TYPES:
            return "text/markdown" if "markdown" in base_ct else base_ct

    raise IngestionError(
        400,
        "Unsupported file type. Upload a text-based PDF (max 100 pages), Markdown (.md), or TXT file.",
    )


def extract_document_pages(
    filename: str, content: bytes, content_type: str | None = None
) -> tuple[str, list[ExtractedPage]]:
    """Validate and extract text pages from PDF, Markdown, or TXT bytes."""
    if not content:
        raise IngestionError(400, "Uploaded file is empty.")
    if len(content) > MAX_FILE_BYTES:
        raise IngestionError(413, "File exceeds the 20 MB upload limit.")

    mime_type = _detect_mime_type(filename, content_type)

    if mime_type == "application/pdf":
        try:
            doc = pymupdf.open(stream=content, filetype="pdf")
        except Exception as exc:
            raise IngestionError(400, f"Could not read PDF file: {exc}") from exc

        try:
            if doc.is_encrypted:
                raise IngestionError(400, "Encrypted PDF files are not supported.")
            page_count = doc.page_count
            if page_count == 0:
                raise IngestionError(400, "PDF file has no pages.")
            if page_count > MAX_PDF_PAGES:
                raise IngestionError(
                    400,
                    f"PDF has {page_count} pages; maximum supported is {MAX_PDF_PAGES}.",
                )
            pages: list[ExtractedPage] = []
            for idx in range(page_count):
                text = doc.load_page(idx).get_text("text").strip()
                pages.append(ExtractedPage(page_number=idx + 1, text=text))
        except IngestionError:
            raise
        except Exception as exc:
            raise IngestionError(400, f"Could not extract text from PDF: {exc}") from exc
        finally:
            doc.close()

        if not any(p.text for p in pages):
            raise IngestionError(
                400,
                "PDF contains no extractable text (scanned image-only PDFs are not supported without OCR).",
            )
        return mime_type, pages

    try:
        decoded = content.decode("utf-8")
    except UnicodeDecodeError:
        decoded = content.decode("latin-1")

    cleaned = decoded.replace("\r\n", "\n").strip()
    if not cleaned:
        raise IngestionError(400, "Uploaded text document is empty.")
    return mime_type, [ExtractedPage(page_number=1, text=cleaned)]


def _chunk_fixed(
    pages: list[ExtractedPage], chunk_size: int, chunk_overlap: int
) -> list[RawChunk]:
    safe_size = max(50, chunk_size)
    safe_overlap = max(0, min(chunk_overlap, safe_size // 2))
    step = max(1, safe_size - safe_overlap)

    chunks: list[RawChunk] = []
    chunk_idx = 0
    for page in pages:
        text = page.text
        if not text:
            continue
        pos = 0
        length = len(text)
        while pos < length:
            end = min(length, pos + safe_size)
            slice_text = text[pos:end].strip()
            if slice_text:
                chunks.append(
                    RawChunk(
                        chunk_index=chunk_idx,
                        page_number=page.page_number,
                        section_heading=None,
                        char_start=pos,
                        char_end=end,
                        text=slice_text,
                    )
                )
                chunk_idx += 1
            if end >= length:
                break
            pos += step
    return chunks


def _chunk_paragraph(
    pages: list[ExtractedPage], chunk_size: int, chunk_overlap: int
) -> list[RawChunk]:
    safe_size = max(50, chunk_size)
    safe_overlap = max(0, min(chunk_overlap, safe_size // 2))

    chunks: list[RawChunk] = []
    chunk_idx = 0
    active_heading: str | None = None

    for page in pages:
        if not page.text:
            continue
        blocks = [b.strip() for b in re.split(r"\n\s*\n", page.text) if b.strip()]
        buf = ""
        buf_start = 0
        cursor = 0
        buf_heading = active_heading

        def flush() -> None:
            nonlocal buf, chunk_idx
            text_out = buf.strip()
            if text_out:
                chunks.append(
                    RawChunk(
                        chunk_index=chunk_idx,
                        page_number=page.page_number,
                        section_heading=buf_heading,
                        char_start=buf_start,
                        char_end=buf_start + len(text_out),
                        text=text_out,
                    )
                )
                chunk_idx += 1
            buf = ""

        for block in blocks:
            first_line = block.splitlines()[0].strip()
            m = _HEADING_RE.match(first_line)
            if m:
                if buf:
                    flush()
                active_heading = m.group(2).strip()
                buf_heading = active_heading
                # Keep heading text with following content
                buf = block
                buf_start = cursor
                cursor += len(block) + 2
                continue

            if not buf:
                buf = block
                buf_start = cursor
                buf_heading = active_heading
            elif len(buf) + 2 + len(block) <= safe_size:
                buf = f"{buf}\n\n{block}"
            else:
                prev = buf
                flush()
                overlap_prefix = prev[-safe_overlap:].strip() if safe_overlap > 0 else ""
                buf = f"{overlap_prefix}\n\n{block}".strip() if overlap_prefix else block
                buf_start = max(0, cursor - len(overlap_prefix))
                buf_heading = active_heading

            while len(buf) > safe_size:
                piece = buf[:safe_size].strip()
                if piece:
                    chunks.append(
                        RawChunk(
                            chunk_index=chunk_idx,
                            page_number=page.page_number,
                            section_heading=buf_heading,
                            char_start=buf_start,
                            char_end=buf_start + len(piece),
                            text=piece,
                        )
                    )
                    chunk_idx += 1
                advance = max(1, safe_size - safe_overlap)
                buf = buf[advance:].strip()
                buf_start += advance

            cursor += len(block) + 2

        if buf:
            flush()

    return chunks


def chunk_pages(
    pages: list[ExtractedPage],
    *,
    strategy: Literal["paragraph", "fixed"] = "paragraph",
    chunk_size: int = 800,
    chunk_overlap: int = 150,
) -> list[RawChunk]:
    """Split extracted document pages into chunks using paragraph or fixed strategy."""
    if strategy == "fixed":
        return _chunk_fixed(pages, chunk_size, chunk_overlap)
    return _chunk_paragraph(pages, chunk_size, chunk_overlap)
