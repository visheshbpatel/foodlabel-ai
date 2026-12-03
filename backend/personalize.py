"""Deterministic label checks against request-scoped food preferences."""

import json
import re
from pathlib import Path
from typing import Literal

from .schemas import (
    ExtractedLabel,
    Flag,
    PersonalReason,
    PersonalVerdict,
    ScoreResult,
    UserProfile,
)

_DATA_DIRECTORY = Path(__file__).parent / "data"
_DIET_KEYWORDS: dict[str, dict[str, list[str]]] = json.loads(
    (_DATA_DIRECTORY / "diet_keywords.json").read_text(encoding="utf-8")
)
_SEVERITY_ORDER = {"warning": 0, "caution": 1, "info": 2}
_GOAL_LABELS = {
    "low_sugar": "low sugar",
    "low_sodium": "low sodium",
    "low_saturated_fat": "low saturated fat",
    "high_protein": "high protein",
    "high_fibre": "high fibre",
    "avoid_additives": "avoid additives",
}


def _matches_keyword(text: str, keyword: str) -> bool:
    """Match a keyword as whole words while tolerating punctuation."""
    normalized_text = re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()
    tokens = re.findall(r"[a-z0-9]+", keyword.casefold())
    if not tokens:
        return False
    pattern = r"(?<![a-z0-9])" + r"\s+".join(map(re.escape, tokens))
    return re.search(pattern + r"(?![a-z0-9])", normalized_text) is not None


def _per_100_nutrients(label: ExtractedLabel) -> dict[str, float | None]:
    """Return supported nutrient values on a per-100 basis."""
    nutrition = label.nutrition
    values = {
        "sugars_g": nutrition.sugars_g,
        "sodium_mg": nutrition.sodium_mg,
        "saturated_fat_g": nutrition.saturated_fat_g,
        "protein_g": nutrition.protein_g,
        "fibre_g": nutrition.fibre_g,
    }
    if nutrition.basis in {"per_100g", "per_100ml"}:
        return values
    if (
        nutrition.basis == "per_serving"
        and nutrition.serving_size_g is not None
        and nutrition.serving_size_g > 0
    ):
        factor = 100 / nutrition.serving_size_g
        return {
            name: value * factor if value is not None else None
            for name, value in values.items()
        }
    return {name: None for name in values}


def _add_goal_reason(
    reasons: list[PersonalReason],
    goal: str,
    nutrient_values: dict[str, float | None],
    flags: list[Flag],
    label: ExtractedLabel,
) -> None:
    """Append the appropriate observation for one selected goal."""
    if goal == "avoid_additives":
        if any(
            flag.category == "additive"
            and flag.severity in {"caution", "warning"}
            for flag in flags
        ):
            reasons.append(
                PersonalReason(
                    text="The label includes an additive flagged for review.",
                    severity="caution",
                    kind="goal",
                )
            )
        elif not label.ingredients:
            reasons.append(
                PersonalReason(
                    text="Not enough data to check avoid additives.",
                    severity="info",
                    kind="goal",
                )
            )
        else:
            reasons.append(
                PersonalReason(
                    text="No additives needing review were flagged.",
                    severity="info",
                    kind="goal",
                )
            )
        return

    nutrient, unit, caution_limit, warning_limit = {
        "low_sugar": ("sugars_g", "g", 10, 22.5),
        "low_sodium": ("sodium_mg", "mg", 300, 600),
        "low_saturated_fat": ("saturated_fat_g", "g", 3, 5),
    }.get(goal, (None, "", 0, 0))
    if goal in {"low_sugar", "low_sodium", "low_saturated_fat"}:
        value = nutrient_values[nutrient] if nutrient is not None else None
        basis = "100 ml" if label.nutrition.basis == "per_100ml" else "100 g"
        if value is None:
            reasons.append(
                PersonalReason(
                    text=f"Not enough data to check {_GOAL_LABELS[goal]}.",
                    severity="info",
                    kind="goal",
                )
            )
        elif value > warning_limit:
            reasons.append(
                PersonalReason(
                    text=(
                        f"{_GOAL_LABELS[goal].replace('low ', '').capitalize()} "
                        f"is {value:g} {unit} per {basis}, above the "
                        f"{warning_limit:g} {unit} high limit."
                    ),
                    severity="warning",
                    kind="goal",
                )
            )
        elif value > caution_limit:
            reasons.append(
                PersonalReason(
                    text=(
                        f"{_GOAL_LABELS[goal].replace('low ', '').capitalize()} "
                        f"is {value:g} {unit} per {basis}, above your "
                        f"{caution_limit:g} {unit} target."
                    ),
                    severity="caution",
                    kind="goal",
                )
            )
        else:
            reasons.append(
                PersonalReason(
                    text=f"Within your {_GOAL_LABELS[goal]} target.",
                    severity="info",
                    kind="goal",
                )
            )
        return

    nutrient, minimum, caution_below = {
        "high_protein": ("protein_g", 10, 10),
        "high_fibre": ("fibre_g", 6, 3),
    }[goal]
    value = nutrient_values[nutrient]
    if value is None:
        reasons.append(
            PersonalReason(
                text=f"Not enough data to check {_GOAL_LABELS[goal]}.",
                severity="info",
                kind="goal",
            )
        )
    elif value >= minimum:
        basis = "100 ml" if label.nutrition.basis == "per_100ml" else "100 g"
        reasons.append(
            PersonalReason(
                text=(
                    f"Meets your {_GOAL_LABELS[goal]} goal at "
                    f"{value:g} g per {basis}."
                ),
                severity="info",
                kind="goal",
            )
        )
    elif value < caution_below or goal == "high_protein":
        reason_text = (
            "Not a high-protein food."
            if goal == "high_protein"
            else f"Fibre is below 3 g per 100 ({value:g} g)."
        )
        reasons.append(
            PersonalReason(text=reason_text, severity="caution", kind="goal")
        )


def _headline(
    verdict: Literal["good_fit", "okay", "not_recommended"],
    reasons: list[PersonalReason],
) -> str:
    """Create a short, stable headline from the verdict and its top reason."""
    if verdict == "not_recommended":
        top_reason = next(
            reason for reason in reasons if reason.severity == "warning"
        )
        summary = top_reason.text.partition(". ")[0]
        if not summary.endswith((".", "!", "?")):
            summary += "."
        return f"Not recommended: {summary}"
    if verdict == "okay":
        top_reason = next(
            reason for reason in reasons if reason.severity == "caution"
        )
        return f"Some preferences need attention: {top_reason.text}"
    missing_reason = next(
        (
            reason
            for reason in reasons
            if reason.text.startswith("Not enough data to check")
        ),
        None,
    )
    if missing_reason is not None:
        return f"Preference check incomplete: {missing_reason.text}"
    if reasons:
        return f"Good fit for your preferences: {reasons[0].text}"
    return "Good fit for your preferences."


def build_personal_verdict(
    label: ExtractedLabel,
    score: ScoreResult | None,
    flags: list[Flag],
    profile: UserProfile,
) -> PersonalVerdict:
    """Compare extracted label data with a profile without storing the profile."""
    reasons: list[PersonalReason] = []
    allergen_alerts: list[str] = []
    detected_allergens = {
        flag.name for flag in flags if flag.category == "allergen"
    }
    for allergen in profile.allergens_to_avoid:
        if allergen in detected_allergens:
            allergen_alerts.append(allergen)
            reasons.append(
                PersonalReason(
                    text=(
                        f"Contains {allergen}, which you chose to avoid. "
                        "Always double-check the physical pack."
                    ),
                    severity="warning",
                    kind="allergen",
                )
            )

    if profile.diet != "none":
        ingredient_text = " ".join(
            [*label.ingredients, *label.allergen_statement]
        )
        diet_groups = [
            _DIET_KEYWORDS["vegetarian"],
            *(
                [_DIET_KEYWORDS["vegan"]]
                if profile.diet == "vegan"
                else []
            ),
        ]
        if not ingredient_text.strip():
            reasons.append(
                PersonalReason(
                    text=f"Not enough data to check your {profile.diet} diet.",
                    severity="info",
                    kind="diet",
                )
            )
        else:
            for group in diet_groups:
                for item, keywords in group.items():
                    if any(
                        _matches_keyword(ingredient_text, keyword)
                        for keyword in keywords
                    ):
                        reasons.append(
                            PersonalReason(
                                text=(
                                    f"Contains {item}, which is not suitable "
                                    f"for a {profile.diet} diet."
                                ),
                                severity="warning",
                                kind="diet",
                            )
                        )
            for item, keywords in _DIET_KEYWORDS["uncertain"].items():
                if any(
                    _matches_keyword(ingredient_text, keyword)
                    for keyword in keywords
                ):
                    reasons.append(
                        PersonalReason(
                            text=f"{item} may be animal-derived.",
                            severity="info",
                            kind="diet",
                        )
                    )

    nutrient_values = _per_100_nutrients(label)
    for goal in profile.goals:
        _add_goal_reason(reasons, goal, nutrient_values, flags, label)

    if any(reason.severity == "warning" for reason in reasons):
        verdict: Literal["good_fit", "okay", "not_recommended"] = "not_recommended"
    elif any(reason.severity == "caution" for reason in reasons):
        verdict = "okay"
    else:
        verdict = "good_fit"

    reasons.sort(key=lambda reason: _SEVERITY_ORDER[reason.severity])
    return PersonalVerdict(
        verdict=verdict,
        headline=_headline(verdict, reasons),
        reasons=reasons,
        allergen_alerts=allergen_alerts,
    )
