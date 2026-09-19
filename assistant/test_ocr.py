from pathlib import Path

import pytest

from . import ocr


def test_extract_text_uses_tesseract_with_requested_language_and_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    image = tmp_path / "receipt.png"
    image.write_bytes(b"not a real image; the engine is mocked")
    calls: list[tuple[str, str, str]] = []

    class Engine:
        @staticmethod
        def image_to_string(path: str, *, lang: str, config: str) -> str:
            calls.append((path, lang, config))
            return "  Total: 42  \n"

    monkeypatch.setattr(ocr.shutil, "which", lambda name: "/usr/bin/tesseract" if name == "tesseract" else None)
    assert ocr.extract_text(image, language="eng+deu", psm=6, ocr_engine=Engine()) == "Total: 42"
    assert calls == [(str(image), "eng+deu", "--psm 6")]


def test_extract_text_reports_missing_image(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocr.shutil, "which", lambda _name: "/usr/bin/tesseract")
    with pytest.raises(ocr.OcrError, match="Image file not found"):
        ocr.extract_text(tmp_path / "missing.png", ocr_engine=object())


def test_extract_text_validates_language_and_page_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    image = tmp_path / "image.png"
    image.write_bytes(b"image")
    monkeypatch.setattr(ocr.shutil, "which", lambda _name: "/usr/bin/tesseract")
    with pytest.raises(ocr.OcrError, match="language"):
        ocr.extract_text(image, language="eng;touch", ocr_engine=object())
    with pytest.raises(ocr.OcrError, match="segmentation"):
        ocr.extract_text(image, psm=14, ocr_engine=object())


def test_extract_text_explains_missing_python_wrapper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    image = tmp_path / "image.png"
    image.write_bytes(b"image")
    monkeypatch.setattr(ocr.shutil, "which", lambda _name: "/usr/bin/tesseract")
    monkeypatch.setattr(ocr, "pytesseract", None)
    with pytest.raises(ocr.OcrError, match="pytesseract"):
        ocr.extract_text(image)
