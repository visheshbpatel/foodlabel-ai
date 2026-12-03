"""Tests for curated alternatives and optional cache validation."""

import pytest
from pydantic import ValidationError

from backend.alternatives import (
    AlternativeCache,
    _parse_cache_json,
    suggest_alternatives,
)
from backend.schemas import ExtractedLabel, NutritionFacts, ScoreResult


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
