"""Approximation inspired by Nutri-Score (2017 general-food algorithm). Not an official certification."""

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
KEY_NUTRIENTS = (
    "energy_kj",
    "sugars_g",
    "saturated_fat_g",
    "sodium_mg",
    "fibre_g",
    "protein_g",
)


def _points_for_thresholds(value: float, thresholds: tuple[float, ...]) -> int:
    """Count thresholds that the value strictly exceeds."""
    return sum(value > threshold for threshold in thresholds)


def _fruit_veg_points(percent: float) -> int:
    """Return fruit and vegetable points for a stated percentage."""
    exceeded = _points_for_thresholds(percent, FRUIT_VEG_THRESHOLDS)
    return FRUIT_VEG_POINTS[exceeded]


def _grade_for_score(final_score: int) -> str:
    """Map a final Nutri-Score-style score to a grade."""
    if final_score <= -1:
        return "A"
    if final_score <= 2:
        return "B"
    if final_score <= 10:
        return "C"
    if final_score <= 18:
        return "D"
    return "E"


def _scale_to_0_100(final_score: int) -> int:
    """Map the -15..40 score range to a clamped, rounded 0..100 score."""
    scaled = (40 - final_score) * 100 / 55
    return max(0, min(100, int(scaled + 0.5)))


def _normalize_nutrition(nutrition: NutritionFacts, notes: list[str]) -> NutritionFacts:
    """Convert per-serving nutrients to a per-100 g basis when possible."""
    if nutrition.basis == "per_serving":
        if nutrition.serving_size_g is not None and nutrition.serving_size_g > 0:
            factor = 100 / nutrition.serving_size_g
            notes.append(
                f"Per-serving values converted to per 100 g using a "
                f"{nutrition.serving_size_g:g} g serving."
            )
            values = nutrition.model_dump()
            for field in KEY_NUTRIENTS:
                if values[field] is not None:
                    values[field] *= factor
            return NutritionFacts(**values)
        notes.append(
            "Serving size missing or invalid; per-100 g conversion unavailable."
        )
    elif nutrition.basis == "unknown":
        notes.append(
            "Nutrition basis is unknown; per-100 values could not be confirmed."
        )

    return nutrition


def score_label(label: ExtractedLabel) -> ScoreResult:
    """Calculate a deterministic Nutri-Score-style grade from an extracted label."""
    notes = list(label.extraction_notes)
    nutrition = _normalize_nutrition(label.nutrition, notes)
    values = nutrition.model_dump()
    breakdown: dict[str, int] = {}
    present_count = 0

    for nutrient in KEY_NUTRIENTS:
        value = values[nutrient]
        if value is None:
            breakdown[nutrient] = 0
            notes.append(f"Missing {nutrient}; assumed 0 points.")
            continue
        present_count += 1
        thresholds = (
            NEGATIVE_THRESHOLDS[nutrient]
            if nutrient in NEGATIVE_THRESHOLDS
            else POSITIVE_THRESHOLDS[nutrient]
        )
        breakdown[nutrient] = _points_for_thresholds(value, thresholds)

    fruit_veg_percent = label.claimed_fruit_veg_percent
    if fruit_veg_percent is None:
        breakdown["fruit_veg_percent"] = 0
        notes.append("Fruit/vegetable content not stated; assumed below 40%")
    else:
        breakdown["fruit_veg_percent"] = _fruit_veg_points(fruit_veg_percent)

    negative_points = sum(breakdown[nutrient] for nutrient in NEGATIVE_THRESHOLDS)
    fibre_points = breakdown["fibre_g"]
    protein_points = breakdown["protein_g"]
    fruit_veg_points = breakdown["fruit_veg_percent"]

    if negative_points < 11 or fruit_veg_points == 5:
        positive_points = fibre_points + protein_points + fruit_veg_points
        final_score = negative_points - positive_points
    else:
        positive_points = fibre_points + fruit_veg_points
        breakdown["protein_g"] = 0
        notes.append(
            f"Protein points ({protein_points}) not counted because negative "
            "points >= 11 and fruit/veg points < 5."
        )
        final_score = negative_points - positive_points

    if nutrition.basis == "per_100ml":
        notes.append("Beverage scoring is approximate")

    confidence = (
        "low"
        if nutrition.basis == "unknown"
        or (
            nutrition.basis == "per_serving"
            and (nutrition.serving_size_g is None or nutrition.serving_size_g <= 0)
        )
        or present_count < 4
        else "medium"
        if present_count < 6
        else "high"
    )

    return ScoreResult(
        score_0_100=_scale_to_0_100(final_score),
        grade=_grade_for_score(final_score),
        negative_points=negative_points,
        positive_points=positive_points,
        breakdown=breakdown,
        confidence=confidence,
        notes=notes,
    )
