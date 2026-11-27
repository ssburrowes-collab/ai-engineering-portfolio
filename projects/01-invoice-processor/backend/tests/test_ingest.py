import io
import pymupdf
from PIL import Image
import pytest

from invoice_processor.ingest import IngestionError, ingest_invoice_bytes


def _make_pdf(num_pages: int) -> bytes:
    doc = pymupdf.open()
    for i in range(num_pages):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), f"Invoice Page {i + 1}")
    return doc.tobytes()


def _make_png(width: int, height: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def test_ingest_pdf_single_and_multipage() -> None:
    doc = ingest_invoice_bytes("inv.pdf", _make_pdf(2), "application/pdf")
    assert doc.page_count == 2
    assert len(doc.page_png_bytes) == 2
    assert doc.mime_type == "application/pdf"


def test_ingest_rejects_over_5_pages() -> None:
    with pytest.raises(IngestionError) as exc:
        ingest_invoice_bytes("long.pdf", _make_pdf(6), "application/pdf")
    assert exc.value.status_code == 400


def test_ingest_rejects_over_10mb() -> None:
    oversized = b"x" * (10 * 1024 * 1024 + 1)
    with pytest.raises(IngestionError) as exc:
        ingest_invoice_bytes("big.pdf", oversized, "application/pdf")
    assert exc.value.status_code == 413


def test_ingest_rejects_corrupted_bytes_and_bad_mime() -> None:
    with pytest.raises(IngestionError) as exc1:
        ingest_invoice_bytes("fake.pdf", b"not actually a pdf", "application/pdf")
    assert exc1.value.status_code == 400

    with pytest.raises(IngestionError) as exc2:
        ingest_invoice_bytes("fake.png", b"not an image", "image/png")
    assert exc2.value.status_code == 400

    with pytest.raises(IngestionError) as exc3:
        ingest_invoice_bytes("notes.txt", b"hello", "text/plain")
    assert exc3.value.status_code == 400


def test_ingest_resizes_large_image_to_max_1600px() -> None:
    doc = ingest_invoice_bytes("huge.png", _make_png(3200, 1800), "image/png")
    assert doc.page_count == 1
    img = Image.open(io.BytesIO(doc.page_png_bytes[0]))
    assert max(img.size) == 1600
    assert img.size == (1600, 900)


def test_ingest_rejects_encrypted_pdf_and_decompression_bomb(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Secret Invoice")
    encrypted_pdf = doc.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner123",
        user_pw="user123",
    )
    doc.close()
    with pytest.raises(IngestionError) as exc_pdf:
        ingest_invoice_bytes("locked.pdf", encrypted_pdf, "application/pdf")
    assert exc_pdf.value.status_code == 400

    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    with pytest.raises(IngestionError) as exc_img:
        ingest_invoice_bytes("bomb.png", _make_png(100, 100), "image/png")
    assert exc_img.value.status_code == 400
