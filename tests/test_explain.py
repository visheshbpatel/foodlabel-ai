"""Tests for computed-fact-only consumer explanations."""

import json
from unittest.mock import Mock

from fastapi import HTTPException

from backend import explain
from backend.schemas import ExtractedLabel, Flag, NutritionFacts, ScoreResult


def test_explain_result_sends_only_computed_facts_as_json(monkeypatch) -> None:
    """The model receives scores, flags, and nutrients but no label text."""
    label = ExtractedLabel(
        product_name="Private product name",
        ingredients=["private ingredient"],
        nutrition=NutritionFacts(
            energy_kj=1200,
            sugars_g=20,
            saturated_fat_g=2,
            sodium_mg=400,
            fibre_g=3,
            protein_g=4,
            basis="per_100g",
        ),
    )
    score = ScoreResult(
        score_0_100=62,
        grade="C",
        breakdown={"energy_kj": 3, "sugars_g": 4},
        confidence="high",
    )
    flags = [Flag(name="High sugars", category="nutrient", severity="caution")]
    chat_json = Mock(
        return_value=explain._Explanation(explanation="A plain-language result.")
    )
    monkeypatch.setattr(explain, "chat_json", chat_json)

    result = explain.explain_result(label, score, flags)

    assert result == "A plain-language result."
    system_prompt, user_json, response_model = chat_json.call_args.args
    facts = json.loads(user_json)
    assert response_model is explain._Explanation
    assert set(facts) == {
        "score",
        "grade",
        "breakdown_points",
        "flags",
        "key_nutrients",
    }
    assert facts["score"] == 62
    assert facts["grade"] == "C"
    assert facts["key_nutrients"]["sugars_g"] == 20
    assert facts["key_nutrients"]["basis"] == "per_100g"
    assert "private" not in user_json
    assert "3-5 short sentences" in system_prompt
    assert "Never change" in system_prompt
    chat_json.assert_called_once()


def test_explain_result_uses_deterministic_fallback_on_llm_failure(monkeypatch) -> None:
    """LLM errors fall back to an explanation derived from the same facts."""
    label = ExtractedLabel(
        nutrition=NutritionFacts(
            energy_kj=900,
            sugars_g=25,
            saturated_fat_g=3,
            sodium_mg=300,
            fibre_g=2,
            protein_g=4,
            basis="per_100g",
        )
    )
    score = ScoreResult(
        score_0_100=45,
        grade="D",
        breakdown={"sugars_g": 5, "energy_kj": 2},
    )
    flags = [Flag(name="High sugars", category="nutrient", severity="caution")]
    monkeypatch.setattr(
        explain,
        "chat_json",
        Mock(side_effect=HTTPException(502, "Model unavailable.")),
    )

    result = explain.explain_result(label, score, flags)

    assert "D grade" in result
    assert "45/100" in result
    assert "sugars (5 points)" in result
    assert "High sugars" in result
    assert "portion size" in result


def test_unrated_explanation_is_deterministic_and_does_not_call_llm(monkeypatch) -> None:
    """Unrated results receive retake guidance without a model call."""
    chat_json = Mock(side_effect=AssertionError("LLM must not be called"))
    monkeypatch.setattr(explain, "chat_json", chat_json)
    score = ScoreResult(
        score_0_100=None,
        grade="N/A",
        rated=False,
        unrated_reason=(
            "Could not read enough of the label (missing: energy). "
            "Retake a clearer photo of the nutrition table."
        ),
    )
    flags = [Flag(name="Contains peanuts", category="allergen", severity="warning")]

    result = explain.explain_result(ExtractedLabel(), score, flags)

    assert "N/A / could not rate" in result
    assert "Retake a clearer photo" in result
    assert "Contains peanuts" in result
    chat_json.assert_not_called()
