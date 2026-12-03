"""Tests for vision-first image extraction and OCR fallback."""

from fastapi import HTTPException

from backend import pipeline
from backend.config import Settings
from backend.ocr import OcrResult
from backend.schemas import ExtractedLabel, NutritionFacts


def _rated_label(product_name: str) -> ExtractedLabel:
    """Build a label with the minimum fields required for a rating."""
    return ExtractedLabel(
        product_name=product_name,
        nutrition=NutritionFacts(
            energy_kj=1000,
            sugars_g=5,
            saturated_fat_g=2,
            sodium_mg=100,
            basis="per_100g",
        ),
    )


def _usable_ocr(_image: bytes) -> OcrResult:
    """Return OCR output meeting the image route's existing threshold."""
    return OcrResult(
        text="Nutrition facts " + "label words " * 7,
        mean_confidence=80,
        attempts=["grayscale_autocontrast"],
    )


def test_vision_failure_falls_back_to_ocr_without_escaping(monkeypatch) -> None:
    """A failed vision call uses the text extractor and reports OCR as source."""
    monkeypatch.setattr(
        pipeline,
        "get_settings",
        lambda: Settings(_env_file=None, vision_enabled=True),
    )
    result = pipeline.extract_image_label(
        [b"image"],
        vision_extractor=lambda _images: (_ for _ in ()).throw(RuntimeError("offline")),
        ocr_extractor=_usable_ocr,
        text_extractor=lambda _text: _rated_label("OCR label"),
    )

    assert result.source == "ocr"
    assert result.label.product_name == "OCR label"
    assert "Extraction data source: ocr." in result.label.extraction_notes


def test_unrated_vision_is_merged_with_ocr_preferring_vision_values(monkeypatch) -> None:
    """Fallback fills absent vision fields but preserves non-null vision data."""
    monkeypatch.setattr(
        pipeline,
        "get_settings",
        lambda: Settings(_env_file=None, vision_enabled=True),
    )
    vision_label = ExtractedLabel(
        product_name="Vision name",
        ingredients=["Vision ingredient"],
        nutrition=NutritionFacts(
            energy_kj=1100,
            sugars_g=None,
            saturated_fat_g=None,
            sodium_mg=100,
            basis="per_100g",
        ),
    )
    ocr_label = ExtractedLabel(
        product_name="OCR name",
        ingredients=["OCR ingredient"],
        nutrition=NutritionFacts(
            energy_kj=900,
            sugars_g=8,
            saturated_fat_g=2,
            sodium_mg=250,
            basis="per_100g",
        ),
    )
    result = pipeline.extract_image_label(
        [b"image"],
        vision_extractor=lambda _images: vision_label,
        ocr_extractor=_usable_ocr,
        text_extractor=lambda _text: ocr_label,
    )

    assert result.source == "merged"
    assert result.label.product_name == "Vision name"
    assert result.label.ingredients == ["Vision ingredient"]
    assert result.label.nutrition.energy_kj == 1100
    assert result.label.nutrition.sugars_g == 8
    assert result.label.nutrition.saturated_fat_g == 2
    assert result.label.nutrition.sodium_mg == 100
    assert "Extraction data source: merged." in result.label.extraction_notes


def test_rated_vision_skips_ocr_fallback(monkeypatch) -> None:
    """A rated vision result is returned without invoking Tesseract."""
    monkeypatch.setattr(
        pipeline,
        "get_settings",
        lambda: Settings(_env_file=None, vision_enabled=True),
    )
    result = pipeline.extract_image_label(
        [b"image"],
        vision_extractor=lambda _images: _rated_label("Vision label"),
        ocr_extractor=lambda _image: (_ for _ in ()).throw(
            AssertionError("OCR should not run")
        ),
    )

    assert result.source == "vision"
    assert result.label.product_name == "Vision label"
    assert result.ocr_text == ""


def test_multiple_ocr_texts_are_concatenated_in_upload_order(monkeypatch) -> None:
    """OCR fallback preserves photo order when assembling text for extraction."""
    monkeypatch.setattr(
        pipeline,
        "get_settings",
        lambda: Settings(_env_file=None, vision_enabled=True),
    )
    ocr_text_by_image = {
        b"front": "Front label words " * 6,
        b"back": "Back label words " * 6,
    }
    submitted_text: list[str] = []

    def extract_text_label(text: str) -> ExtractedLabel:
        submitted_text.append(text)
        return _rated_label("Combined label")

    result = pipeline.extract_image_label(
        [b"front", b"back"],
        vision_extractor=lambda _images: ExtractedLabel(),
        ocr_extractor=lambda image: OcrResult(
            text=ocr_text_by_image[image],
            mean_confidence=80,
            attempts=["grayscale_autocontrast"],
        ),
        text_extractor=extract_text_label,
    )

    expected_text = "\n\n".join(ocr_text_by_image.values())
    assert result.source == "merged"
    assert result.ocr_text == expected_text
    assert submitted_text == [expected_text]


def test_disabled_vision_strategy_reports_clear_error(monkeypatch) -> None:
    """An explicitly requested vision-only strategy respects the feature switch."""
    monkeypatch.setattr(
        pipeline,
        "get_settings",
        lambda: Settings(_env_file=None, vision_enabled=False),
    )

    try:
        pipeline.extract_image_label([b"image"], strategy="vision")
    except HTTPException as error:
        assert error.status_code == 503
    else:
        raise AssertionError("Expected vision-disabled error.")
