from pathlib import Path
import subprocess

import pytest

from . import ocr


def test_extract_text_uses_tesseract_with_requested_language_and_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    image = tmp_path / "receipt.png"
    image.write_bytes(b"not a real image; the engine is mocked")
    calls: list[tuple[str, str, str]] = []

    class Engine:
        @staticmethod
        def image_to_string(path: str, *, lang: str, config: str, timeout: float) -> str:
            assert timeout == 30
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


def test_extract_text_uses_system_binary_without_python_wrapper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    image = tmp_path / "image.png"
    image.write_bytes(b"image")
    monkeypatch.setattr(ocr.shutil, "which", lambda _name: "/usr/bin/tesseract")
    monkeypatch.setattr(ocr, "pytesseract", None)
    def run(argv, **kwargs):
        assert argv == ["/usr/bin/tesseract", str(image.resolve()), "stdout", "-l", "eng", "--psm", "3"]
        assert kwargs["timeout"] == 30 and "shell" not in kwargs
        return subprocess.CompletedProcess(argv, 0, " local text \n", "")
    monkeypatch.setattr(ocr.subprocess, "run", run)
    assert ocr.extract_text(image) == "local text"


@pytest.mark.parametrize("failure", [
    subprocess.TimeoutExpired("tesseract", 30), OSError("cannot start"),
])
def test_system_binary_errors_are_actionable(tmp_path, monkeypatch, failure):
    image = tmp_path / "image.png"
    image.write_bytes(b"image")
    monkeypatch.setattr(ocr, "pytesseract", None)
    monkeypatch.setattr(ocr.shutil, "which", lambda _: "/usr/bin/tesseract")
    def run(*args, **kwargs):
        raise failure
    monkeypatch.setattr(ocr.subprocess, "run", run)
    with pytest.raises(ocr.OcrError, match="Tesseract could not read"):
        ocr.extract_text(image)


def test_ocr_timeout_is_bounded_and_actionable(tmp_path, monkeypatch):
    image = tmp_path / "image.png"
    image.write_bytes(b"image")
    monkeypatch.setattr(ocr.shutil, "which", lambda _: "/usr/bin/tesseract")
    class Engine:
        def image_to_string(self, path, **kwargs):
            assert kwargs["timeout"] == 2
            raise RuntimeError("Tesseract process timeout")
    with pytest.raises(ocr.OcrError, match="timeout"):
        ocr.extract_text(image, timeout=2, ocr_engine=Engine())


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), True, "30"])
def test_ocr_rejects_invalid_timeouts(tmp_path, timeout):
    image = tmp_path / "image.png"
    image.write_bytes(b"image")
    with pytest.raises(ocr.OcrError, match="timeout"):
        ocr.extract_text(image, timeout=timeout)
