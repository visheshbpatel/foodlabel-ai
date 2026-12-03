"""Focused tests for FoodLabel AI's reusable Streamlit render helpers."""

from unittest.mock import MagicMock, Mock

from backend.schemas import (
    Alternative,
    AnalysisResponse,
    Flag,
    NutritionFacts,
    PersonalVerdict,
    ScoreResult,
)
from frontend import components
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


def test_unrated_analysis_shows_retake_guidance_without_grade_badge(monkeypatch) -> None:
    """Unrated results use a neutral state instead of the colored grade badge."""
    streamlit = MagicMock()
    streamlit.expander.return_value = MagicMock()
    monkeypatch.setattr(components, "st", streamlit)
    badge = Mock()
    monkeypatch.setattr(components, "render_grade_badge", badge)
    response = AnalysisResponse(
        score=ScoreResult(
            score_0_100=None,
            grade="N/A",
            rated=False,
            unrated_reason=(
                "Could not read enough of the label. "
                "Retake a clearer photo of the nutrition table."
            ),
        )
    )

    components.render_analysis(response)

    badge.assert_not_called()
    rendered = " ".join(
        str(call.args[0])
        for call in streamlit.markdown.call_args_list
        if call.args
    )
    assert "N/A / could not rate" in rendered
    assert any("Retake a clearer photo" in str(call) for call in streamlit.caption.call_args_list)


def test_personal_verdict_renders_colored_card_and_allergen_banner(monkeypatch) -> None:
    """Personal results show a verdict alert and a separate red allergen banner."""
    streamlit = MagicMock()
    streamlit.container.return_value.__enter__.return_value = MagicMock()
    monkeypatch.setattr(components, "st", streamlit)
    personal = PersonalVerdict(
        verdict="not_recommended",
        headline="Not recommended: Contains milk.",
        allergen_alerts=["Milk"],
    )

    components.render_personal_verdict(personal)

    streamlit.error.assert_any_call(
        personal.headline,
        title="Not Recommended",
    )
    assert any(
        call.kwargs.get("title") == "Allergen alert"
        for call in streamlit.error.call_args_list
    )


def test_render_analysis_with_score_breakdown_and_personal_verdict(monkeypatch) -> None:
    """A complete analysis renders without raising from its score chart."""
    streamlit = MagicMock()
    streamlit.columns.return_value = (MagicMock(), MagicMock())
    monkeypatch.setattr(components, "st", streamlit)
    response = AnalysisResponse(
        extracted={
            "product_name": "Example food",
            "nutrition": {"basis": "per_100g"},
        },
        score=ScoreResult(
            score_0_100=80,
            grade="B",
            rated=True,
            negative_points=5,
            positive_points=2,
            breakdown={
                "energy_kj": 1,
                "sugars_g": 1,
                "saturated_fat_g": 1,
                "sodium_mg": 1,
                "fibre_g": 1,
                "protein_g": 1,
                "fruit_veg_percent": 1,
            },
            confidence="high",
        ),
        personal=PersonalVerdict(
            verdict="okay",
            headline="This food may fit your preferences.",
        ),
    )

    components.render_analysis(response)


def test_render_analysis_shows_better_alternatives_cards(monkeypatch) -> None:
    """Curated swaps render in bordered cards below the label highlights."""
    streamlit = MagicMock()
    streamlit.container.return_value.__enter__.return_value = MagicMock()
    monkeypatch.setattr(components, "st", streamlit)
    response = AnalysisResponse(
        category="soft_drinks",
        alternatives=[
            Alternative(
                kind="swap_idea",
                name="Plain water",
                reason="Water has no added sugars.",
                source="curated",
            )
        ],
    )

    components.render_analysis(response)

    assert any(
        call.args[0] == "Better alternatives"
        for call in streamlit.subheader.call_args_list
    )
    assert any(
        call.args[0] == "**Plain water**"
        for call in streamlit.markdown.call_args_list
    )
