"""Vision-based packaged-food label extraction."""

import base64
import io

from PIL import Image, ImageOps, UnidentifiedImageError

from .config import get_settings
from .extraction import (
    EXTRACTION_PROMPT_VERSION,
    EXTRACTION_SYSTEM_PROMPT,
    _post_process,
)
from .llm import chat_json_with_images
from .schemas import ExtractedLabel

VISION_PROMPT_VERSION = "v1"
VISION_SYSTEM_PROMPT = (
    f"{EXTRACTION_SYSTEM_PROMPT}\n"
    "Read the provided label images directly; do not rely on or refer to OCR text. "
    "Never guess: return null for unreadable numeric values and leave unreadable "
    "lists empty. For nutrition, use only a clearly stated per-100 g or per-100 ml "
    "column; if neither is shown, set the basis to unknown and leave nutrition "
    "values null rather than using per-serving or %RDA values. Preserve printed "
    "decimal points exactly. Read the allergen statement and list the ingredients "
    "in order, preserving additive INS/E numbers exactly."
)


def _image_data_url(image_bytes: bytes) -> str:
    """Orient, resize, and encode one image as a JPEG data URL."""
    settings = get_settings()
    try:
        with Image.open(io.BytesIO(image_bytes)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail(
                (settings.vision_max_image_side, settings.vision_max_image_side),
                Image.Resampling.LANCZOS,
            )
            buffer = io.BytesIO()
            image.save(
                buffer,
                format="JPEG",
                quality=settings.vision_jpeg_quality,
            )
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("The uploaded data is not a valid image.") from exc

    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def extract_label_from_images(images: list[bytes]) -> ExtractedLabel:
    """Extract and validate label data from up to three uploaded images."""
    if not images:
        raise ValueError("At least one image is required.")
    image_urls = [_image_data_url(image) for image in images[:3]]
    response = chat_json_with_images(
        VISION_SYSTEM_PROMPT,
        "Extract the packaged-food label information shown in these images.",
        image_urls,
        ExtractedLabel,
        get_settings().groq_vision_model,
    )
    return _post_process(response)


def vision_prompt_fingerprint() -> str:
    """Return the version shared by the vision prompt and extraction schema."""
    return f"{VISION_PROMPT_VERSION}:{EXTRACTION_PROMPT_VERSION}"
