"""Tests for the label extraction service."""

from unittest.mock import Mock

from backend import extraction
from backend.schemas import ExtractedLabel


def test_extract_label_uses_schema_and_truncates_long_input(monkeypatch) -> None:
    """Extraction delegates to chat_json with the label schema and token bound."""
    result = ExtractedLabel(product_name="Oats")
    chat_json = Mock(return_value=result)
    monkeypatch.setattr(extraction, "chat_json", chat_json)
    text = "label" * 2000

    extracted = extraction.extract_label(text)

    assert extracted is result
    chat_json.assert_called_once_with(
        extraction.EXTRACTION_SYSTEM_PROMPT,
        text[:8000],
        ExtractedLabel,
    )
