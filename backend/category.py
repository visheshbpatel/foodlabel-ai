"""Product-category classification using curated keywords and a bounded LLM fallback."""

import json
import logging
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .llm import chat_json
from .schemas import ExtractedLabel

_DATA_DIRECTORY = Path(__file__).parent / "data"
_logger = logging.getLogger(__name__)


class SwapIdea(BaseModel):
    """A curated, brand-free food swap with a factual explanation."""

    model_config = ConfigDict(extra="forbid")

    name: str
    why: str


class FoodCategory(BaseModel):
    """Validated category metadata and curated swaps."""

    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    keywords: list[str]
    off_category_tags: list[str]
    nutrition_basis: Literal["per_100g", "per_100ml"] = "per_100g"
    note: str
    swap_ideas: list[SwapIdea]


class _CategoryChoice(BaseModel):
    """Validated LLM category result before checking its allowed identifier."""

    model_config = ConfigDict(extra="forbid")

    category_id: str | None


_CATEGORIES = [
    FoodCategory.model_validate(item)
    for item in json.loads(
        (_DATA_DIRECTORY / "categories.json").read_text(encoding="utf-8")
    )
]
_CATEGORIES_BY_ID = {category.id: category for category in _CATEGORIES}


def _matches_keyword(text: str, keyword: str) -> bool:
    """Match a complete keyword phrase while tolerating punctuation."""
    normalized_text = re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()
    tokens = re.findall(r"[a-z0-9]+", keyword.casefold())
    if not tokens:
        return False
    pattern = r"(?<![a-z0-9])" + r"\s+".join(map(re.escape, tokens))
    return re.search(pattern + r"(?![a-z0-9])", normalized_text) is not None


def classify_category(label: ExtractedLabel) -> str | None:
    """Classify a label with deterministic keywords, then a constrained LLM fallback."""
    product_text = " ".join(
        [label.product_name or "", *label.ingredients]
    )
    matches = [
        category.id
        for category in _CATEGORIES
        if any(
            _matches_keyword(product_text, keyword)
            for keyword in category.keywords
        )
    ]
    if len(matches) == 1:
        return matches[0]

    allowed_ids = list(_CATEGORIES_BY_ID)
    prompt = (
        "Classify this packaged food into one allowed category id based only on "
        "its product name and ingredients. Return category_id as one of the "
        "allowed ids, or null if none fits or the evidence is ambiguous. "
        "Do not return any other id. Allowed ids: "
        f"{json.dumps(allowed_ids)}"
    )
    user_content = json.dumps(
        {"product_name": label.product_name, "ingredients": label.ingredients}
    )
    try:
        choice = chat_json(prompt, user_content, _CategoryChoice)
    except Exception as exc:  # noqa: BLE001 - the optional classifier must fail closed.
        _logger.warning("Category classification failed (%s)", type(exc).__name__)
        return None
    return choice.category_id if choice.category_id in _CATEGORIES_BY_ID else None


def get_category(category_id: str) -> FoodCategory | None:
    """Return curated category metadata for a known identifier."""
    return _CATEGORIES_BY_ID.get(category_id)


def get_categories() -> list[FoodCategory]:
    """Return all configured categories in their declared order."""
    return list(_CATEGORIES)
