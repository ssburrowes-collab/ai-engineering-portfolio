import pymupdf
import pytest

from document_assistant.chunker import (
    IngestionError,
    chunk_pages,
    extract_document_pages,
)


def _make_text_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_extract_pdf_preserves_page_numbers() -> None:
    pdf = _make_text_pdf(["First page policy details.", "Second page SLA targets."])
    mime, pages = extract_document_pages("handbook.pdf", pdf, "application/pdf")
    assert mime == "application/pdf"
    assert len(pages) == 2
    assert pages[0].page_number == 1 and "First page" in pages[0].text
    assert pages[1].page_number == 2 and "Second page" in pages[1].text


def test_extract_rejects_image_only_encrypted_corrupted_and_oversized() -> None:
    # Image-only / blank PDF with zero extractable text
    blank_pdf = _make_text_pdf([""])
    with pytest.raises(IngestionError) as exc_blank:
        extract_document_pages("scan.pdf", blank_pdf, "application/pdf")
    assert exc_blank.value.status_code == 400

    # Encrypted PDF
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Secret")
    enc = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="u")
    doc.close()
    with pytest.raises(IngestionError) as exc_enc:
        extract_document_pages("locked.pdf", enc, "application/pdf")
    assert exc_enc.value.status_code == 400

    # Corrupted PDF
    with pytest.raises(IngestionError) as exc_bad:
        extract_document_pages("bad.pdf", b"not a pdf", "application/pdf")
    assert exc_bad.value.status_code == 400

    # > 20 MB
    with pytest.raises(IngestionError) as exc_big:
        extract_document_pages("huge.txt", b"a" * (20 * 1024 * 1024 + 1), "text/plain")
    assert exc_big.value.status_code == 413

    # > 100 pages
    long_pdf = _make_text_pdf([f"Page {i}" for i in range(101)])
    with pytest.raises(IngestionError) as exc_pages:
        extract_document_pages("long.pdf", long_pdf, "application/pdf")
    assert exc_pages.value.status_code == 400

    # Unsupported MIME
    with pytest.raises(IngestionError) as exc_mime:
        extract_document_pages("image.png", b"png", "image/png")
    assert exc_mime.value.status_code == 400


def test_paragraph_chunker_preserves_markdown_headings() -> None:
    md = (
        "# PTO Policy\n\n"
        "Full-time employees accrue 20 days of PTO per year.\n\n"
        "## Carryover Rules\n\n"
        "Up to 5 unused days roll over into Q1.\n"
    )
    mime, pages = extract_document_pages("pto.md", md.encode("utf-8"), "text/markdown")
    assert mime == "text/markdown"
    chunks = chunk_pages(pages, strategy="paragraph", chunk_size=90, chunk_overlap=20)
    assert len(chunks) >= 2
    headings = [c.section_heading for c in chunks]
    assert "PTO Policy" in headings
    assert "Carryover Rules" in headings


def test_fixed_chunker_slides_and_clamps_overlap() -> None:
    _, pages = extract_document_pages("notes.txt", ("word " * 100).encode("utf-8"), "text/plain")
    chunks = chunk_pages(pages, strategy="fixed", chunk_size=100, chunk_overlap=120)
    assert len(chunks) > 1
    assert all(len(c.text) <= 100 for c in chunks)
