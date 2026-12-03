"""Tests for curated alternatives and optional cache validation."""

import json

import pytest
from pydantic import ValidationError

from backend import alternatives
from backend.alternatives import (
    AlternativeCache,
    CachedProduct,
    _parse_cache_json,
    suggest_alternatives,
)
from backend.schemas import ExtractedLabel, NutritionFacts, ScoreResult


@pytest.fixture(autouse=True)
def empty_alternatives_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep recommendation tests independent of the committed product cache."""
    monkeypatch.setattr(alternatives, "_ALTERNATIVES_CACHE", AlternativeCache())


def test_grade_d_returns_two_curated_swaps_for_known_category() -> None:
    """Lower-grade products receive two factual, brand-free curated ideas."""
    alternatives = suggest_alternatives(
        ExtractedLabel(product_name="Cola"),
        ScoreResult(grade="D"),
        "soft_drinks",
    )

    assert len(alternatives) == 2
    assert all(item.kind == "swap_idea" for item in alternatives)
    assert all(item.source == "curated" and item.brand is None for item in alternatives)


def test_grade_c_returns_swaps_for_high_sugar_beverage() -> None:
    """A C-grade drink above the beverage sugar limit gets curated swaps."""
    alternatives = suggest_alternatives(
        ExtractedLabel(
            product_name="Fruit drink",
            nutrition=NutritionFacts(sugars_g=10.6, basis="per_100ml"),
        ),
        ScoreResult(grade="C"),
        "soft_drinks",
    )

    assert len(alternatives) == 2


@pytest.mark.parametrize("grade", ["A", "B"])
def test_top_grades_return_no_alternatives(grade: str) -> None:
    """Top-grade products do not receive alternatives."""
    assert (
        suggest_alternatives(
            ExtractedLabel(),
            ScoreResult(grade=grade),
            "soft_drinks",
        )
        == []
    )


def test_unknown_category_and_non_triggering_grade_return_no_swaps() -> None:
    """No swaps are fabricated for unknown categories or untriggered C grades."""
    label = ExtractedLabel(
        nutrition=NutritionFacts(sugars_g=2, sodium_mg=100, basis="per_100g")
    )
    assert suggest_alternatives(label, ScoreResult(grade="D"), None) == []
    assert suggest_alternatives(label, ScoreResult(grade="C"), "unknown") == []
    assert suggest_alternatives(label, ScoreResult(grade="C"), "soft_drinks") == []


def test_missing_or_empty_cache_is_an_empty_cache() -> None:
    """A missing or empty cache payload represents no better-product entries."""
    assert _parse_cache_json("").categories == {}
    assert _parse_cache_json("  ").categories == {}
    assert AlternativeCache().categories == {}


def test_malformed_cache_fails_pydantic_validation() -> None:
    """Malformed cache entries fail validation rather than being silently accepted."""
    with pytest.raises(ValidationError):
        _parse_cache_json(
            '{"categories":{"soft_drinks":[{"name":"Incomplete product"}]}}'
        )


def test_cache_file_validates_against_cache_schema() -> None:
    """The committed attributed cache file uses the validated cache shape."""
    from pathlib import Path

    data_path = Path(__file__).parents[1] / "backend" / "data"
    cache_path = data_path / "alternatives_cache.json"
    cache = AlternativeCache.model_validate_json(cache_path.read_text(encoding="utf-8"))
    category_ids = {
        category["id"]
        for category in json.loads(
            (data_path / "categories.json").read_text(encoding="utf-8")
        )
    }

    assert "Open Food Facts" in cache.attribution
    assert set(cache.categories).issubset(category_ids)
    for products in cache.categories.values():
        for product in products:
            assert product.grade in {"A", "B", "C", "D", "E"}
            assert 0 <= product.score_0_100 <= 100
            assert product.barcode.strip()


def _cached_product(
    name: str,
    barcode: str,
    brand: str | None,
    grade: str,
    score: int,
    sugars: float,
) -> CachedProduct:
    """Create a compact validated cache entry for selection tests."""
    return CachedProduct(
        name=name,
        brand=brand,
        barcode=barcode,
        grade=grade,
        score_0_100=score,
        key_nutrients_per_100g={
            "energy_kj": 150,
            "sugars_g": sugars,
            "saturated_fat_g": 0,
            "sodium_mg": 10,
            "fibre_g": 0,
            "protein_g": 0,
        },
        source="Open Food Facts",
        fetched_at="2026-01-01T00:00:00Z",
    )


def test_better_products_require_better_grade_or_fifteen_points(monkeypatch) -> None:
    """Cache selection accepts either a strictly better grade or a 15-point gain."""
    from backend import alternatives

    monkeypatch.setattr(
        alternatives,
        "_ALTERNATIVES_CACHE",
        AlternativeCache(
            categories={
                "soft_drinks": [
                    _cached_product("Better grade", "1", "A", "C", 60, 8),
                    _cached_product("Score gain", "2", "B", "D", 75, 7),
                    _cached_product("Too small gain", "3", "C", "D", 74, 6),
                ]
            }
        ),
    )
    label = ExtractedLabel(
        product_name="Scanned cola",
        nutrition=NutritionFacts(sugars_g=20, basis="per_100ml"),
    )

    products = [
        item
        for item in suggest_alternatives(
            label, ScoreResult(grade="D", score_0_100=60), "soft_drinks"
        )
        if item.kind == "better_product"
    ]

    assert [item.name for item in products] == ["Score gain", "Better grade"]
    reasons = {item.name: item.reason for item in products}
    assert reasons["Better grade"] == "about 60% less sugar per 100 ml"


def test_better_products_exclude_scanned_barcode_and_name(monkeypatch) -> None:
    """The scanned item is excluded when either its barcode or name matches."""
    from backend import alternatives

    monkeypatch.setattr(
        alternatives,
        "_ALTERNATIVES_CACHE",
        AlternativeCache(
            categories={
                "soft_drinks": [
                    _cached_product("Same barcode", "123", "A", "C", 90, 1),
                    _cached_product("Scanned Cola", "456", "B", "C", 90, 1),
                    _cached_product("Other", "789", "C", "C", 90, 1),
                ]
            }
        ),
    )
    products = suggest_alternatives(
        ExtractedLabel(
            product_name="scanned   cola",
            barcode="123",
            nutrition=NutritionFacts(sugars_g=20, basis="per_100ml"),
        ),
        ScoreResult(grade="D", score_0_100=50),
        "soft_drinks",
    )

    assert [item.name for item in products if item.kind == "better_product"] == [
        "Other"
    ]


def test_better_products_prefer_distinct_brands_and_limit_to_three(monkeypatch) -> None:
    """Selection favors distinct brands before filling the three-result limit."""
    from backend import alternatives

    monkeypatch.setattr(
        alternatives,
        "_ALTERNATIVES_CACHE",
        AlternativeCache(
            categories={
                "soft_drinks": [
                    _cached_product("A1", "1", "Brand A", "C", 95, 1),
                    _cached_product("A2", "2", "Brand A", "C", 94, 1),
                    _cached_product("B", "3", "Brand B", "C", 93, 1),
                    _cached_product("C", "4", "Brand C", "C", 92, 1),
                ]
            }
        ),
    )

    products = suggest_alternatives(
        ExtractedLabel(
            nutrition=NutritionFacts(sugars_g=20, basis="per_100ml")
        ),
        ScoreResult(grade="D", score_0_100=50),
        "soft_drinks",
    )

    better = [item for item in products if item.kind == "better_product"]
    assert [item.brand for item in better] == ["Brand A", "Brand B", "Brand C"]
    assert len(better) == 3


def test_better_products_exclude_scanned_product_and_cap_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Better-product recommendations exclude the scan and stop after three."""
    monkeypatch.setattr(
        alternatives,
        "_ALTERNATIVES_CACHE",
        AlternativeCache(
            categories={
                "soft_drinks": [
                    _cached_product("Scanned product", "123", "Brand S", "A", 99, 0),
                    _cached_product("Better 1", "1", "Brand 1", "C", 90, 2),
                    _cached_product("Better 2", "2", "Brand 2", "C", 89, 3),
                    _cached_product("Better 3", "3", "Brand 3", "C", 88, 4),
                    _cached_product("Better 4", "4", "Brand 4", "C", 87, 5),
                ]
            }
        ),
    )

    alternatives_found = suggest_alternatives(
        ExtractedLabel(
            product_name="Scanned product",
            barcode="123",
            nutrition=NutritionFacts(sugars_g=20, basis="per_100ml"),
        ),
        ScoreResult(grade="D", score_0_100=50),
        "soft_drinks",
    )
    better = [item for item in alternatives_found if item.kind == "better_product"]

    assert [item.name for item in better] == ["Better 1", "Better 2", "Better 3"]
    assert all(item.kind == "better_product" for item in better)
    assert len(better) == 3


@pytest.mark.parametrize("grade", ["A", "B"])
def test_top_grades_never_receive_better_products(grade: str, monkeypatch) -> None:
    """A and B grades never receive cache-based recommendations."""
    from backend import alternatives

    monkeypatch.setattr(
        alternatives,
        "_ALTERNATIVES_CACHE",
        AlternativeCache(
            categories={
                "soft_drinks": [
                    _cached_product("Better", "1", "A", "A", 100, 0)
                ]
            }
        ),
    )

    assert (
        suggest_alternatives(
            ExtractedLabel(), ScoreResult(grade=grade, score_0_100=95), "soft_drinks"
        )
        == []
    )


def test_empty_cache_preserves_phase_one_behavior(monkeypatch) -> None:
    """An empty product cache leaves the curated swap response unchanged."""
    from backend import alternatives

    monkeypatch.setattr(alternatives, "_ALTERNATIVES_CACHE", AlternativeCache())
    result = suggest_alternatives(
        ExtractedLabel(),
        ScoreResult(grade="D", score_0_100=30),
        "soft_drinks",
    )

    assert len(result) == 2
    assert all(item.kind == "swap_idea" for item in result)
