"""Strict validation for files uploaded through the admin panel."""

import warnings
from io import BytesIO
from pathlib import PurePath

from PIL import Image, UnidentifiedImageError
from starlette.datastructures import UploadFile  # what request.form() returns

ALLOWED_IMAGE_FORMATS = frozenset({"JPEG", "PNG", "WEBP", "GIF"})
MAX_IMAGE_PIXELS = 40_000_000  # ~40 MP, plenty for a portfolio image

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


class UploadError(ValueError):
    pass


def has_file(value: object) -> bool:
    return isinstance(value, UploadFile) and bool(value.filename)


async def read_limited(upload: UploadFile, max_bytes: int) -> bytes:
    data = await upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        msg = f"File is too large (max {max_bytes // (1024 * 1024)} MB)."
        raise UploadError(msg)
    if not data:
        msg = "File is empty."
        raise UploadError(msg)
    return data


def validate_image(data: bytes) -> None:
    """Check that the bytes are a real image in an allowed format (by content,
    not by extension or client-sent content type)."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as img:
                fmt = img.format
                img.verify()
            # verify() leaves the image unusable; reopen and fully decode to
            # catch truncated or corrupt files.
            with Image.open(BytesIO(data)) as img:
                img.load()
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        SyntaxError,
        ValueError,
    ) as exc:
        msg = "Upload a valid image (JPEG, PNG, WEBP or GIF)."
        raise UploadError(msg) from exc
    if fmt not in ALLOWED_IMAGE_FORMATS:
        msg = "Image format not allowed. Use JPEG, PNG, WEBP or GIF."
        raise UploadError(msg)


def validate_pdf(filename: str, data: bytes) -> None:
    if PurePath(filename).suffix.lower() != ".pdf":
        msg = "File extension must be .pdf."
        raise UploadError(msg)
    if not data.startswith(b"%PDF-"):
        msg = "File is not a valid PDF."
        raise UploadError(msg)
