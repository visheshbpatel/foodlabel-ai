"""Tests for preprocessing and OCR result selection."""

import io
import shutil

import pytest
from PIL import Image, ImageDraw

from backend import ocr


def _image_bytes() -> bytes:
    """Create a small in-memory image for OCR tests."""
    image = Image.new("RGB", (800, 600), "white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _tesseract_data(
    words: list[str], confidence: float
) -> dict[str, list[str | int]]:
    """Build the word-level dictionary returned by pytesseract."""
    return {
        "text": words,
        "conf": [str(confidence)] * len(words),
        "block_num": [1] * len(words),
        "par_num": [1] * len(words),
        "line_num": [1] * len(words),
    }


def test_normalize_ocr_text_corrects_only_numeric_contexts() -> None:
    """Numeric OCR confusions are fixed without changing ordinary words."""
    text = "Energy O kcal   \r\nProtein 1O g\tFat 2lmg\nVitamin B12\nOats O"

    assert ocr.normalize_ocr_text(text) == (
        "Energy 0 kcal\nProtein 10 g Fat 21mg\nVitamin B12\nOats O"
    )


def test_candidate_mean_confidence_ignores_minus_one_values() -> None:
    """Tesseract's non-word confidence sentinel is excluded from the mean."""
    data = _tesseract_data(["Nutrition", "Facts"], 10)
    data["conf"] = ["-1", "90"]

    candidate = ocr._candidate_from_data(data)

    assert candidate.mean_confidence == 90


def test_extract_text_selects_variant_with_best_weighted_score(monkeypatch) -> None:
    """The highest confidence/word-count score supplies the returned text."""
    outputs = [
        _tesseract_data(["first"] + ["word"] * 39, 50),
        _tesseract_data(["second"] + ["word"] * 14, 80),
        _tesseract_data(["third"] + ["word"] * 14, 60),
    ]
    configs: list[str] = []

    def fake_image_to_data(_image, *, lang, config, output_type):
        assert lang == "eng"
        assert output_type == ocr.pytesseract.Output.DICT
        configs.append(config)
        return outputs.pop(0)

    monkeypatch.setattr(ocr.pytesseract, "image_to_data", fake_image_to_data)

    result = ocr.extract_text(_image_bytes())

    assert result.text.startswith("second ")
    assert result.mean_confidence == 80
    assert result.attempts == [
        "grayscale_autocontrast",
        "adaptive_threshold",
        "sharpen_threshold",
    ]
    assert configs == ["--psm 6", "--psm 6", "--psm 6"]


def test_extract_text_uses_psm_four_when_six_is_low_quality(monkeypatch) -> None:
    """Sparse PSM 6 output gets a PSM 4 retry for the same variant."""
    configs: list[str] = []
    psm_six_calls = 0

    def fake_image_to_data(_image, *, lang, config, output_type):
        nonlocal psm_six_calls
        configs.append(config)
        if config == "--psm 6":
            psm_six_calls += 1
            if psm_six_calls == 1:
                return _tesseract_data(["blurred"], 20)
        return _tesseract_data(["clear"] + ["label"] * 14, 90)

    monkeypatch.setattr(ocr.pytesseract, "image_to_data", fake_image_to_data)

    result = ocr.extract_text(_image_bytes())

    assert result.text.startswith("clear ")
    assert configs == ["--psm 6", "--psm 4", "--psm 6", "--psm 6"]


def test_extract_text_rejects_non_image_bytes() -> None:
    """Invalid image data raises a clear ValueError."""
    with pytest.raises(ValueError, match="not a valid image"):
        ocr.extract_text(b"not an image")


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed")
def test_extract_text_recovers_words_from_rendered_image() -> None:
    """An installed Tesseract can read representative label text."""
    image = Image.new("RGB", (1200, 400), "white")
    draw = ImageDraw.Draw(image)
    draw.text((40, 35), "Nutrition Facts", fill="black")
    draw.text((40, 135), "Energy 250 kcal", fill="black")
    draw.text((40, 235), "Protein 5 g", fill="black")
    image = image.resize((2400, 800), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")

    result = ocr.extract_text(buffer.getvalue())

    assert "Nutrition" in result.text
    assert "Energy" in result.text
    assert "Protein" in result.text
