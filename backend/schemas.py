"""Validated API schemas for food-label analysis."""

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_DATA_DIRECTORY = Path(__file__).parent / "data"
ALLERGEN_GROUPS = tuple(
    entry["group"]
    for entry in json.loads(
        (_DATA_DIRECTORY / "allergens.json").read_text(encoding="utf-8")
    )
)


class NutritionFacts(BaseModel):
    """Nutrition values and the basis on which they are reported."""

    energy_kj: float | None = None
    energy_kcal: float | None = None
    protein_g: float | None = None
    carbs_g: float | None = None
    sugars_g: float | None = None
    added_sugars_g: float | None = None
    fat_g: float | None = None
    saturated_fat_g: float | None = None
    trans_fat_g: float | None = None
    fibre_g: float | None = None
    salt_g: float | None = None
    sodium_mg: float | None = None
    basis: Literal["per_100g", "per_100ml", "per_serving", "unknown"] = "unknown"
    serving_size_g: float | None = None


class ExtractedLabel(BaseModel):
    """Information read from a packaged-food label."""

    product_name: str | None = None
    barcode: str | None = None
    ingredients: list[str] = Field(default_factory=list)
    nutrition: NutritionFacts = Field(default_factory=NutritionFacts)
    claimed_fruit_veg_percent: float | None = None
    allergen_statement: list[str] = Field(default_factory=list)
    extraction_notes: list[str] = Field(default_factory=list)


class ScoreResult(BaseModel):
    """Deterministic health score and its component points."""

    score_0_100: int | None = 0
    grade: Literal["A", "B", "C", "D", "E", "N/A"] = "E"
    rated: bool = True
    unrated_reason: str | None = None
    negative_points: int = 0
    positive_points: int = 0
    breakdown: dict[str, int] = Field(default_factory=dict)
    confidence: Literal["high", "medium", "low"] = "low"
    notes: list[str] = Field(default_factory=list)


class Flag(BaseModel):
    """A nutrient, allergen, or additive observation."""

    name: str = ""
    category: Literal["additive", "allergen", "nutrient"] = "nutrient"
    severity: Literal["info", "caution", "warning"] = "info"
    reason: str = ""


class UserProfile(BaseModel):
    """Optional, request-scoped food preferences; no health conditions are stored."""

    model_config = ConfigDict(extra="forbid")

    allergens_to_avoid: list[str] = Field(default_factory=list)
    diet: Literal["none", "vegetarian", "vegan"] = "none"
    goals: list[
        Literal[
            "low_sugar",
            "low_sodium",
            "low_saturated_fat",
            "high_protein",
            "high_fibre",
            "avoid_additives",
        ]
    ] = Field(default_factory=list)

    @field_validator("allergens_to_avoid")
    @classmethod
    def validate_allergen_groups(cls, values: list[str]) -> list[str]:
        """Only accept allergen groups from the curated matcher data."""
        invalid = [value for value in values if value not in ALLERGEN_GROUPS]
        if invalid:
            allowed = ", ".join(ALLERGEN_GROUPS)
            raise ValueError(f"must match allergen group names: {allowed}")
        return values


class PersonalReason(BaseModel):
    """One deterministic preference match or nutrition observation."""

    text: str
    severity: Literal["info", "caution", "warning"]
    kind: Literal["allergen", "diet", "goal"]


class PersonalVerdict(BaseModel):
    """Deterministic assessment against a request-scoped user profile."""

    verdict: Literal["good_fit", "okay", "not_recommended"]
    headline: str
    reasons: list[PersonalReason] = Field(default_factory=list)
    allergen_alerts: list[str] = Field(default_factory=list)


class Alternative(BaseModel):
    """One curated swap or a better-scoring packaged product."""

    kind: Literal["swap_idea", "better_product"]
    name: str
    brand: str | None = None
    reason: str
    grade: Literal["A", "B", "C", "D", "E"] | None = None
    score_0_100: int | None = None
    source: Literal["curated", "Open Food Facts"]


class AnalysisResponse(BaseModel):
    """Public response returned by the analysis endpoints."""

    extracted: ExtractedLabel = Field(default_factory=ExtractedLabel)
    score: ScoreResult | None = None
    flags: list[Flag] = Field(default_factory=list)
    explanation: str | None = None
    category: str | None = None
    alternatives: list[Alternative] = Field(default_factory=list)
    raw_ocr_text: str = ""
    extraction_source: Literal["vision", "ocr", "merged", "text"] = "text"
    disclaimer: str = "General guidance only, not medical advice."
    personal: PersonalVerdict | None = None
