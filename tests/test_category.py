"""Tests for deterministic and constrained product categorization."""

from unittest.mock import Mock

from backend import category
from backend.schemas import ExtractedLabel


def test_keyword_match_classifies_product_name_without_llm(monkeypatch) -> None:
    """A unique whole-phrase keyword match avoids the LLM fallback."""
    chat_json = Mock(side_effect=AssertionError("LLM fallback should not run"))
    monkeypatch.setattr(category, "chat_json", chat_json)

    result = category.classify_category(
        ExtractedLabel(product_name="Sparkling carbonated drink")
    )

    assert result == "soft_drinks"
    chat_json.assert_not_called()


def test_ambiguous_keywords_use_fallback_restricted_to_valid_ids(monkeypatch) -> None:
    """Ambiguous keyword matches present the fixed allowed category ids to the LLM."""
    chat_json = Mock(return_value=category._CategoryChoice(category_id="soft_drinks"))
    monkeypatch.setattr(category, "chat_json", chat_json)

    result = category.classify_category(
        ExtractedLabel(product_name="Biscuits with chocolate")
    )

    assert result == "soft_drinks"
    prompt = chat_json.call_args.args[0]
    assert all(category_id in prompt for category_id in category._CATEGORIES_BY_ID)


def test_invalid_fallback_identifier_returns_none(monkeypatch) -> None:
    """The classifier discards identifiers outside the allowed category list."""
    monkeypatch.setattr(
        category,
        "chat_json",
        lambda *_args: category._CategoryChoice(category_id="unknown"),
    )

    assert category.classify_category(ExtractedLabel(product_name="Unknown")) is None


def test_fallback_failure_returns_none(monkeypatch) -> None:
    """LLM failure does not escape category classification."""
    monkeypatch.setattr(
        category, "chat_json", Mock(side_effect=RuntimeError("unavailable"))
    )

    assert category.classify_category(ExtractedLabel(product_name="Unknown")) is None
