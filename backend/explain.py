"""Consumer-facing explanations built from computed label-analysis facts."""

import json
import logging

from fastapi import HTTPException
from openai import OpenAIError
from pydantic import BaseModel, Field

from .llm import chat_json
from .schemas import ExtractedLabel, Flag, ScoreResult

logger = logging.getLogger(__name__)
_EXPLANATION_SYSTEM_PROMPT = """Write 3-5 short sentences for a curious everyday
consumer. Use plain English and no jargon. The first sentence gives the verdict.
Mention the 1-2 biggest drivers of the score, important flags, and one practical
tip such as portion size or an alternative type of product. Never change,
recompute, or contradict any provided numbers. Make no medical claims, diagnose
nobody, and do not bash a brand. End with nothing about disclaimers; the app
adds that. Return a JSON object with one string field named "explanation"."""

_KEY_NUTRIENTS = (
    "energy_kj",
    "sugars_g",
    "saturated_fat_g",
    "sodium_mg",
    "fibre_g",
    "protein_g",
)
_NUTRIENT_NAMES = {
    "energy_kj": "energy",
    "sugars_g": "sugars",
    "saturated_fat_g": "saturated fat",
    "sodium_mg": "sodium",
    "fibre_g": "fibre",
    "protein_g": "protein",
    "fruit_veg_percent": "fruit and vegetable content",
}


class _Explanation(BaseModel):
    """Validated explanation returned by the language model."""

    explanation: str = Field(min_length=1)


def _facts_json(label: ExtractedLabel, score: ScoreResult, flags: list[Flag]) -> str:
    """Serialize only computed score, flag, and key-nutrient facts."""
    facts = {
        "score": score.score_0_100,
        "grade": score.grade,
        "breakdown_points": score.breakdown,
        "flags": [flag.model_dump() for flag in flags],
        "key_nutrients": {
            "basis": label.nutrition.basis,
            **{name: getattr(label.nutrition, name) for name in _KEY_NUTRIENTS},
        },
    }
    return json.dumps(facts)


def _fallback_explanation(
    label: ExtractedLabel, score: ScoreResult, flags: list[Flag]
) -> str:
    """Build a concise explanation using only computed facts."""
    top_drivers = sorted(
        ((name, points) for name, points in score.breakdown.items() if points > 0),
        key=lambda item: (-item[1], item[0]),
    )[:2]
    if top_drivers:
        drivers = " and ".join(
            f"{_NUTRIENT_NAMES.get(name, name.replace('_', ' '))} ({points} points)"
            for name, points in top_drivers
        )
        driver_sentence = f"The largest point drivers are {drivers}."
    else:
        driver_sentence = "No breakdown category added points."

    notable_flags = [
        flag.name for flag in flags if flag.severity in {"warning", "caution"}
    ][:2]
    if not notable_flags:
        notable_flags = [flag.name for flag in flags[:2]]
    flag_sentence = (
        f"Flags to note: {', '.join(notable_flags)}."
        if notable_flags
        else "No flags were identified."
    )
    next_step_nutrient = next(
        (name for name in _KEY_NUTRIENTS if getattr(label.nutrition, name) is not None),
        None,
    )
    if next_step_nutrient is None:
        tip = "A practical next step is to try a smaller portion or compare a similar product."
    else:
        nutrient_name = _NUTRIENT_NAMES[next_step_nutrient]
        tip = (
            f"A practical next step is to check the portion size and compare "
            f"the listed {nutrient_name} with similar products."
        )
    return (
        f"This product has a {score.grade} grade and a score of "
        f"{score.score_0_100}/100. {driver_sentence} {flag_sentence} "
        f"{tip}"
    )


def _unrated_explanation(flags: list[Flag], reason: str | None) -> str:
    """Build a deterministic retake message for results that cannot be rated."""
    flag_names = [flag.name for flag in flags if flag.name][:2]
    flag_sentence = (
        f"Label highlights: {', '.join(flag_names)}."
        if flag_names
        else "Label highlights are still shown below."
    )
    return (
        "N/A / could not rate. "
        f"{reason or 'Retake a clearer photo of the nutrition table.'} "
        f"{flag_sentence}"
    )


def explain_result(label: ExtractedLabel, score: ScoreResult, flags: list[Flag]) -> str:
    """Explain a computed result without exposing raw label text to the LLM."""
    if not score.rated or score.score_0_100 is None:
        return _unrated_explanation(flags, score.unrated_reason)

    try:
        result = chat_json(
            _EXPLANATION_SYSTEM_PROMPT,
            _facts_json(label, score, flags),
            _Explanation,
        )
        return result.explanation
    except (HTTPException, OpenAIError):
        logger.warning("LLM explanation failed; using deterministic fallback.")
        return _fallback_explanation(label, score, flags)
