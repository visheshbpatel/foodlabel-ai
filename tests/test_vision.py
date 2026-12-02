"""Tests for preparing images and extracting label data with vision."""

import base64
import io
from unittest.mock import Mock

from PIL import Image

from backend import vision
from backend.config import Settings
from backend.schemas import ExtractedLabel


def _image_bytes(size: tuple[int, int]) -> bytes:
    """Create a PNG for image preprocessing tests."""
    image = Image.new("RGB", size, "white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_image_data_url_resizes_and_encodes_jpeg(monkeypatch) -> None:
    """Image preprocessing downsizes the longest edge and returns JPEG data."""
    monkeypatch.setattr(
        vision,
        "get_settings",
        lambda: Settings(_env_file=None, vision_max_image_side=100, vision_jpeg_quality=72),
    )

    data_url = vision._image_data_url(_image_bytes((500, 250)))
    header, encoded = data_url.split(",", maxsplit=1)
    decoded = base64.b64decode(encoded)

    assert header == "data:image/jpeg;base64"
    with Image.open(io.BytesIO(decoded)) as image:
        assert image.format == "JPEG"
        assert image.size == (100, 50)


def test_extract_label_from_images_caps_requests_at_three_images(monkeypatch) -> None:
    """Only the first three uploaded images are prepared and sent."""
    prepared: list[bytes] = []
    completion = Mock(return_value=ExtractedLabel(product_name="Oats"))
    monkeypatch.setattr(vision, "_image_data_url", lambda data: prepared.append(data) or "url")
    monkeypatch.setattr(vision, "chat_json_with_images", completion)
    monkeypatch.setattr(
        vision,
        "get_settings",
        lambda: Settings(_env_file=None, groq_vision_model="test-vision"),
    )

    result = vision.extract_label_from_images([b"one", b"two", b"three", b"four"])

    assert result.product_name == "Oats"
    assert prepared == [b"one", b"two", b"three"]
    assert completion.call_args.args[2] == ["url", "url", "url"]
    assert completion.call_args.args[4] == "test-vision"
