"""Curated alternatives and import-time validation for an optional OFF cache."""

from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .category import get_category
from .schemas import Alternative, ExtractedLabel, ScoreResult

_DATA_DIRECTORY = Path(__file__).parent / "data"
_CACHE_PATH = _DATA_DIRECTORY / "alternatives_cache.json"


class CachedProduct(BaseModel):
    """Validated Open Food Facts product scored by the local scorer."""

    model_config = ConfigDict(extra="forbid")

    name: str
    brand: str | None = None
    barcode: str
    grade: Literal["A", "B", "C", "D", "E"]
    score_0_100: int = Field(ge=0, le=100)
    key_nutrients_per_100g: dict[str, float | None]
    source: Literal["Open Food Facts"]
    fetched_at: datetime


class CacheFetchLog(BaseModel):
    """Counts retrieved for one category and Open Food Facts tag."""

    model_config = ConfigDict(extra="forbid")

    category_id: str
    off_category_tag: str
    fetched_count: int = Field(ge=0)
    retained_count: int = Field(ge=0)


class AlternativeCache(BaseModel):
    """Validated cache metadata and cached products grouped by category."""

    model_config = ConfigDict(extra="forbid")

    attribution: str = ""
    fetched_at: datetime | None = None
    fetch_log: list[CacheFetchLog] = Field(default_factory=list)
    categories: dict[str, list[CachedProduct]] = Field(default_factory=dict)


def _parse_cache_json(payload: str) -> AlternativeCache:
    """Validate cache JSON, treating an empty file as an empty cache."""
    if not payload.strip():
        return AlternativeCache()
    return AlternativeCache.model_validate_json(payload)


def _load_cache() -> AlternativeCache:
    """Load and validate the optional cache once when this module is imported."""
    try:
        payload = _CACHE_PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        return AlternativeCache()
    return _parse_cache_json(payload)


_ALTERNATIVES_CACHE = _load_cache()


def _high_sugar_or_sodium(label: ExtractedLabel) -> bool:
    """Check whether label nutrients exceed the scorer's first material limits."""
    nutrition = label.nutrition
    if nutrition.basis == "per_serving":
        if nutrition.serving_size_g is None or nutrition.serving_size_g <= 0:
            return False
        factor = 100 / nutrition.serving_size_g
    elif nutrition.basis in {"per_100g", "per_100ml"}:
        factor = 1
    else:
        return False

    sugar_limit = 3 if nutrition.basis == "per_100ml" else 9
    sugars_high = (
        nutrition.sugars_g is not None
        and nutrition.sugars_g * factor > sugar_limit
    )
    sodium_high = (
        nutrition.sodium_mg is not None
        and nutrition.sodium_mg * factor > 360
    )
    return sugars_high or sodium_high


def suggest_alternatives(
    label: ExtractedLabel, score: ScoreResult, category_id: str | None
) -> list[Alternative]:
    """Return up to two curated swaps for lower-grade products in a known category."""
    if score.grade in {"A", "B"} or category_id is None:
        return []
    if score.grade not in {"D", "E"} and not (
        score.grade == "C" and _high_sugar_or_sodium(label)
    ):
        return []

    category = get_category(category_id)
    if category is None:
        return []
    return [
        Alternative(
            kind="swap_idea",
            name=idea.name,
            reason=idea.why,
            source="curated",
        )
        for idea in category.swap_ideas[:2]
    ]
