"""Tests for the offline Open Food Facts alternatives cache builder."""

import json
from pathlib import Path

from backend.alternatives import AlternativeCache, CachedProduct
from backend.category import get_category
from scripts import build_alternatives_cache as builder

_FIXTURE = Path(__file__).parent / "fixtures" / "off_product.json"


def test_off_product_conversion_normalizes_nutriments() -> None:
    """OFF sodium, salt, and energy units convert to the scored label schema."""
    product = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    category = get_category("fruit_juices_drinks")
    assert category is not None

    label = builder.off_product_to_label(product, category.nutrition_basis)

    assert label is not None
    assert label.nutrition.basis == "per_100ml"
    assert label.nutrition.sodium_mg == 120
    assert label.nutrition.salt_g == 0.3
    assert label.nutrition.energy_kj == 42 * 4.184
    assert label.nutrition.energy_kcal == 42

    del product["nutriments"]["sodium_100g"]
    salt_only_label = builder.off_product_to_label(product, "per_100g")
    assert salt_only_label is not None
    assert salt_only_label.nutrition.sodium_mg == 120
    assert salt_only_label.nutrition.basis == "per_100g"


def test_empty_build_result_does_not_replace_cached_products() -> None:
    """An empty refresh leaves the existing category entries untouched."""
    product = CachedProduct(
        name="Existing",
        brand="Brand",
        barcode="1",
        grade="C",
        score_0_100=60,
        key_nutrients_per_100g={"sugars_g": 2},
        source="Open Food Facts",
        fetched_at="2026-01-01T00:00:00Z",
    )
    cache = AlternativeCache(categories={"soft_drinks": [product]})

    replaced = builder.merge_category_products(cache, "soft_drinks", [])

    assert not replaced
    assert cache.categories["soft_drinks"] == [product]


def test_cache_schema_validates_scored_products() -> None:
    """The builder's serialized product fields satisfy the runtime cache schema."""
    product = CachedProduct(
        name="Fixture Product",
        brand="Fixture Brand",
        barcode="2",
        grade="B",
        score_0_100=85,
        key_nutrients_per_100g={
            "energy_kj": 100,
            "sugars_g": 1.5,
            "saturated_fat_g": 0.2,
            "sodium_mg": 20,
            "fibre_g": 2,
            "protein_g": 3,
        },
        source="Open Food Facts",
        fetched_at="2026-01-01T00:00:00Z",
    )
    payload = AlternativeCache(
        attribution=builder._ATTRIBUTION,
        categories={"soft_drinks": [product]},
    ).model_dump_json()

    parsed = AlternativeCache.model_validate_json(payload)

    assert parsed.categories["soft_drinks"][0].barcode == "2"
