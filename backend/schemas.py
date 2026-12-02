"""Validated API schemas for food-label analysis."""

from typing import Literal

from pydantic import BaseModel, Field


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


class AnalysisResponse(BaseModel):
    """Public response returned by the analysis endpoints."""

    extracted: ExtractedLabel = Field(default_factory=ExtractedLabel)
    score: ScoreResult | None = None
    flags: list[Flag] = Field(default_factory=list)
    explanation: str | None = None
    raw_ocr_text: str = ""
    extraction_source: Literal["vision", "ocr", "merged", "text"] = "text"
    disclaimer: str = "General guidance only, not medical advice."
