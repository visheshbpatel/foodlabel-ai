"""Tests for deterministic profile-specific label assessments."""

import pytest
from pydantic import ValidationError

from backend.flags import match_flags
from backend.personalize import build_personal_verdict
from backend.schemas import ExtractedLabel, NutritionFacts, UserProfile


def _verdict(label: ExtractedLabel, profile: UserProfile):
    """Build a verdict using the same detected flags as the API."""
    return build_personal_verdict(label, None, match_flags(label), profile)


def test_avoided_allergen_in_ingredients_and_may_contain_statement() -> None:
    """Declared and precautionary allergen matches become warning alerts."""
    label = ExtractedLabel(
        ingredients=["wheat flour"],
        allergen_statement=["May contain peanuts"],
    )
    verdict = _verdict(
        label,
        UserProfile(allergens_to_avoid=["Cereals containing gluten", "Peanut"]),
    )

    assert verdict.verdict == "not_recommended"
    assert verdict.allergen_alerts == ["Cereals containing gluten", "Peanut"]
    assert verdict.reasons[0].text == (
        "Contains Cereals containing gluten, which you chose to avoid. "
        "Always double-check the physical pack."
    )
    assert verdict.headline == (
        "Not recommended: Contains Cereals containing gluten, "
        "which you chose to avoid."
    )
    assert all(reason.severity == "warning" for reason in verdict.reasons)


def test_diet_lists_distinguish_definite_and_uncertain_items() -> None:
    """Animal ingredients warn while ambiguous ingredients remain informational."""
    verdict = _verdict(
        ExtractedLabel(ingredients=["gelatin", "natural flavour", "INS 471"]),
        UserProfile(diet="vegan"),
    )

    assert verdict.verdict == "not_recommended"
    assert any("gelatin" in reason.text for reason in verdict.reasons)
    uncertain = [
        reason.text for reason in verdict.reasons if reason.severity == "info"
    ]
    assert "natural flavour may be animal-derived." in uncertain
    assert "mono- and diglycerides (INS 471) may be animal-derived." in uncertain


def test_vegetarian_profile_detects_carmine_ins_120() -> None:
    """Carmine is treated as unsuitable for a vegetarian diet."""
    verdict = _verdict(
        ExtractedLabel(ingredients=["carmine (INS 120)"]),
        UserProfile(diet="vegetarian"),
    )

    assert verdict.verdict == "not_recommended"
    assert any("carmine (INS 120)" in reason.text for reason in verdict.reasons)


@pytest.mark.parametrize(
    ("goal", "nutrient", "target", "warning_limit"),
    [
        ("low_sugar", "sugars_g", 10, 22.5),
        ("low_sodium", "sodium_mg", 300, 600),
        ("low_saturated_fat", "saturated_fat_g", 3, 5),
    ],
)
def test_low_nutrient_goal_thresholds(
    goal: str, nutrient: str, target: float, warning_limit: float
) -> None:
    """Low nutrient goals use strict caution and warning thresholds."""
    verdicts = [
        _verdict(
            ExtractedLabel(
                nutrition=NutritionFacts(**{nutrient: value}, basis="per_100g")
            ),
            UserProfile(goals=[goal]),
        ).verdict
        for value in (target, target + 0.01, warning_limit, warning_limit + 0.01)
    ]

    assert verdicts == ["good_fit", "okay", "okay", "not_recommended"]


def test_positive_goals_thresholds_and_missing_nutrients() -> None:
    """High-protein and high-fibre goals report positives and cautious shortfalls."""
    protein = _verdict(
        ExtractedLabel(nutrition=NutritionFacts(protein_g=10, basis="per_100g")),
        UserProfile(goals=["high_protein"]),
    )
    low_protein = _verdict(
        ExtractedLabel(nutrition=NutritionFacts(protein_g=9, basis="per_100g")),
        UserProfile(goals=["high_protein"]),
    )
    fibre = _verdict(
        ExtractedLabel(nutrition=NutritionFacts(fibre_g=6, basis="per_100g")),
        UserProfile(goals=["high_fibre"]),
    )
    low_fibre = _verdict(
        ExtractedLabel(nutrition=NutritionFacts(fibre_g=2.9, basis="per_100g")),
        UserProfile(goals=["high_fibre"]),
    )
    missing = _verdict(
        ExtractedLabel(nutrition=NutritionFacts(basis="unknown")),
        UserProfile(goals=["high_protein", "high_fibre"]),
    )

    assert protein.reasons[0].severity == "info"
    assert low_protein.verdict == "okay"
    assert fibre.reasons[0].severity == "info"
    assert low_fibre.verdict == "okay"
    assert [reason.text for reason in missing.reasons] == [
        "Not enough data to check high protein.",
        "Not enough data to check high fibre.",
    ]
    assert missing.verdict == "good_fit"
    assert "incomplete" in missing.headline.casefold()


def test_per_100ml_goal_uses_the_reported_basis() -> None:
    """Beverage nutrient values use the same per-100 thresholds."""
    verdict = _verdict(
        ExtractedLabel(
            nutrition=NutritionFacts(sugars_g=12, basis="per_100ml")
        ),
        UserProfile(goals=["low_sugar"]),
    )

    assert verdict.verdict == "okay"
    assert "per 100 ml" in verdict.reasons[0].text


def test_avoid_additives_uses_flag_severity_and_missing_ingredients() -> None:
    """Only caution/warning additive flags caution; absent ingredients are unknown."""
    flagged = _verdict(
        ExtractedLabel(ingredients=["INS 102"]),
        UserProfile(goals=["avoid_additives"]),
    )
    clear = _verdict(
        ExtractedLabel(ingredients=["water"]),
        UserProfile(goals=["avoid_additives"]),
    )
    missing = _verdict(
        ExtractedLabel(),
        UserProfile(goals=["avoid_additives"]),
    )

    assert flagged.verdict == "okay"
    assert clear.verdict == "good_fit"
    assert missing.reasons[0].text == "Not enough data to check avoid additives."


def test_warning_takes_precedence_over_goal_caution() -> None:
    """A selected allergen warning outranks a separate goal caution."""
    label = ExtractedLabel(
        ingredients=["wheat flour"],
        nutrition=NutritionFacts(sugars_g=12, basis="per_100g"),
    )
    verdict = _verdict(
        label,
        UserProfile(
            allergens_to_avoid=["Cereals containing gluten"],
            goals=["low_sugar"],
        ),
    )

    assert verdict.verdict == "not_recommended"
    assert verdict.reasons[0].severity == "warning"


def test_profile_rejects_unknown_allergens_and_extra_health_fields() -> None:
    """Profiles accept curated allergen groups and forbid unrequested conditions."""
    assert UserProfile(
        allergens_to_avoid=["Cereals containing gluten"]
    ).allergens_to_avoid == ["Cereals containing gluten"]
    with pytest.raises(ValidationError, match="allergen group names"):
        UserProfile(allergens_to_avoid=["Wheat"])
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        UserProfile(health_conditions=["diabetes"])
