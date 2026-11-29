"""API schema default and validation tests."""

import pytest
from pydantic import ValidationError

from backend.schemas import AnalysisResponse, ExtractedLabel, NutritionFacts


def test_models_have_independent_empty_safe_defaults() -> None:
    """Missing extracted fields serialize to stable empty values."""
    first = ExtractedLabel()
    second = ExtractedLabel()
    first.ingredients.append("oats")

    assert second.ingredients == []
    assert second.nutrition == NutritionFacts()
    assert AnalysisResponse().flags == []
    assert AnalysisResponse().disclaimer == (
        "General guidance only, not medical advice."
    )


def test_nutrition_basis_rejects_unknown_literal() -> None:
    """Nutrition basis is limited to the supported values."""
    with pytest.raises(ValidationError):
        NutritionFacts(basis="per_package")
