"""Image extraction strategy and OCR fallback orchestration."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from fastapi import HTTPException
from openai import OpenAIError
from pydantic import ValidationError

from . import extraction, vision
from .config import get_settings
from .ocr import OcrResult, extract_text
from .schemas import ExtractedLabel, NutritionFacts
from .scoring import score_label

ExtractionSource = Literal["vision", "ocr", "merged", "text"]
ImageStrategy = Literal["auto", "ocr", "vision"]
_VisionExtractor = Callable[[list[bytes]], ExtractedLabel]
_OcrExtractor = Callable[[bytes], OcrResult]
_TextExtractor = Callable[[str], ExtractedLabel]
_logger = logging.getLogger(__name__)
_VISION_ERRORS = (
    HTTPException,
    OpenAIError,
    OSError,
    RuntimeError,
    TypeError,
    ValidationError,
    ValueError,
)


@dataclass(frozen=True)
class ImageExtractionResult:
    """Extracted image-label data, its source, and any OCR text."""

    label: ExtractedLabel
    source: ExtractionSource
    ocr_text: str


def _with_source(label: ExtractedLabel, source: ExtractionSource) -> ExtractedLabel:
    """Record the extraction path in the label's notes."""
    note = f"Extraction data source: {source}."
    notes = list(label.extraction_notes)
    if note not in notes:
        notes.append(note)
    return label.model_copy(update={"extraction_notes": notes})


def merge_labels(
    vision_label: ExtractedLabel, ocr_label: ExtractedLabel
) -> ExtractedLabel:
    """Prefer readable vision fields and fill missing fields from OCR."""
    vision_nutrition = vision_label.nutrition.model_dump()
    ocr_nutrition = ocr_label.nutrition.model_dump()
    nutrition_values = {
        field: (
            vision_nutrition[field]
            if vision_nutrition[field] is not None
            else ocr_nutrition[field]
        )
        for field in vision_nutrition
    }
    if vision_label.nutrition.basis == "unknown":
        nutrition_values["basis"] = ocr_label.nutrition.basis

    notes = list(vision_label.extraction_notes)
    notes.extend(note for note in ocr_label.extraction_notes if note not in notes)
    merged = ExtractedLabel(
        product_name=vision_label.product_name or ocr_label.product_name,
        ingredients=vision_label.ingredients or ocr_label.ingredients,
        nutrition=NutritionFacts(**nutrition_values),
        claimed_fruit_veg_percent=(
            vision_label.claimed_fruit_veg_percent
            if vision_label.claimed_fruit_veg_percent is not None
            else ocr_label.claimed_fruit_veg_percent
        ),
        allergen_statement=(
            vision_label.allergen_statement or ocr_label.allergen_statement
        ),
        extraction_notes=notes,
    )
    return extraction._post_process(merged)


def _is_usable_ocr(result: OcrResult) -> bool:
    """Check that OCR meets the existing image endpoint quality threshold."""
    return result.mean_confidence >= 40 and len(result.text.split()) >= 15


def extract_image_label(
    images: list[bytes],
    strategy: ImageStrategy = "auto",
    *,
    vision_extractor: _VisionExtractor | None = None,
    ocr_extractor: _OcrExtractor | None = None,
    text_extractor: _TextExtractor | None = None,
) -> ImageExtractionResult:
    """Run vision-first extraction with a Tesseract/text fallback when needed."""
    settings = get_settings()
    extract_vision = vision_extractor or vision.extract_label_from_images
    extract_ocr = ocr_extractor or extract_text
    extract_text_label = text_extractor or extraction.extract_label
    vision_label: ExtractedLabel | None = None

    if strategy in {"auto", "vision"}:
        if not settings.vision_enabled:
            if strategy == "vision":
                raise HTTPException(503, "Vision extraction is disabled.")
        else:
            try:
                vision_label = extract_vision(images[:3])
            except _VISION_ERRORS as exc:
                _logger.warning(
                    "Vision extraction failed; using OCR fallback (%s)",
                    type(exc).__name__,
                )
                if strategy == "vision":
                    raise
                vision_label = None
            else:
                if strategy == "vision" or score_label(vision_label).rated:
                    return ImageExtractionResult(
                        _with_source(vision_label, "vision"), "vision", ""
                    )

        if strategy == "vision":
            raise HTTPException(502, "Vision extraction failed.")
    else:
        vision_label = None

    ocr_results: list[OcrResult] = []
    ocr_errors: list[Exception] = []
    for image in images:
        try:
            result = extract_ocr(image)
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            ocr_errors.append(exc)
            continue
        if _is_usable_ocr(result):
            ocr_results.append(result)

    ocr_text = "\n\n".join(result.text for result in ocr_results)
    if not ocr_text:
        if vision_label is not None:
            return ImageExtractionResult(
                _with_source(vision_label, "vision"), "vision", ""
            )
        if ocr_errors and all(isinstance(error, ValueError) for error in ocr_errors):
            raise ocr_errors[0]
        raise HTTPException(
            422,
            "Photo too blurry or dark. Retake with the nutrition table filling the frame.",
        )

    try:
        ocr_label = extract_text_label(ocr_text)
    except _VISION_ERRORS as exc:
        if vision_label is None:
            raise HTTPException(502, "Label extraction failed.") from exc
        _logger.warning(
            "OCR text extraction failed; retaining vision data (%s)",
            type(exc).__name__,
        )
        return ImageExtractionResult(
            _with_source(vision_label, "vision"), "vision", ocr_text
        )

    if vision_label is None:
        return ImageExtractionResult(_with_source(ocr_label, "ocr"), "ocr", ocr_text)

    merged = merge_labels(vision_label, ocr_label)
    return ImageExtractionResult(_with_source(merged, "merged"), "merged", ocr_text)
