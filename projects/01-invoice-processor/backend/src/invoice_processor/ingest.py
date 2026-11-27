"""Document validation and normalization of PDFs and images to bounded PNG pages."""

import io
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
import pymupdf
from pydantic import BaseModel

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 5
PDF_RENDER_DPI = 150
MAX_IMAGE_EDGE_PX = 1600

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

ALLOWED_MIME_TYPES: set[str] = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
}


class IngestionError(Exception):
    """Domain error with an HTTP status code for invalid uploaded files."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class IngestedDocument(BaseModel):
    """Normalized page images ready for vision extraction and storage."""

    filename: str
    mime_type: str
    page_count: int
    page_png_bytes: list[bytes]


def _normalize_image_to_png(img: Image.Image) -> bytes:
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGB")
    elif img.mode == "RGBA":
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[3])
        img = bg

    longest = max(img.size)
    if longest > MAX_IMAGE_EDGE_PX:
        scale = MAX_IMAGE_EDGE_PX / float(longest)
        new_size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
        img = img.resize(new_size, Image.Resampling.LANCZOS)

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def _detect_mime_type(filename: str, content_type: str | None) -> str:
    ext = Path(filename).suffix.lower()
    if ext in ALLOWED_EXTENSIONS:
        if content_type and content_type.lower() not in (
            *ALLOWED_MIME_TYPES,
            "application/octet-stream",
        ):
            raise IngestionError(400, f"Unsupported content type: {content_type}")
        return ALLOWED_EXTENSIONS[ext]

    if content_type and content_type.lower() in ALLOWED_MIME_TYPES:
        return "image/jpeg" if content_type.lower() == "image/jpg" else content_type.lower()

    raise IngestionError(
        400,
        "Unsupported file type. Upload a PDF (max 5 pages) or PNG/JPG/WEBP image.",
    )


def ingest_invoice_bytes(
    filename: str, content: bytes, content_type: str | None = None
) -> IngestedDocument:
    """Validate file size, type, page limit, and render pages to <=1600px PNGs."""
    if not content:
        raise IngestionError(400, "Uploaded file is empty.")
    if len(content) > MAX_FILE_BYTES:
        raise IngestionError(413, "File exceeds the 10 MB upload limit.")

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
                    400, f"PDF has {page_count} pages; maximum supported is {MAX_PDF_PAGES}."
                )
            zoom = PDF_RENDER_DPI / 72.0
            matrix = pymupdf.Matrix(zoom, zoom)
            pages: list[bytes] = []
            for idx in range(page_count):
                pix = doc.load_page(idx).get_pixmap(matrix=matrix, alpha=False)
                pil_img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                pages.append(_normalize_image_to_png(pil_img))
        except IngestionError:
            raise
        except Exception as exc:
            raise IngestionError(400, f"Could not render PDF file: {exc}") from exc
        finally:
            doc.close()

        return IngestedDocument(
            filename=filename,
            mime_type=mime_type,
            page_count=page_count,
            page_png_bytes=pages,
        )

    try:
        with Image.open(io.BytesIO(content)) as img:
            img.load()
            png_bytes = _normalize_image_to_png(img)
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        ValueError,
        EOFError,
        SyntaxError,
    ) as exc:
        raise IngestionError(400, f"Could not decode image file: {exc}") from exc

    return IngestedDocument(
        filename=filename,
        mime_type=mime_type,
        page_count=1,
        page_png_bytes=[png_bytes],
    )


def save_rendered_pages(
    uploads_dir: Path,
    invoice_id: str,
    original_filename: str,
    original_bytes: bytes,
    page_png_bytes: list[bytes],
) -> list[Path]:
    """Persist the uploaded source file and numbered page PNGs on disk."""
    target_dir = uploads_dir / invoice_id
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(original_filename).name or "invoice"
    (target_dir / f"source_{safe_name}").write_bytes(original_bytes)

    paths: list[Path] = []
    for idx, png in enumerate(page_png_bytes, start=1):
        p = target_dir / f"page_{idx}.png"
        p.write_bytes(png)
        paths.append(p)
    return paths
