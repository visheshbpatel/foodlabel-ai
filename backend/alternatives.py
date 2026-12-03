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


def _normalized_nutrients(label: ExtractedLabel) -> dict[str, float | None]:
    """Return scorer nutrients on the label's per-100 basis."""
    nutrition = label.nutrition
    values = nutrition.model_dump()
    if nutrition.basis == "per_serving":
        if nutrition.serving_size_g is None or nutrition.serving_size_g <= 0:
            return values
        factor = 100 / nutrition.serving_size_g
        for field in (
            "energy_kj",
            "energy_kcal",
            "sugars_g",
            "saturated_fat_g",
            "sodium_mg",
            "fibre_g",
            "protein_g",
        ):
            if values[field] is not None:
                values[field] *= factor
    if values["energy_kj"] is None and values["energy_kcal"] is not None:
        values["energy_kj"] = values["energy_kcal"] * 4.184
    return values


def _same_product(label: ExtractedLabel, product: CachedProduct) -> bool:
    """Identify a cached copy of the scanned product by barcode or name."""
    if label.barcode and label.barcode.strip() == product.barcode:
        return True
    if not label.product_name:
        return False
    normalize = lambda value: " ".join(value.casefold().split())
    return normalize(label.product_name) == normalize(product.name)


def _product_reason(
    label: ExtractedLabel, product: CachedProduct, basis: str
) -> str:
    """Describe the largest deterministic per-100 nutrient improvement."""
    scanned = _normalized_nutrients(label)
    preferred = (
        ("sugars_g", "sugar", "g", False),
        ("sodium_mg", "sodium", "mg", False),
        ("saturated_fat_g", "saturated fat", "g", False),
        ("energy_kj", "energy", "kJ", False),
        ("fibre_g", "fibre", "g", True),
        ("protein_g", "protein", "g", True),
    )
    improvements: list[tuple[float, str]] = []
    for nutrient, name, unit, higher_is_better in preferred:
        scanned_value = scanned[nutrient]
        product_value = product.key_nutrients_per_100g.get(nutrient)
        if scanned_value is None or product_value is None or scanned_value <= 0:
            continue
        difference = (
            product_value - scanned_value
            if higher_is_better
            else scanned_value - product_value
        )
        if difference <= 0:
            continue
        percentage = difference * 100 / scanned_value
        direction = "more" if higher_is_better else "less"
        improvements.append(
            (percentage, f"about {percentage:.0f}% {direction} {name} per {basis}")
        )
    if improvements:
        return max(improvements, key=lambda item: item[0])[1]
    return "A higher local nutrition score based on the available nutrient values."


def _better_products(
    label: ExtractedLabel,
    score: ScoreResult,
    category_id: str,
) -> list[Alternative]:
    """Select up to three better-scoring cached products with varied brands."""
    if score.grade in {"A", "B", "N/A"}:
        return []
    cached = _ALTERNATIVES_CACHE.categories.get(category_id, [])
    if not cached:
        return []

    grade_order = {"A": 5, "B": 4, "C": 3, "D": 2, "E": 1}
    scanned_score = score.score_0_100
    eligible = [
        product
        for product in cached
        if not _same_product(label, product)
        and (
            grade_order[product.grade] > grade_order[score.grade]
            or (
                scanned_score is not None
                and product.score_0_100 >= scanned_score + 15
            )
        )
    ]
    eligible.sort(
        key=lambda product: (
            -product.score_0_100,
            product.name.casefold(),
            product.barcode,
        )
    )

    selected: list[CachedProduct] = []
    selected_brands: set[str] = set()
    remaining: list[CachedProduct] = []
    for product in eligible:
        brand_key = (
            product.brand.casefold().strip()
            if product.brand and product.brand.strip()
            else f"barcode:{product.barcode}"
        )
        if brand_key not in selected_brands and len(selected) < 3:
            selected.append(product)
            selected_brands.add(brand_key)
        else:
            remaining.append(product)
    selected.extend(remaining[: 3 - len(selected)])

    category = get_category(category_id)
    basis = "100 ml" if category and category.nutrition_basis == "per_100ml" else "100 g"
    return [
        Alternative(
            kind="better_product",
            name=product.name,
            brand=product.brand,
            reason=_product_reason(label, product, basis),
            grade=product.grade,
            score_0_100=product.score_0_100,
            source="Open Food Facts",
        )
        for product in selected
    ]


def suggest_alternatives(
    label: ExtractedLabel, score: ScoreResult, category_id: str | None
) -> list[Alternative]:
    """Return curated swaps and up to three better products for a known category."""
    if score.grade in {"A", "B"} or category_id is None:
        return []
    category = get_category(category_id)
    if category is None:
        return []

    swaps = []
    if score.grade in {"D", "E"} or (
        score.grade == "C" and _high_sugar_or_sodium(label)
    ):
        swaps = [
            Alternative(
                kind="swap_idea",
                name=idea.name,
                reason=idea.why,
                source="curated",
            )
            for idea in category.swap_ideas[:2]
        ]
    return [*swaps, *_better_products(label, score, category_id)]
