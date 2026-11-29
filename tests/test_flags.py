"""Tests for ingredient, allergen, and nutrient flag matching."""

import pytest

from backend.flags import match_flags
from backend.schemas import ExtractedLabel, NutritionFacts


@pytest.mark.parametrize(
    "ingredient", ["INS 330", "INS330", "(330)", "E330", "E 330"]
)
def test_additive_ins_number_formats_match(ingredient: str) -> None:
    """Recognize common printed formats for an additive number."""
    flags = match_flags(ExtractedLabel(ingredients=[ingredient]))

    assert any(
        flag.category == "additive" and flag.name == "citric acid" for flag in flags
    )


def test_plain_ingredients_do_not_cause_false_positive_matches() -> None:
    """Ordinary ingredient wording does not match incidental substrings."""
    flags = match_flags(
        ExtractedLabel(
            ingredients=["water", "sugar", "salt", "wholegrain", "insensitive"]
        )
    )

    assert flags == []


def test_allergens_are_detected_in_ingredients_and_statement() -> None:
    """Allergen groups are detected from either extracted text field."""
    ingredient_flags = match_flags(ExtractedLabel(ingredients=["skimmed milk powder"]))
    statement_flags = match_flags(
        ExtractedLabel(allergen_statement=["Contains: groundnut and cashew"])
    )

    assert any(flag.name == "Milk" for flag in ingredient_flags)
    assert {flag.name for flag in statement_flags if flag.category == "allergen"} == {
        "Peanut",
        "Tree nuts",
    }


def test_nutrient_flags_use_strict_caution_and_inclusive_good_source_limits() -> None:
    """Nutrient alerts follow their stated thresholds."""
    label = ExtractedLabel(
        nutrition=NutritionFacts(
            sugars_g=22.51,
            sodium_mg=600,
            saturated_fat_g=5,
            trans_fat_g=0.51,
            fibre_g=6,
            protein_g=10,
            basis="per_100g",
        )
    )

    flags = match_flags(label)

    assert {flag.name for flag in flags if flag.category == "nutrient"} == {
        "High sugars",
        "High trans fat",
        "Good source of fibre",
        "Good source of protein",
    }


def test_per_serving_nutrients_are_normalized_before_threshold_matching() -> None:
    """Serving values are converted to per 100 g before nutrient checks."""
    label = ExtractedLabel(
        nutrition=NutritionFacts(
            sugars_g=12,
            basis="per_serving",
            serving_size_g=50,
        )
    )

    assert any(flag.name == "High sugars" for flag in match_flags(label))


def test_unknown_nutrition_basis_does_not_apply_per_100_g_thresholds() -> None:
    """Values without a comparable basis do not produce nutrient flags."""
    label = ExtractedLabel(
        nutrition=NutritionFacts(sugars_g=50, basis="unknown")
    )

    assert not any(flag.category == "nutrient" for flag in match_flags(label))


def test_flags_are_ordered_by_severity_and_additives_are_capped() -> None:
    """Warnings come first, and excess additive matches are summarized."""
    label = ExtractedLabel(
        ingredients=[
            "INS 171",
            "INS 102",
            "INS 211",
            "INS 202",
            "INS 223",
            "INS 250",
            "INS 251",
            "INS 220",
            "INS 950",
        ],
        allergen_statement=["Contains milk"],
    )

    flags = match_flags(label)

    assert any(flag.name == "Milk" for flag in flags)
    assert [flag.severity for flag in flags] == sorted(
        (flag.severity for flag in flags),
        key={"warning": 0, "caution": 1, "info": 2}.get,
    )
    additive_flags = [flag for flag in flags if flag.category == "additive"]
    assert len(additive_flags) == 9
    assert any(flag.name == "+1 more" for flag in additive_flags)
