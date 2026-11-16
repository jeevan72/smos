"""Local image-to-text support backed by Tesseract OCR."""

from __future__ import annotations

import re
import shutil
import math
import subprocess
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
    timeout: float = 30,
    ocr_engine: Any = None,
) -> str:
    """Extract text from an image using the local Tesseract installation."""
    path = Path(image_path).expanduser()
    if not path.is_file():
        raise OcrError(f"Image file not found: {path}")
    if not language or not re.fullmatch(r"[A-Za-z0-9_-]+(?:\+[A-Za-z0-9_-]+)*", language):
        raise OcrError("OCR language must contain language codes such as 'eng' or 'eng+deu'.")
    if type(psm) is not int or not 0 <= psm <= 13:
        raise OcrError("OCR page segmentation mode must be an integer from 0 to 13.")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise OcrError("OCR timeout must be a finite positive number of seconds.")

    engine = ocr_engine or pytesseract
    executable = shutil.which("tesseract")
    if executable is None:
        raise OcrError("Tesseract is not installed. Install the 'tesseract-ocr' system package first.")

    try:
        if engine is None:
            # The system binary is already installed by both Ubuntu installers.
            # Keep OCR usable when the optional Python wrapper is absent.
            result = subprocess.run(
                [executable, str(path.resolve()), "stdout", "-l", language, "--psm", str(psm)],
                capture_output=True, text=True, errors="replace", timeout=timeout, check=False,
            )
            if result.returncode:
                raise RuntimeError(result.stderr.strip()[:2000] or f"exit code {result.returncode}")
            text = result.stdout
        else:
            text = engine.image_to_string(str(path), lang=language, config=f"--psm {psm}", timeout=timeout)
    except Exception as error:  # pytesseract exposes several subprocess/image errors.
        raise OcrError(f"Tesseract could not read {path.name}: {error}") from error
    return str(text).strip()

