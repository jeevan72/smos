"""Local image-to-text support backed by Tesseract OCR."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

try:
    import pytesseract
except ImportError:  # Keep the rest of SimpleMode usable without OCR extras.
    pytesseract = None


class OcrError(RuntimeError):
    """A user-actionable OCR configuration or execution error."""


def extract_text(
    image_path: str | Path,
    *,
    language: str = "eng",
    psm: int = 3,
    ocr_engine: Any = None,
) -> str:
    """Extract text from an image using the local Tesseract installation."""
    path = Path(image_path).expanduser()
    if not path.is_file():
        raise OcrError(f"Image file not found: {path}")
    if not language or not re.fullmatch(r"[A-Za-z0-9_-]+(?:\+[A-Za-z0-9_-]+)*", language):
        raise OcrError("OCR language must contain language codes such as 'eng' or 'eng+deu'.")
    if not isinstance(psm, int) or not 0 <= psm <= 13:
        raise OcrError("OCR page segmentation mode must be an integer from 0 to 13.")

    engine = ocr_engine or pytesseract
    if engine is None:
        raise OcrError("Python OCR support is unavailable. Install pytesseract in the SimpleMode environment.")
    if shutil.which("tesseract") is None:
        raise OcrError("Tesseract is not installed. Install the 'tesseract-ocr' system package first.")

    try:
        text = engine.image_to_string(str(path), lang=language, config=f"--psm {psm}")
    except Exception as error:  # pytesseract exposes several subprocess/image errors.
        raise OcrError(f"Tesseract could not read {path.name}: {error}") from error
    return str(text).strip()

