"""Approximation inspired by Nutri-Score (2017 general-food algorithm). Not an official certification."""

import re

from .schemas import ExtractedLabel, NutritionFacts, ScoreResult

NEGATIVE_THRESHOLDS = {
    "energy_kj": (335, 670, 1005, 1340, 1675, 2010, 2345, 2680, 3015, 3350),
    "sugars_g": (4.5, 9, 13.5, 18, 22.5, 27, 31, 36, 40, 45),
    "saturated_fat_g": (1, 2, 3, 4, 5, 6, 7, 8, 9, 10),
    "sodium_mg": (90, 180, 270, 360, 450, 540, 630, 720, 810, 900),
}
POSITIVE_THRESHOLDS = {
    "fibre_g": (0.9, 1.9, 2.8, 3.7, 4.7),
    "protein_g": (1.6, 3.2, 4.8, 6.4, 8.0),
}
FRUIT_VEG_THRESHOLDS = (40, 60, 80)
FRUIT_VEG_POINTS = (0, 1, 2, 5)
# These beverage tables come from the Nutri-Score 2017 beverage table and must
# be verified against the official specification.
BEVERAGE_ENERGY_THRESHOLDS = (0, 30, 60, 90, 120, 150, 180, 210, 240, 270)
BEVERAGE_SUGAR_THRESHOLDS = (0, 1.5, 3, 4.5, 6, 7.5, 9, 10.5, 12, 13.5)
BEVERAGE_FRUIT_VEG_THRESHOLDS = (40, 60, 80)
BEVERAGE_FRUIT_VEG_POINTS = (0, 2, 4, 10)
KEY_NUTRIENTS = (
    "energy_kj",
    "sugars_g",
    "saturated_fat_g",
    "sodium_mg",
    "fibre_g",
    "protein_g",
)
REQUIRED_BEVERAGE_NUTRIENTS = ("sugars_g", "saturated_fat_g", "sodium_mg")
_ENERGY_MACRONUTRIENT_NOTE = (
    "Energy does not match the macronutrients; a value may be misread"
)


def _points_for_thresholds(value: float, thresholds: tuple[float, ...]) -> int:
    """Count thresholds that the value strictly exceeds."""
    return sum(value > threshold for threshold in thresholds)


def _fruit_veg_points(percent: float) -> int:
    """Return general-food fruit and vegetable points for a stated percentage."""
    exceeded = _points_for_thresholds(percent, FRUIT_VEG_THRESHOLDS)
    return FRUIT_VEG_POINTS[exceeded]


def _beverage_fruit_veg_points(percent: float) -> int:
    """Return beverage fruit and vegetable points for a stated percentage."""
    exceeded = _points_for_thresholds(percent, BEVERAGE_FRUIT_VEG_THRESHOLDS)
    return BEVERAGE_FRUIT_VEG_POINTS[exceeded]


def _grade_for_score(final_score: int) -> str:
    """Map a general-food Nutri-Score-style score to a grade."""
    if final_score <= -1:
        return "A"
    if final_score <= 2:
        return "B"
    if final_score <= 10:
        return "C"
    if final_score <= 18:
        return "D"
    return "E"


def _beverage_grade(final_score: int) -> str:
    """Map a beverage final value to its specified grade bands."""
    if final_score <= 1:
        return "B"
    if final_score <= 5:
        return "C"
    if final_score <= 9:
        return "D"
    return "E"


def _scale_to_0_100(final_score: int) -> int:
    """Map the -15..40 general-food score range to a clamped, rounded 0..100."""
    scaled = (40 - final_score) * 100 / 55
    return max(0, min(100, int(scaled + 0.5)))


def _scale_beverage_to_0_100(final_score: int) -> int:
    """Map zero to 95 points and subtract five per final-score point."""
    return max(0, min(100, 95 - 5 * final_score))


def _normalize_nutrition(nutrition: NutritionFacts, notes: list[str]) -> NutritionFacts:
    """Convert per-serving nutrients and energy units to per-100 values."""
    values = nutrition.model_dump()
    if nutrition.basis == "per_serving":
        if nutrition.serving_size_g is not None and nutrition.serving_size_g > 0:
            factor = 100 / nutrition.serving_size_g
            notes.append(
                f"Per-serving values converted to per 100 g using a "
                f"{nutrition.serving_size_g:g} g serving."
            )
            for field in (*KEY_NUTRIENTS, "energy_kcal"):
                if values[field] is not None:
                    values[field] *= factor
        else:
            notes.append(
                "Serving size missing or invalid; per-100 g conversion unavailable."
            )
    elif nutrition.basis == "unknown":
        notes.append(
            "Nutrition basis is unknown; per-100 values could not be confirmed."
        )

    if values["energy_kj"] is None and values["energy_kcal"] is not None:
        values["energy_kj"] = values["energy_kcal"] * 4.184
        notes.append("Energy in kJ converted from kcal using 1 kcal = 4.184 kJ.")

    return NutritionFacts(**values)


def _unrated_reason(
    nutrition: NutritionFacts, values: dict[str, float | None], critical_count: int
) -> str:
    """Explain which minimum data required for a rating could not be confirmed."""
    missing: list[str] = []
    convertible_serving = (
        nutrition.basis == "per_serving"
        and nutrition.serving_size_g is not None
        and nutrition.serving_size_g > 0
    )
    if nutrition.basis not in {"per_100g", "per_100ml"} and not convertible_serving:
        missing.append("per-100 g/ml nutrition basis")
    if values["energy_kj"] is None:
        missing.append("energy")
    if critical_count < 2:
        missing.extend(
            name
            for field, name in (
                ("sugars_g", "sugars"),
                ("saturated_fat_g", "saturated fat"),
                ("sodium_mg", "sodium"),
            )
            if values[field] is None
        )
    missing_text = ", ".join(missing) or "energy and sufficient nutrition values"
    return (
        f"Could not read enough of the label (missing: {missing_text}). "
        "Retake a clearer photo of the nutrition table."
    )


def _is_plain_water(label: ExtractedLabel) -> bool:
    """Recognize plain water conservatively from its name and ingredient list."""
    name = label.product_name or ""
    has_water_name = re.search(r"\bwater\b", name, re.IGNORECASE) is not None
    if not has_water_name and not label.ingredients:
        return False

    plain_water_ingredients = {"water", "mineral water", "carbonated water"}
    ingredient_names = {
        ingredient.casefold().strip(" .,-") for ingredient in label.ingredients
    }
    if ingredient_names and not ingredient_names.issubset(plain_water_ingredients):
        return False

    flavor_markers = ("flavour", "flavor", "lemon", "lime", "fruit", "sweetened")
    return not any(marker in name.casefold() for marker in flavor_markers)


def score_label(label: ExtractedLabel) -> ScoreResult:
    """Calculate a deterministic grade when the label has enough usable data."""
    notes = list(label.extraction_notes)
    nutrition = _normalize_nutrition(label.nutrition, notes)
    values = nutrition.model_dump()
    breakdown: dict[str, int] = {}
    present_count = 0

    for nutrient in KEY_NUTRIENTS:
        value = values[nutrient]
        if value is None:
            breakdown[nutrient] = 0
            notes.append(f"Missing {nutrient}; no points added.")
            continue
        present_count += 1
        if nutrition.basis == "per_100ml" and nutrient == "energy_kj":
            thresholds = BEVERAGE_ENERGY_THRESHOLDS
        elif nutrition.basis == "per_100ml" and nutrient == "sugars_g":
            thresholds = BEVERAGE_SUGAR_THRESHOLDS
        else:
            thresholds = (
                NEGATIVE_THRESHOLDS[nutrient]
                if nutrient in NEGATIVE_THRESHOLDS
                else POSITIVE_THRESHOLDS[nutrient]
            )
        breakdown[nutrient] = _points_for_thresholds(value, thresholds)

    basis_is_usable = nutrition.basis in {"per_100g", "per_100ml"} or (
        nutrition.basis == "per_serving"
        and nutrition.serving_size_g is not None
        and nutrition.serving_size_g > 0
    )
    critical_count = sum(
        values[nutrient] is not None for nutrient in REQUIRED_BEVERAGE_NUTRIENTS
    )
    rated = basis_is_usable and values["energy_kj"] is not None and critical_count >= 2
    unrated_reason = (
        None
        if rated
        else _unrated_reason(nutrition, values, critical_count)
    )

    fruit_veg_percent = label.claimed_fruit_veg_percent
    is_beverage = nutrition.basis == "per_100ml"
    if fruit_veg_percent is None:
        breakdown["fruit_veg_percent"] = 0
        notes.append("Fruit/vegetable content not stated; assumed below 40%")
    else:
        breakdown["fruit_veg_percent"] = (
            _beverage_fruit_veg_points(fruit_veg_percent)
            if is_beverage
            else _fruit_veg_points(fruit_veg_percent)
        )

    negative_points = sum(breakdown[nutrient] for nutrient in NEGATIVE_THRESHOLDS)
    fibre_points = breakdown["fibre_g"]
    protein_points = breakdown["protein_g"]
    fruit_veg_points = breakdown["fruit_veg_percent"]
    max_fruit_veg_points = 10 if is_beverage else 5

    if negative_points < 11 or fruit_veg_points == max_fruit_veg_points:
        positive_points = fibre_points + protein_points + fruit_veg_points
        final_score = negative_points - positive_points
    else:
        positive_points = fibre_points + fruit_veg_points
        breakdown["protein_g"] = 0
        notes.append(
            f"Protein points ({protein_points}) not counted because negative "
            f"points >= 11 and fruit/veg points < {max_fruit_veg_points}."
        )
        final_score = negative_points - positive_points

    confidence = (
        "low"
        if not rated
        or nutrition.basis == "unknown"
        or (
            nutrition.basis == "per_serving"
            and (nutrition.serving_size_g is None or nutrition.serving_size_g <= 0)
        )
        or present_count < 4
        else "medium"
        if present_count < 6
        else "high"
    )
    if _ENERGY_MACRONUTRIENT_NOTE in notes:
        confidence = {"high": "medium", "medium": "low", "low": "low"}[confidence]

    if not rated:
        return ScoreResult(
            score_0_100=None,
            grade="N/A",
            rated=False,
            unrated_reason=unrated_reason,
            negative_points=negative_points,
            positive_points=positive_points,
            breakdown=breakdown,
            confidence=confidence,
            notes=notes,
        )

    is_plain_water = (
        is_beverage
        and _is_plain_water(label)
        and values["energy_kj"] == 0
        and values["sugars_g"] == 0
        and breakdown["sodium_mg"] == 0
    )
    if is_beverage:
        grade = "A" if is_plain_water else _beverage_grade(final_score)
        score_0_100 = 100 if is_plain_water else _scale_beverage_to_0_100(final_score)
    else:
        grade = _grade_for_score(final_score)
        score_0_100 = _scale_to_0_100(final_score)

    return ScoreResult(
        score_0_100=score_0_100,
        grade=grade,
        rated=True,
        negative_points=negative_points,
        positive_points=positive_points,
        breakdown=breakdown,
        confidence=confidence,
        notes=notes,
    )
