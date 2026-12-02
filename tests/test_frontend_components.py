"""Focused tests for FoodLabel AI's reusable Streamlit render helpers."""

from backend.schemas import AnalysisResponse, Flag, NutritionFacts, ScoreResult
from frontend.components import (
    build_breakdown_rows,
    missing_scored_nutrients,
    nutrition_table_rows,
    sort_flags,
)


def test_missing_scored_nutrients_uses_analysis_response_fields() -> None:
    """Missing-nutrient guidance follows the schema's extracted nutrition values."""
    response = AnalysisResponse(
        extracted={
            "nutrition": {
                "energy_kj": 420,
                "sugars_g": 8,
                "saturated_fat_g": 1.2,
                "sodium_mg": 180,
                "fibre_g": None,
                "protein_g": None,
            }
        }
    )

    assert missing_scored_nutrients(response) == ["Fibre", "Protein"]


def test_breakdown_rows_distinguish_concerns_from_benefits() -> None:
    """Beneficial points plot left and concern points plot right."""
    rows = build_breakdown_rows(
        ScoreResult(
            breakdown={
                "sugars_g": 3,
                "fibre_g": 2,
                "fruit_veg_percent": 1,
            }
        )
    )

    assert [(row["nutrient"], row["chart_points"], row["impact"]) for row in rows] == [
        ("of which sugars", 3, "Concern"),
        ("Fibre", -2, "Benefit"),
        ("Fruit and vegetables", -1, "Benefit"),
    ]


def test_flags_sort_by_severity_without_reordering_ties() -> None:
    """Warnings precede cautions and informational flags."""
    flags = [
        Flag(name="Info", severity="info"),
        Flag(name="First warning", severity="warning"),
        Flag(name="Caution", severity="caution"),
        Flag(name="Second warning", severity="warning"),
    ]

    assert [flag.name for flag in sort_flags(flags)] == [
        "First warning",
        "Second warning",
        "Caution",
        "Info",
    ]


def test_nutrition_table_rows_omit_missing_values_and_show_basis_fields() -> None:
    """Nutrition rows include extracted values and a reported serving size."""
    rows = nutrition_table_rows(
        NutritionFacts(
            energy_kcal=120,
            protein_g=4.5,
            serving_size_g=30,
        )
    )

    assert rows == [
        {"Nutrient": "Energy", "Amount": "120 kcal"},
        {"Nutrient": "Protein", "Amount": "4.5 g"},
        {"Nutrient": "Serving size", "Amount": "30 g"},
    ]
