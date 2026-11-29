"""OCR helpers for packaged-food label photos."""

import io
import math
import os
import re
from dataclasses import dataclass
from typing import Any

import pytesseract
from dotenv import load_dotenv
from PIL import Image, ImageChops, ImageFilter, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field

load_dotenv()

# Windows: set TESSERACT_CMD in .env if tesseract.exe is not on PATH, e.g.
# TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
if os.getenv("TESSERACT_CMD"):
    pytesseract.pytesseract.tesseract_cmd = os.environ["TESSERACT_CMD"]


class OcrResult(BaseModel):
    """Recognized label text and OCR quality metadata."""

    text: str
    mean_confidence: float = Field(ge=0, le=100)
    attempts: list[str]


@dataclass(frozen=True)
class _OcrCandidate:
    text: str
    mean_confidence: float
    word_count: int


_NUMERIC_UNIT_PATTERN = re.compile(
    r"(?<![A-Za-z0-9])([0-9OoIl]+(?:[.,][0-9OoIl]+)?)\s*"
    r"(kcal|kj|mg|mcg|ml|µg|g)\b",
    re.IGNORECASE,
)
_NUMERIC_TOKEN_PATTERN = re.compile(r"(?<![A-Za-z0-9])([0-9OoIl]+)(?![A-Za-z0-9])")
_OCR_DIGIT_TRANSLATION = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1"})


def _correct_numeric_unit(match: re.Match[str]) -> str:
    """Correct OCR-confused characters in a number immediately before a unit."""
    quantity = match.group(1).translate(_OCR_DIGIT_TRANSLATION)
    return f"{quantity}{match.group(0)[len(match.group(1)):]}"


def _correct_numeric_token(match: re.Match[str]) -> str:
    """Correct OCR-confused characters only in tokens containing a digit."""
    token = match.group(1)
    if not any(character.isdigit() for character in token):
        return token
    return token.translate(_OCR_DIGIT_TRANSLATION)


def normalize_ocr_text(text: str) -> str:
    """Collapse horizontal whitespace, preserve line breaks, and fix numeric OCR."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[^\S\n]+", " ", line).strip() for line in normalized.split("\n")]
    normalized = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    normalized = _NUMERIC_UNIT_PATTERN.sub(_correct_numeric_unit, normalized)
    return _NUMERIC_TOKEN_PATTERN.sub(_correct_numeric_token, normalized)


def _resize_for_ocr(image: Image.Image) -> Image.Image:
    """Scale an image to a useful OCR size without exceeding 2400 pixels."""
    width, height = image.size
    longest_side = max(width, height)
    if longest_side > 2400:
        scale = 2400 / longest_side
        image = image.resize(
            (max(1, round(width * scale)), max(1, round(height * scale))),
            Image.Resampling.LANCZOS,
        )

    width, height = image.size
    shortest_side = min(width, height)
    if shortest_side < 1000:
        scale = min(1000 / shortest_side, 2400 / max(width, height))
        if scale > 1:
            image = image.resize(
                (max(1, round(width * scale)), max(1, round(height * scale))),
                Image.Resampling.LANCZOS,
            )
    return image


def _preprocessing_variants(
    grayscale: Image.Image,
) -> list[tuple[str, Image.Image]]:
    """Build contrast, adaptive-threshold, and sharpened OCR inputs."""
    contrast = ImageOps.autocontrast(grayscale)

    radius = max(5, round(min(grayscale.size) * 0.01))
    local_mean = grayscale.filter(ImageFilter.BoxBlur(radius=radius))
    local_difference = ImageChops.subtract(local_mean, grayscale, offset=128)
    adaptive_threshold = local_difference.point(
        lambda value: 0 if value > 136 else 255
    )

    sharpened = grayscale.filter(
        ImageFilter.UnsharpMask(radius=2, percent=150, threshold=3)
    )
    sharpened_threshold = ImageOps.autocontrast(sharpened).point(
        lambda value: 255 if value > 160 else 0
    )

    return [
        ("grayscale_autocontrast", contrast),
        ("adaptive_threshold", adaptive_threshold),
        ("sharpen_threshold", sharpened_threshold),
    ]


def _candidate_from_data(data: dict[str, list[Any]]) -> _OcrCandidate:
    """Build recognized lines and mean word confidence from Tesseract data."""
    words = data.get("text", [])
    confidences = data.get("conf", [])
    line_fields = ("block_num", "par_num", "line_num")
    lines: list[str] = []
    current_line_key: tuple[Any, ...] | None = None
    current_words: list[str] = []
    valid_confidences: list[float] = []
    word_count = 0

    for index, value in enumerate(words):
        word = str(value).strip()
        if not word:
            continue

        line_key = tuple(
            data[field][index] if index < len(data.get(field, [])) else 0
            for field in line_fields
        )
        if current_words and line_key != current_line_key:
            lines.append(" ".join(current_words))
            current_words = []
        current_line_key = line_key
        current_words.append(word)
        word_count += len(word.split())

        if index < len(confidences):
            confidence = float(confidences[index])
            if confidence != -1:
                valid_confidences.append(confidence)

    if current_words:
        lines.append(" ".join(current_words))

    mean_confidence = (
        sum(valid_confidences) / len(valid_confidences) if valid_confidences else 0.0
    )
    return _OcrCandidate("\n".join(lines), mean_confidence, word_count)


def _candidate_score(candidate: _OcrCandidate) -> float:
    """Score OCR output using confidence weighted by its recognized word count."""
    return candidate.mean_confidence * math.log1p(candidate.word_count)


def _needs_fallback(candidate: _OcrCandidate) -> bool:
    """Return whether sparse or low-confidence output warrants another page mode."""
    return candidate.mean_confidence < 40 or candidate.word_count < 15


def extract_text(image_bytes: bytes) -> OcrResult:
    """Read label text using multiple image preprocessing and Tesseract modes."""
    try:
        with Image.open(io.BytesIO(image_bytes)) as source:
            image = ImageOps.exif_transpose(source)
            image.load()
            grayscale = image.convert("L")
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("The uploaded data is not a valid image.") from exc

    grayscale = _resize_for_ocr(grayscale)
    variants = _preprocessing_variants(grayscale)
    attempts: list[str] = []
    candidates: list[_OcrCandidate] = []

    for name, variant in variants:
        attempts.append(name)
        candidate = _candidate_from_data(
            pytesseract.image_to_data(
                variant,
                lang="eng",
                config="--psm 6",
                output_type=pytesseract.Output.DICT,
            )
        )
        candidates.append(candidate)

        if _needs_fallback(candidate):
            candidates.append(
                _candidate_from_data(
                    pytesseract.image_to_data(
                        variant,
                        lang="eng",
                        config="--psm 4",
                        output_type=pytesseract.Output.DICT,
                    )
                )
            )

    best_candidate = max(candidates, key=_candidate_score)
    return OcrResult(
        text=normalize_ocr_text(best_candidate.text),
        mean_confidence=best_candidate.mean_confidence,
        attempts=attempts,
    )
