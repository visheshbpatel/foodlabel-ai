"""Tests for deterministic Nutri-Score-style label scoring."""

import pytest

from backend.schemas import ExtractedLabel, NutritionFacts
from backend.scoring import (
    NEGATIVE_THRESHOLDS,
    POSITIVE_THRESHOLDS,
    _scale_to_0_100,
    score_label,
)


@pytest.mark.parametrize(
    ("nutrient", "thresholds"),
    [*NEGATIVE_THRESHOLDS.items(), *POSITIVE_THRESHOLDS.items()],
)
def test_nutrient_thresholds_are_strict(nutrient, thresholds) -> None:
    """Values at each threshold do not earn another point."""
    for point, threshold in enumerate(thresholds):
        nutrients = {nutrient: threshold}
        result = score_label(
            ExtractedLabel(nutrition=NutritionFacts(**nutrients, basis="per_100g"))
        )
        assert result.breakdown[nutrient] == point

        nutrients[nutrient] = threshold + 0.01
        result = score_label(
            ExtractedLabel(nutrition=NutritionFacts(**nutrients, basis="per_100g"))
        )
        assert result.breakdown[nutrient] == point + 1


@pytest.mark.parametrize(
    ("percent", "expected_points"),
    [(40, 0), (40.01, 1), (60, 1), (60.01, 2), (80, 2), (80.01, 5)],
)
def test_fruit_vegetable_thresholds_are_strict(
    percent: float, expected_points: int
) -> None:
    """Fruit and vegetable points change only above their strict boundaries."""
    result = score_label(
        ExtractedLabel(
            nutrition=NutritionFacts(basis="per_100g"),
            claimed_fruit_veg_percent=percent,
        )
    )

    assert result.breakdown["fruit_veg_percent"] == expected_points


def test_protein_is_excluded_when_negative_points_are_elevated() -> None:
    """Protein points are not subtracted at N >= 11 unless V is 5."""
    label = ExtractedLabel(
        nutrition=NutritionFacts(
            energy_kj=1341,
            sugars_g=4.51,
            saturated_fat_g=0,
            sodium_mg=0,
            fibre_g=0,
            protein_g=8.1,
            basis="per_100g",
        ),
        claimed_fruit_veg_percent=0,
    )

    result = score_label(label)

    assert result.negative_points == 5

    label.nutrition.energy_kj = 3351
    result = score_label(label)
    assert result.negative_points == 11
    assert result.positive_points == 0
    assert result.breakdown["protein_g"] == 0
    assert (
        "Protein points (5) not counted because negative points >= 11 "
        "and fruit/veg points < 5."
    ) in result.notes
    assert result.grade == "D"


def test_protein_counts_when_fruit_vegetable_points_are_five() -> None:
    """At N >= 11, protein counts when fruit and vegetable points equal five."""
    result = score_label(
        ExtractedLabel(
            nutrition=NutritionFacts(
                energy_kj=3351,
                sugars_g=0,
                saturated_fat_g=0,
                sodium_mg=0,
                fibre_g=5,
                protein_g=8.1,
                basis="per_100g",
            ),
            claimed_fruit_veg_percent=81,
        )
    )

    assert result.positive_points == 15
    assert result.grade == "A"


def test_per_serving_values_convert_to_per_100_g() -> None:
    """Per-serving nutrients are scaled by the stated serving size."""
    result = score_label(
        ExtractedLabel(
            nutrition=NutritionFacts(
                energy_kj=500,
                sugars_g=2.26,
                saturated_fat_g=0.51,
                sodium_mg=45.1,
                fibre_g=0.46,
                protein_g=0.81,
                basis="per_serving",
                serving_size_g=50,
            ),
            claimed_fruit_veg_percent=45,
        )
    )

    assert result.breakdown == {
        "energy_kj": 2,
        "sugars_g": 1,
        "saturated_fat_g": 1,
        "sodium_mg": 1,
        "fibre_g": 1,
        "protein_g": 1,
        "fruit_veg_percent": 1,
    }
    assert any("converted to per 100 g" in note for note in result.notes)


def test_missing_nutrients_have_zero_points_and_lower_confidence() -> None:
    """Absent nutrients are explicit and reduce confidence."""
    result = score_label(ExtractedLabel(nutrition=NutritionFacts(basis="per_100g")))

    assert result.confidence == "low"
    assert result.grade == "B"
    assert result.negative_points == 0
    assert result.positive_points == 0
    assert len([note for note in result.notes if note.startswith("Missing ")]) == 6
    assert "Fruit/vegetable content not stated; assumed below 40%" in result.notes


@pytest.mark.parametrize(
    ("nutrient_count", "expected_confidence"),
    [(3, "low"), (4, "medium"), (5, "medium"), (6, "high")],
)
def test_confidence_tracks_key_nutrient_completeness(
    nutrient_count: int, expected_confidence: str
) -> None:
    """Confidence is determined by how many of the six key nutrients are present."""
    nutrient_values = {
        "energy_kj": 0,
        "sugars_g": 0,
        "saturated_fat_g": 0,
        "sodium_mg": 0,
        "fibre_g": 0,
        "protein_g": 0,
    }
    nutrition = NutritionFacts(
        **{
            name: value
            for index, (name, value) in enumerate(nutrient_values.items())
            if index < nutrient_count
        },
        basis="per_100g",
    )

    assert score_label(ExtractedLabel(nutrition=nutrition)).confidence == (
        expected_confidence
    )


def test_unconvertible_serving_data_has_low_confidence() -> None:
    """A missing serving size prevents conversion and forces low confidence."""
    result = score_label(
        ExtractedLabel(
            nutrition=NutritionFacts(
                sugars_g=2,
                basis="per_serving",
            )
        )
    )

    assert result.confidence == "low"
    assert any("Serving size missing" in note for note in result.notes)


def test_obviously_healthy_food_gets_a_or_b() -> None:
    """A low-negative, high-positive example earns a healthy grade."""
    result = score_label(
        ExtractedLabel(
            nutrition=NutritionFacts(
                energy_kj=300,
                sugars_g=2,
                saturated_fat_g=0.5,
                sodium_mg=80,
                fibre_g=5,
                protein_g=8,
                basis="per_100g",
            ),
            claimed_fruit_veg_percent=90,
        )
    )

    assert result.grade in {"A", "B"}


def test_obviously_unhealthy_food_gets_d_or_e() -> None:
    """A high-energy, high-sugar, high-salt example earns a poor grade."""
    result = score_label(
        ExtractedLabel(
            nutrition=NutritionFacts(
                energy_kj=4000,
                sugars_g=50,
                saturated_fat_g=11,
                sodium_mg=1000,
                fibre_g=0,
                protein_g=0,
                basis="per_100g",
            ),
            claimed_fruit_veg_percent=0,
        )
    )

    assert result.grade in {"D", "E"}


def test_requested_high_negative_points_regression() -> None:
    """The specified incomplete label has the expected score and confidence."""
    result = score_label(
        ExtractedLabel(
            nutrition=NutritionFacts(
                energy_kj=1980,
                sugars_g=24,
                saturated_fat_g=9,
                sodium_mg=480,
                protein_g=6.5,
                basis="per_100g",
            )
        )
    )

    assert result.negative_points == 23
    assert result.grade == "E"
    assert result.score_0_100 == 31
    assert result.confidence == "medium"
    assert result.positive_points == 0
    assert result.breakdown["protein_g"] == 0
    assert (
        "Protein points (4) not counted because negative points >= 11 "
        "and fruit/veg points < 5."
    ) in result.notes


def test_increasing_sugar_never_improves_score() -> None:
    """Increasing only sugar cannot lower final score or improve grade."""
    nutrition = NutritionFacts(
        energy_kj=0,
        sugars_g=4.5,
        saturated_fat_g=0,
        sodium_mg=0,
        fibre_g=0,
        protein_g=0,
        basis="per_100g",
    )
    low_sugar = score_label(ExtractedLabel(nutrition=nutrition))
    nutrition.sugars_g = 45.01
    high_sugar = score_label(ExtractedLabel(nutrition=nutrition))

    assert high_sugar.negative_points >= low_sugar.negative_points
    assert high_sugar.score_0_100 <= low_sugar.score_0_100


@pytest.mark.parametrize(
    ("final_score", "expected"),
    [(-20, 100), (-15, 100), (40, 0), (45, 0)],
)
def test_score_scaling_rounds_and_clamps(final_score: int, expected: int) -> None:
    """The linear score mapping clamps values outside the specified range."""
    assert _scale_to_0_100(final_score) == expected


def test_per_100ml_adds_beverage_note() -> None:
    """Beverage scoring is available but marked approximate."""
    result = score_label(
        ExtractedLabel(
            nutrition=NutritionFacts(
                energy_kj=100,
                sugars_g=1,
                saturated_fat_g=0,
                sodium_mg=0,
                fibre_g=0,
                protein_g=0,
                basis="per_100ml",
            )
        )
    )

    assert "Beverage scoring is approximate" in result.notes


def test_unknown_basis_forces_low_confidence_and_explains_basis() -> None:
    """Values with an unconfirmed basis still score but cannot be high confidence."""
    result = score_label(
        ExtractedLabel(
            nutrition=NutritionFacts(
                energy_kj=0,
                sugars_g=0,
                saturated_fat_g=0,
                sodium_mg=0,
                fibre_g=0,
                protein_g=0,
                basis="unknown",
            )
        )
    )

    assert result.confidence == "low"
    assert any("basis is unknown" in note for note in result.notes)
