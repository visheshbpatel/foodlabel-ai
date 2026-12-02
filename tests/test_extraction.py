"""Tests for the label extraction service."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from backend import extraction
from backend.schemas import ExtractedLabel, NutritionFacts

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    ("filename", "label"),
    [
        (
            "biscuit_pack.txt",
            ExtractedLabel(
                product_name="Butter biscuits",
                ingredients=[
                    "Wheat flour",
                    "Sugar",
                    "Vegetable oil",
                    "Emulsifier (INS 322)",
                    "Raising agent (INS 500)",
                ],
                nutrition=NutritionFacts(
                    energy_kj=1980,
                    protein_g=6.2,
                    carbs_g=68,
                    sugars_g=24,
                    fat_g=18,
                    saturated_fat_g=9.5,
                    fibre_g=3.1,
                    salt_g=0.65,
                    sodium_mg=260,
                    basis="per_100g",
                ),
            ),
        ),
        (
            "noodle_pack.txt",
            ExtractedLabel(
                product_name="Instant noodles",
                ingredients=[
                    "Wheat flour",
                    "Palm oil",
                    "Salt",
                    "Flavour enhancer (INS 621)",
                ],
                nutrition=NutritionFacts(
                    energy_kj=1560,
                    protein_g=8,
                    carbs_g=45,
                    sugars_g=3,
                    saturated_fat_g=7,
                    sodium_mg=950,
                    fibre_g=2,
                    serving_size_g=70,
                    basis="per_serving",
                ),
            ),
        ),
        (
            "fruit_juice.txt",
            ExtractedLabel(
                product_name="Orange juice",
                ingredients=["Orange juice"],
                nutrition=NutritionFacts(
                    energy_kcal=46,
                    energy_kj=192.464,
                    carbs_g=11,
                    sugars_g=10.4,
                    basis="per_100ml",
                ),
                claimed_fruit_veg_percent=100,
            ),
        ),
    ],
)
def test_extract_label_uses_fixture_ocr_and_schema(
    monkeypatch, filename: str, label: ExtractedLabel
) -> None:
    """Extraction delegates fixture OCR text and returns its validated data."""
    ocr_text = (FIXTURES / filename).read_text(encoding="utf-8")
    chat_json = Mock(return_value=label)
    monkeypatch.setattr(extraction, "chat_json", chat_json)

    extracted = extraction.extract_label(ocr_text)

    chat_json.assert_called_once_with(
        extraction.EXTRACTION_SYSTEM_PROMPT,
        ocr_text[:8000],
        ExtractedLabel,
    )
    assert extracted.product_name == label.product_name
    assert extracted.ingredients == label.ingredients
    expected_nutrition = label.nutrition.model_dump()
    actual_nutrition = extracted.nutrition.model_dump()
    for field in ("energy_kj", "energy_kcal", "sodium_mg"):
        expected_nutrition.pop(field)
        actual_nutrition.pop(field)
    assert actual_nutrition == expected_nutrition
    if label.nutrition.energy_kcal is None and label.nutrition.energy_kj is not None:
        assert extracted.nutrition.energy_kcal == pytest.approx(
            label.nutrition.energy_kj / 4.184
        )
    else:
        assert extracted.nutrition.energy_kcal == label.nutrition.energy_kcal
    if label.nutrition.sodium_mg is None and label.nutrition.salt_g is not None:
        assert extracted.nutrition.sodium_mg == label.nutrition.salt_g * 400
    else:
        assert extracted.nutrition.sodium_mg == label.nutrition.sodium_mg
    assert extracted.claimed_fruit_veg_percent == label.claimed_fruit_veg_percent


def test_extraction_prompt_is_versioned_and_contains_schema() -> None:
    """The prompt describes the extraction rules and embeds the current schema."""
    assert extraction.EXTRACTION_PROMPT_VERSION == "v2"
    assert '"extraction_notes"' in extraction.EXTRACTION_SYSTEM_PROMPT
    assert '"salt_g"' in extraction.EXTRACTION_SYSTEM_PROMPT
    assert "1 kcal = 4.184 kJ" in extraction.EXTRACTION_SYSTEM_PROMPT
    assert "never guess" in extraction.EXTRACTION_SYSTEM_PROMPT
    assert "never mix values from different columns" in extraction.EXTRACTION_SYSTEM_PROMPT
    assert "Preserve decimal points exactly" in extraction.EXTRACTION_SYSTEM_PROMPT


def test_extract_label_converts_salt_to_sodium_and_kcal_to_kj(monkeypatch) -> None:
    """Missing canonical nutrient units are derived and documented."""
    label = ExtractedLabel(
        nutrition=NutritionFacts(salt_g=0.5, energy_kcal=100)
    )
    monkeypatch.setattr(extraction, "chat_json", Mock(return_value=label))

    extracted = extraction.extract_label("Nutrition label")

    assert extracted.nutrition.sodium_mg == 200
    assert extracted.nutrition.energy_kj == pytest.approx(418.4)
    assert any("salt_g * 400" in note for note in extracted.extraction_notes)
    assert any("4.184 kJ" in note for note in extracted.extraction_notes)


def test_post_process_clamps_negatives_dedupes_and_notes_inconsistencies(
    monkeypatch,
) -> None:
    """Impossible negatives are removed while questionable values are retained."""
    label = ExtractedLabel(
        ingredients=["Oats", " oats ", "Sugar", ""],
        claimed_fruit_veg_percent=-2,
        nutrition=NutritionFacts(
            sugars_g=12,
            carbs_g=10,
            protein_g=-1,
            sodium_mg=-3,
        ),
    )
    monkeypatch.setattr(extraction, "chat_json", Mock(return_value=label))

    extracted = extraction.extract_label("Nutrition label")

    assert extracted.ingredients == ["Oats", "Sugar"]
    assert extracted.claimed_fruit_veg_percent is None
    assert extracted.nutrition.protein_g is None
    assert extracted.nutrition.sodium_mg is None
    assert extracted.nutrition.sugars_g == 12
    assert any("Negative protein_g" in note for note in extracted.extraction_notes)
    assert any("Negative sodium_mg" in note for note in extracted.extraction_notes)
    assert any("Negative claimed" in note for note in extracted.extraction_notes)
    assert any("Sugars exceed carbohydrates" in note for note in extracted.extraction_notes)


def test_post_process_discards_mass_values_over_100g() -> None:
    """Per-100 g mass values above 100 are removed and documented."""
    extracted = extraction._post_process(
        ExtractedLabel(
            nutrition=NutritionFacts(
                sugars_g=229,
                protein_g=101,
                saturated_fat_g=4,
                basis="per_100g",
            )
        )
    )

    assert extracted.nutrition.sugars_g is None
    assert extracted.nutrition.protein_g is None
    assert extracted.nutrition.saturated_fat_g == 4
    assert any("sugars_g value over 100 g" in note for note in extracted.extraction_notes)
    assert any("protein_g value over 100 g" in note for note in extracted.extraction_notes)


def test_post_process_keeps_energy_and_notes_macro_mismatch() -> None:
    """Energy inconsistencies are surfaced without discarding the printed value."""
    extracted = extraction._post_process(
        ExtractedLabel(
            nutrition=NutritionFacts(
                energy_kcal=500,
                protein_g=10,
                carbs_g=20,
                fat_g=10,
                basis="per_100g",
            )
        )
    )

    assert extracted.nutrition.energy_kcal == 500
    assert any(
        note
        == "Energy does not match the macronutrients; a value may be misread"
        for note in extracted.extraction_notes
    )


def test_data_completeness_counts_energy_as_one_key_nutrient() -> None:
    """Either energy unit counts once toward the six key nutrients."""
    label = ExtractedLabel(
        nutrition=NutritionFacts(
            energy_kj=100,
            energy_kcal=24,
            sugars_g=5,
            protein_g=2,
        )
    )

    assert extraction.data_completeness(label) == pytest.approx(3 / 6)


def test_extract_label_truncates_long_input(monkeypatch) -> None:
    """Long OCR text is bounded before it is sent to the model."""
    chat_json = Mock(return_value=ExtractedLabel(product_name="Oats"))
    monkeypatch.setattr(extraction, "chat_json", chat_json)
    text = "label" * 2000

    extraction.extract_label(text)

    chat_json.assert_called_once_with(
        extraction.EXTRACTION_SYSTEM_PROMPT,
        text[:8000],
        ExtractedLabel,
    )
