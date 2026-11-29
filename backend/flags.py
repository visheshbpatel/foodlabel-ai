"""Ingredient, allergen, and nutrient flag matching."""

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, TypeAdapter

from .schemas import ExtractedLabel, Flag

_Severity = Literal["info", "caution", "warning"]
_CATEGORY = Literal[
    "colour",
    "preservative",
    "sweetener",
    "flavour enhancer",
    "emulsifier/stabilizer",
    "antioxidant",
    "acidity regulator",
    "fat",
]


class _AdditiveEntry(BaseModel):
    """Validated curated additive matcher entry."""

    model_config = ConfigDict(extra="forbid")

    ins: str
    names: list[str]
    category: _CATEGORY
    severity: _Severity
    reason: str
    source_note: Literal["needs manual review"]


class _AllergenEntry(BaseModel):
    """Validated curated allergen matcher entry."""

    model_config = ConfigDict(extra="forbid")

    group: str
    keywords: list[str]


_DATA_DIRECTORY = Path(__file__).parent / "data"
_ADDITIVES = TypeAdapter(list[_AdditiveEntry]).validate_python(
    json.loads((_DATA_DIRECTORY / "additives.json").read_text(encoding="utf-8"))
)
_ALLERGENS = TypeAdapter(list[_AllergenEntry]).validate_python(
    json.loads((_DATA_DIRECTORY / "allergens.json").read_text(encoding="utf-8"))
)
_SEVERITY_ORDER = {"warning": 0, "caution": 1, "info": 2}


def _normalize(text: str) -> str:
    """Lowercase text and turn punctuation into token-separating spaces."""
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def _phrase_pattern(phrase: str) -> re.Pattern[str]:
    """Build a whole-word expression that tolerates punctuation and spacing."""
    tokens = re.findall(r"[a-z0-9]+", phrase.casefold())
    pattern = r"(?<![a-z0-9])" + r"\s+".join(map(re.escape, tokens))
    return re.compile(pattern + r"(?![a-z0-9])")


def _matches_phrase(text: str, phrase: str) -> bool:
    """Check a phrase using alphanumeric word boundaries."""
    return bool(_phrase_pattern(phrase).search(_normalize(text)))


def _matches_ins(text: str, number: str) -> bool:
    """Match an INS/E number or a standalone parenthesized number."""
    normalized_number = _normalize(number).replace(" ", "")
    if not normalized_number.isdigit():
        return False
    number_pattern = re.compile(
        rf"(?<![a-z0-9])(?:(?:ins|e)\s*)?0*{re.escape(normalized_number)}(?![a-z0-9])"
    )
    return bool(number_pattern.search(_normalize(text)))


def _normalized_nutrients(label: ExtractedLabel) -> dict[str, float | None]:
    """Return nutrient values on a per-100 basis when serving size is available."""
    nutrients = label.nutrition
    values = {
        "sugars_g": nutrients.sugars_g,
        "sodium_mg": nutrients.sodium_mg,
        "saturated_fat_g": nutrients.saturated_fat_g,
        "trans_fat_g": nutrients.trans_fat_g,
        "fibre_g": nutrients.fibre_g,
        "protein_g": nutrients.protein_g,
    }
    if nutrients.basis == "per_100g":
        return values
    if (
        nutrients.basis == "per_serving"
        and nutrients.serving_size_g is not None
        and nutrients.serving_size_g > 0
    ):
        factor = 100 / nutrients.serving_size_g
        return {
            name: value * factor if value is not None else None
            for name, value in values.items()
        }
    return {name: None for name in values}


def match_flags(label: ExtractedLabel) -> list[Flag]:
    """Match curated ingredient/allergen entries and nutrient thresholds."""
    ingredient_text = " ".join(label.ingredients)
    all_text = " ".join([ingredient_text, *label.allergen_statement])
    additive_flags: list[Flag] = []
    seen_additives: set[str] = set()

    for additive in _ADDITIVES:
        matched_name = next(
            (
                name
                for name in additive.names
                if _matches_phrase(ingredient_text, name)
            ),
            None,
        )
        matched_by_ins = _matches_ins(ingredient_text, additive.ins)
        if matched_name is None and not matched_by_ins:
            continue
        key = additive.ins.casefold()
        if key in seen_additives:
            continue
        seen_additives.add(key)
        additive_flags.append(
            Flag(
                name=additive.names[0],
                category="additive",
                severity=additive.severity,
                reason=additive.reason,
            )
        )

    capped_additives = additive_flags[:8]
    if len(additive_flags) > 8:
        capped_additives.append(
            Flag(
                name=f"+{len(additive_flags) - 8} more",
                category="additive",
                severity="info",
                reason="Additional matched additives are not shown.",
            )
        )

    allergen_flags = [
        Flag(
            name=allergen.group,
            category="allergen",
            severity="warning",
            reason=(
                "This ingredient or allergen statement indicates a potential "
                "allergen."
            ),
        )
        for allergen in _ALLERGENS
        if any(_matches_phrase(all_text, keyword) for keyword in allergen.keywords)
    ]

    nutrients = _normalized_nutrients(label)
    nutrient_flags: list[Flag] = []
    for name, threshold, display_name, unit in (
        ("sugars_g", 22.5, "High sugars", "g"),
        ("sodium_mg", 600, "High sodium", "mg"),
        ("saturated_fat_g", 5, "High saturated fat", "g"),
        ("trans_fat_g", 0.5, "High trans fat", "g"),
    ):
        value = nutrients[name]
        if value is not None and value > threshold:
            nutrient_flags.append(
                Flag(
                    name=display_name,
                    category="nutrient",
                    severity="caution",
                    reason=f"More than {threshold:g} {unit} per 100 g.",
                )
            )
    for name, threshold, display_name in (
        ("fibre_g", 6, "Good source of fibre"),
        ("protein_g", 10, "Good source of protein"),
    ):
        value = nutrients[name]
        if value is not None and value >= threshold:
            nutrient_flags.append(
                Flag(
                    name=display_name,
                    category="nutrient",
                    severity="info",
                    reason=f"At least {threshold:g} g per 100 g.",
                )
            )

    flags = capped_additives + allergen_flags + nutrient_flags
    unique_flags: list[Flag] = []
    seen_flags: set[tuple[str, str]] = set()
    for flag in flags:
        key = (flag.category, flag.name.casefold())
        if key not in seen_flags:
            unique_flags.append(flag)
            seen_flags.add(key)
    return sorted(
        unique_flags,
        key=lambda flag: (_SEVERITY_ORDER[flag.severity], flag.name.casefold()),
    )
