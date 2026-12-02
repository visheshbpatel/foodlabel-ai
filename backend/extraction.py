"""Label-text extraction service."""

import json

from .llm import chat_json
from .schemas import ExtractedLabel, NutritionFacts

EXTRACTION_PROMPT_VERSION = "v2"
EXTRACTION_SYSTEM_PROMPT = f"""You are a food-label data extractor. Read noisy OCR
text from a packaged-food label and return ONLY a JSON object matching this
Pydantic schema:
{json.dumps(ExtractedLabel.model_json_schema(), indent=2)}

Rules:
- Copy numbers exactly as printed; never guess missing values. Use null for
  missing numeric fields, [] for missing lists, and "unknown" for an unknown
  nutrition basis.
- Return ingredients as a clean, ordered list. Flatten bracketed sub-ingredients
  into the list while preserving their names and parent context, for example
  "Emulsifier (INS 322)". Keep INS/E numbers such as "INS 330" exactly.
- Set nutrition.basis to per_100g, per_100ml, per_serving, or unknown based on
  the stated basis ("per 100 g", "per 100 ml", or "per serving").
- If the label shows several columns (such as per 100 g, per serving, and
  % RDA), always extract the per 100 g or per 100 ml column, set basis
  accordingly, and never mix values from different columns.
- Preserve decimal points exactly as printed. If a value looks implausible
  (for example 229 g of sugars per 100 g), return null for that value and
  explain the issue in extraction_notes.
- Extract salt in salt_g and sodium in sodium_mg. If sodium is absent and salt
  is present, set sodium_mg to salt_g * 400 and add a clear conversion note to
  extraction_notes. Do not replace printed sodium with converted salt.
- If only energy_kcal or energy_kj is present, fill the other using
  1 kcal = 4.184 kJ and add a conversion note. Preserve printed energy values.
- Extract a stated fruit, vegetable, nut, or legume percentage into
  claimed_fruit_veg_percent; otherwise use null.
- Do not add health scores or information not supported by the label."""

_NON_NEGATIVE_FIELDS = (
    "energy_kj",
    "energy_kcal",
    "protein_g",
    "carbs_g",
    "sugars_g",
    "added_sugars_g",
    "fat_g",
    "saturated_fat_g",
    "trans_fat_g",
    "fibre_g",
    "salt_g",
    "sodium_mg",
    "serving_size_g",
)
_PER_100G_MASS_FIELDS = (
    "protein_g",
    "carbs_g",
    "sugars_g",
    "added_sugars_g",
    "fat_g",
    "saturated_fat_g",
    "trans_fat_g",
    "fibre_g",
    "salt_g",
)


def _add_note(notes: list[str], note: str) -> None:
    """Append a note only when it is not already present."""
    if note not in notes:
        notes.append(note)


def _post_process(label: ExtractedLabel) -> ExtractedLabel:
    """Normalize extracted values and record inconsistencies."""
    notes = list(label.extraction_notes)
    nutrition_values = label.nutrition.model_dump()

    for field in _NON_NEGATIVE_FIELDS:
        value = nutrition_values[field]
        if value is not None and value < 0:
            nutrition_values[field] = None
            _add_note(notes, f"Negative {field} value discarded.")

    if label.nutrition.basis in {"per_100g", "per_100ml"}:
        for field in _PER_100G_MASS_FIELDS:
            value = nutrition_values[field]
            if value is not None and value > 100:
                nutrition_values[field] = None
                _add_note(
                    notes,
                    f"Per-100 g/ml {field} value over 100 g discarded.",
                )

    percent = label.claimed_fruit_veg_percent
    if percent is not None and percent < 0:
        percent = None
        _add_note(notes, "Negative claimed fruit/vegetable percentage discarded.")
    elif percent is not None and percent > 100:
        percent = None
        _add_note(notes, "Claimed fruit/vegetable percentage over 100 discarded.")

    if nutrition_values["sodium_mg"] is None and nutrition_values["salt_g"] is not None:
        nutrition_values["sodium_mg"] = nutrition_values["salt_g"] * 400
        _add_note(
            notes,
            "Sodium estimated from salt using salt_g * 400 because sodium was absent.",
        )

    if nutrition_values["energy_kj"] is None and nutrition_values["energy_kcal"] is not None:
        nutrition_values["energy_kj"] = nutrition_values["energy_kcal"] * 4.184
        _add_note(notes, "Energy in kJ converted from kcal using 1 kcal = 4.184 kJ.")
    elif (
        nutrition_values["energy_kcal"] is None
        and nutrition_values["energy_kj"] is not None
    ):
        nutrition_values["energy_kcal"] = nutrition_values["energy_kj"] / 4.184
        _add_note(notes, "Energy in kcal converted from kJ using 1 kcal = 4.184 kJ.")

    energy_kcal = nutrition_values["energy_kcal"]
    protein = nutrition_values["protein_g"]
    carbs = nutrition_values["carbs_g"]
    fat = nutrition_values["fat_g"]
    if (
        energy_kcal is not None
        and protein is not None
        and carbs is not None
        and fat is not None
    ):
        macro_energy = 4 * (protein + carbs) + 9 * fat
        if (
            macro_energy == 0 and energy_kcal != 0
        ) or (
            macro_energy > 0
            and abs(energy_kcal - macro_energy) / macro_energy > 0.35
        ):
            _add_note(
                notes,
                "Energy does not match the macronutrients; a value may be misread",
            )

    sugars = nutrition_values["sugars_g"]
    carbs = nutrition_values["carbs_g"]
    if sugars is not None and carbs is not None and sugars > carbs:
        _add_note(notes, "Sugars exceed carbohydrates; both extracted values retained.")

    seen_ingredients: set[str] = set()
    ingredients: list[str] = []
    for ingredient in label.ingredients:
        cleaned = ingredient.strip()
        key = cleaned.casefold()
        if cleaned and key not in seen_ingredients:
            ingredients.append(cleaned)
            seen_ingredients.add(key)

    return label.model_copy(
        update={
            "ingredients": ingredients,
            "nutrition": NutritionFacts(**nutrition_values),
            "claimed_fruit_veg_percent": percent,
            "extraction_notes": notes,
        }
    )


def extract_label(ocr_text: str) -> ExtractedLabel:
    """Extract the structured label fields from OCR or pasted text."""
    extracted = chat_json(EXTRACTION_SYSTEM_PROMPT, ocr_text[:8000], ExtractedLabel)
    return _post_process(extracted)


def data_completeness(label: ExtractedLabel) -> float:
    """Return the share of key nutrients present in the extracted label."""
    nutrition = label.nutrition
    present = (
        nutrition.energy_kj is not None or nutrition.energy_kcal is not None,
        nutrition.sugars_g is not None,
        nutrition.saturated_fat_g is not None,
        nutrition.sodium_mg is not None,
        nutrition.fibre_g is not None,
        nutrition.protein_g is not None,
    )
    return sum(present) / len(present)
