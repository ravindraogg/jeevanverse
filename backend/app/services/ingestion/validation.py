import io
from pathlib import Path

import fitz
from PIL import Image, UnidentifiedImageError

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 50
MAX_IMAGE_PIXELS = 40_000_000
MAX_PDF_PAGE_PIXELS = 30_000_000
MAX_FILENAME_LENGTH = 200


class InvalidDocumentError(ValueError):
    pass


ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
ALLOWED_MIME_TYPES = {"application/pdf", "image/jpeg", "image/png"}
GENERIC_MIME_TYPES = {"application/octet-stream", "binary/octet-stream"}

_ARCHIVE_SIGNATURES = (
    b"PK\x03\x04",
    b"PK\x05\x06",
    b"PK\x07\x08",
    b"7z\xbc\xaf'\x1c",
    b"Rar!\x1a\x07",
    b"\x1f\x8b",
    b"BZh",
    b"\xfd7zXZ\x00",
)


def sanitize_filename(original: str | None, default: str = "upload.bin") -> str:
    raw = (original or "").replace("\\", "/").split("/")[-1].strip()
    cleaned = "".join(ch for ch in raw if 32 <= ord(ch) < 127 and ch not in {'"', "'", ";", "`"})
    cleaned = cleaned.strip(". ")
    if not cleaned:
        return default
    if len(cleaned) > MAX_FILENAME_LENGTH:
        stem, dot, ext = cleaned.rpartition(".")
        if dot and len(ext) <= 10:
            cleaned = stem[: MAX_FILENAME_LENGTH - len(ext) - 1] + "." + ext
        else:
            cleaned = cleaned[:MAX_FILENAME_LENGTH]
    return cleaned


def detect_document_type(data: bytes) -> tuple[str, str]:
    if not data:
        raise InvalidDocumentError("Document is empty")
    if data.startswith(_ARCHIVE_SIGNATURES):
        raise InvalidDocumentError("Archive files are not allowed")
    if data.startswith(b"%PDF-"):
        return "application/pdf", ".pdf"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", ".png"
    raise InvalidDocumentError("Unsupported or unrecognised document signature")


def _validate_pdf(data: bytes) -> None:
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise InvalidDocumentError("Invalid or corrupt PDF document") from exc
    try:
        if doc.needs_pass:
            raise InvalidDocumentError("Encrypted PDF documents are not supported")
        if doc.page_count < 1:
            raise InvalidDocumentError("PDF contains no pages")
        if doc.page_count > MAX_PDF_PAGES:
            raise InvalidDocumentError(f"PDF exceeds maximum of {MAX_PDF_PAGES} pages")
        try:
            if doc.embfile_count() > 0:
                raise InvalidDocumentError("PDF embedded file attachments are not allowed")
        except InvalidDocumentError:
            raise
        except Exception:
            pass
        for page in doc:
            rect = page.rect
            if rect.width <= 0 or rect.height <= 0:
                raise InvalidDocumentError("PDF contains an empty page")
            pixel_estimate = (rect.width / 72 * 150) * (rect.height / 72 * 150)
            if pixel_estimate > MAX_PDF_PAGE_PIXELS:
                raise InvalidDocumentError("PDF page dimensions exceed safe rendering limits")
    finally:
        doc.close()


def _validate_image(data: bytes, expected_format: str) -> None:
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format != expected_format:
                raise InvalidDocumentError("Image signature does not match decoded format")
            frames = getattr(probe, "n_frames", 1)
            if frames != 1:
                raise InvalidDocumentError("Animated or multi-frame images are not supported")
            width, height = probe.size
            if width <= 0 or height <= 0:
                raise InvalidDocumentError("Image has invalid dimensions")
            if width * height > MAX_IMAGE_PIXELS:
                raise InvalidDocumentError("Image dimensions exceed safe decoding limits")
            probe.verify()
        with Image.open(io.BytesIO(data)) as decoded:
            decoded.load()
    except InvalidDocumentError:
        raise
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, ValueError) as exc:
        raise InvalidDocumentError("Invalid or unsafe image document") from exc


def validate_document_bytes(
    data: bytes,
    *,
    filename: str | None = None,
    declared_content_type: str | None = None,
    max_bytes: int = MAX_UPLOAD_BYTES,
) -> tuple[str, str]:
    """Validate size, filename extension, MIME, magic bytes and safe decoding.

    Returns ``(safe_filename, detected_content_type)``. The filename is metadata
    only and is never used to build a storage path.
    """
    if len(data) > max_bytes:
        raise InvalidDocumentError(f"File exceeds maximum allowed size of {max_bytes} bytes")
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise InvalidDocumentError("Unsupported file extension; allowed: .pdf, .jpg, .jpeg, .png")
    detected_type, detected_ext = detect_document_type(data)
    declared = (declared_content_type or "").split(";")[0].strip().lower()
    if declared and declared not in ALLOWED_MIME_TYPES and declared not in GENERIC_MIME_TYPES:
        raise InvalidDocumentError("Unsupported declared content type")
    if declared in ALLOWED_MIME_TYPES and declared != detected_type:
        raise InvalidDocumentError("Declared content type does not match file signature")
    if detected_type == "application/pdf":
        if ext != ".pdf":
            raise InvalidDocumentError("File extension does not match PDF signature")
        _validate_pdf(data)
    elif detected_type == "image/jpeg":
        if ext not in {".jpg", ".jpeg"}:
            raise InvalidDocumentError("File extension does not match JPEG signature")
        _validate_image(data, "JPEG")
    elif detected_type == "image/png":
        if ext != ".png":
            raise InvalidDocumentError("File extension does not match PNG signature")
        _validate_image(data, "PNG")
    else:  # defensive: detect_document_type only returns allowed types
        raise InvalidDocumentError("Unsupported document type")
    _ = detected_ext
    return safe_name, detected_type
