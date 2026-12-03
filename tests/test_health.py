"""API health, upload-limit, and route contract tests."""

import json
import logging
from unittest.mock import Mock

from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import explain, extraction, main
from backend.config import Settings
from backend.pipeline import ImageExtractionResult
from backend.schemas import ExtractedLabel, NutritionFacts

client = TestClient(main.app)


def test_health_returns_ok() -> None:
    """The health endpoint reports the API as responsive."""
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_docs_are_available() -> None:
    """The generated OpenAPI docs remain available."""
    response = client.get("/docs")

    assert response.status_code == 200


def test_root_serves_web_frontend() -> None:
    """The root serves the plain HTML frontend."""
    response = client.get("/")

    assert response.status_code == 200
    assert "<!doctype html" in response.text.lower()
    assert "Scan a food label" in response.text


def test_analyze_text_returns_analysis_response(monkeypatch) -> None:
    """Text analysis runs every pipeline stage and excludes raw text from explanation."""
    extracted = ExtractedLabel(
        product_name="Oats",
        ingredients=["whole grain oats"],
        nutrition=NutritionFacts(
            energy_kj=1200,
            sugars_g=30,
            saturated_fat_g=1,
            sodium_mg=100,
            fibre_g=2,
            protein_g=3,
            basis="per_100g",
        ),
    )
    monkeypatch.setattr(extraction, "chat_json", lambda *_args: extracted)
    explanation_chat = Mock(
        return_value=explain._Explanation(explanation="A useful label explanation.")
    )
    monkeypatch.setattr(explain, "chat_json", explanation_chat)

    response = client.post("/analyze/text", json={"text": " Oats label "})

    assert response.status_code == 200
    assert response.json()["extracted"]["product_name"] == "Oats"
    assert response.json()["raw_ocr_text"] == "Oats label"
    assert response.json()["score"]["confidence"] == "high"
    assert response.json()["flags"][0]["name"] == "High sugars"
    assert response.json()["explanation"] == "A useful label explanation."
    assert response.json()["disclaimer"] == main.DISCLAIMER
    assert response.json()["extraction_source"] == "text"
    assert response.json()["personal"] is None
    assert response.headers["x-process-time-ms"]
    facts = json.loads(explanation_chat.call_args.args[1])
    assert facts["grade"] == response.json()["score"]["grade"]
    assert facts["key_nutrients"]["sugars_g"] == 30
    assert "Oats label" not in explanation_chat.call_args.args[1]
    assert "whole grain oats" not in explanation_chat.call_args.args[1]


def test_alternative_suggestion_failure_does_not_fail_analysis(monkeypatch) -> None:
    """Optional category/swap failures leave the scored API response available."""
    monkeypatch.setattr(
        extraction,
        "chat_json",
        lambda *_args: ExtractedLabel(
            product_name="Cola",
            nutrition=NutritionFacts(
                energy_kj=180,
                sugars_g=10.6,
                saturated_fat_g=0,
                sodium_mg=10,
                basis="per_100ml",
            ),
        ),
    )
    monkeypatch.setattr(
        explain,
        "chat_json",
        lambda *_args: explain._Explanation(explanation="A useful explanation."),
    )
    monkeypatch.setattr(
        main,
        "classify_category",
        Mock(side_effect=RuntimeError("classifier unavailable")),
    )

    response = client.post("/analyze/text", json={"text": "Cola label"})

    assert response.status_code == 200
    assert response.json()["score"]["grade"] in {"D", "E"}
    assert response.json()["category"] is None
    assert response.json()["alternatives"] == []


def test_analyze_image_returns_analysis_response(monkeypatch, caplog) -> None:
    """Image analysis returns the selected extraction source without network calls."""
    monkeypatch.setattr(
        main,
        "extract_image_label",
        lambda _images: ImageExtractionResult(
            label=ExtractedLabel(
                product_name="Test product",
                nutrition=NutritionFacts(
                    energy_kj=500,
                    sugars_g=4,
                    saturated_fat_g=1,
                    sodium_mg=50,
                    fibre_g=3,
                    protein_g=5,
                    basis="per_100g",
                ),
            ),
            source="vision",
            ocr_text="",
        ),
    )
    monkeypatch.setattr(
        explain,
        "chat_json",
        lambda *_args: explain._Explanation(explanation="A clear explanation."),
    )

    caplog.set_level(logging.INFO, logger="backend.main")
    response = client.post(
        "/analyze/image",
        files={"file": ("label.png", b"image bytes", "image/png")},
    )

    assert response.status_code == 200
    assert response.json()["extracted"]["product_name"] == "Test product"
    assert response.json()["raw_ocr_text"] == ""
    assert response.json()["extraction_source"] == "vision"
    assert response.json()["score"] is not None
    assert response.json()["explanation"] == "A clear explanation."
    assert response.headers["x-process-time-ms"]
    assert "image_request" in caplog.text
    assert "content_types=['image/png']" in caplog.text
    assert "sizes_kb=[0.01]" in caplog.text
    assert "extraction_seconds=" in caplog.text
    assert "request_seconds=" in caplog.text


def test_analyze_text_with_sparse_nutrition_is_unrated_without_llm(monkeypatch) -> None:
    """Sparse nutrition returns an explicit unrated response without explanation LLM."""
    monkeypatch.setattr(
        extraction,
        "chat_json",
        lambda *_args: ExtractedLabel(nutrition=NutritionFacts(basis="per_100g")),
    )
    explanation_chat = Mock(
        side_effect=AssertionError("Unrated results must not call the LLM")
    )
    monkeypatch.setattr(
        explain,
        "chat_json",
        explanation_chat,
    )

    response = client.post("/analyze/text", json={"text": "A short label"})

    assert response.status_code == 200
    assert response.json()["score"]["confidence"] == "low"
    assert response.json()["score"]["rated"] is False
    assert response.json()["score"]["grade"] == "N/A"
    assert response.json()["score"]["score_0_100"] is None
    assert "Retake a clearer photo" in response.json()["explanation"]
    explanation_chat.assert_not_called()


def test_analyze_text_survives_explanation_fallback(monkeypatch) -> None:
    """An unavailable explanation model does not fail the analysis endpoint."""
    monkeypatch.setattr(
        extraction,
        "chat_json",
        lambda *_args: ExtractedLabel(
            nutrition=NutritionFacts(
                energy_kj=900,
                sugars_g=25,
                saturated_fat_g=3,
                sodium_mg=300,
                fibre_g=2,
                protein_g=4,
                basis="per_100g",
            )
        ),
    )
    monkeypatch.setattr(
        explain,
        "chat_json",
        Mock(side_effect=HTTPException(502, "Model unavailable.")),
    )

    response = client.post("/analyze/text", json={"text": "Label facts"})

    assert response.status_code == 200
    assert "score of" in response.json()["explanation"]
    assert response.json()["disclaimer"] == main.DISCLAIMER


def test_analyze_text_reports_extraction_failure(monkeypatch) -> None:
    """Extraction failures are surfaced with a stage-specific response."""
    monkeypatch.setattr(
        extraction,
        "chat_json",
        Mock(side_effect=HTTPException(502, "Model unavailable.")),
    )

    response = client.post("/analyze/text", json={"text": "Label facts"})

    assert response.status_code == 502
    assert response.json()["detail"] == "Label extraction failed."


def test_analyze_image_rejects_low_quality_ocr(monkeypatch) -> None:
    """Image analysis surfaces the strategy's low-quality fallback response."""
    monkeypatch.setattr(
        main,
        "extract_image_label",
        lambda _images: (_ for _ in ()).throw(
            HTTPException(
                422,
                "Photo too blurry or dark. Retake with the nutrition table filling the frame.",
            )
        ),
    )

    response = client.post(
        "/analyze/image",
        files={"file": ("label.png", b"image bytes", "image/png")},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Photo too blurry or dark. Retake with the nutrition table filling the frame."
    )


def test_analyze_image_rejects_too_little_ocr_text(monkeypatch) -> None:
    """Image analysis rejects otherwise confident OCR with too few words."""
    monkeypatch.setattr(
        main,
        "extract_image_label",
        lambda _images: (_ for _ in ()).throw(
            HTTPException(
                422,
                "Photo too blurry or dark. Retake with the nutrition table filling the frame.",
            )
        ),
    )

    response = client.post(
        "/analyze/image",
        files={"file": ("label.png", b"image bytes", "image/png")},
    )

    assert response.status_code == 422


def test_analyze_image_returns_bad_request_for_invalid_image(monkeypatch) -> None:
    """Malformed image bytes are reported as a client error."""

    def reject_image(_images: list[bytes]) -> ImageExtractionResult:
        raise ValueError("The uploaded data is not a valid image.")

    monkeypatch.setattr(main, "extract_image_label", reject_image)

    response = client.post(
        "/analyze/image",
        files={"file": ("label.png", b"not an image", "image/png")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "The uploaded data is not a valid image."


def test_analyze_image_rejects_upload_over_configured_limit(monkeypatch) -> None:
    """Uploads larger than the configured maximum receive HTTP 413."""
    monkeypatch.setattr(
        main,
        "settings",
        Settings(_env_file=None, max_upload_mb=1),
    )

    response = client.post(
        "/analyze/image",
        files={"file": ("large.png", b"x" * (1024 * 1024 + 1), "image/png")},
    )

    assert response.status_code == 413


def test_analyze_image_rejects_request_over_hard_limit(monkeypatch) -> None:
    """Image requests above 8 MB receive a clear JSON error."""
    monkeypatch.setattr(
        main,
        "settings",
        Settings(_env_file=None, max_upload_mb=16),
    )

    response = client.post(
        "/analyze/image",
        files={"file": ("large.png", b"x" * (8 * 1024 * 1024 + 1), "image/png")},
    )

    assert response.status_code == 413
    assert response.json() == {
        "detail": "The uploaded request exceeds the 8 MB size limit."
    }


def test_meta_options_match_profile_schema() -> None:
    """Clients can load the curated profile choices from the metadata endpoint."""
    response = client.get("/meta/options")

    assert response.status_code == 200
    assert response.json() == {
        "allergens": list(main.ALLERGEN_GROUPS),
        "diets": ["none", "vegetarian", "vegan"],
        "goals": [
            "low_sugar",
            "low_sodium",
            "low_saturated_fat",
            "high_protein",
            "high_fibre",
            "avoid_additives",
        ],
    }


def test_analyze_text_personalizes_wheat_allergen(monkeypatch) -> None:
    """Wheat in a biscuit label triggers the selected gluten-group warning."""
    monkeypatch.setattr(
        extraction,
        "chat_json",
        lambda *_args: ExtractedLabel(
            product_name="Biscuit",
            ingredients=["wheat flour", "sugar"],
        ),
    )
    monkeypatch.setattr(
        explain,
        "chat_json",
        lambda *_args: explain._Explanation(explanation="Label explanation."),
    )

    response = client.post(
        "/analyze/text",
        json={
            "text": "Biscuit ingredients",
            "profile": {
                "allergens_to_avoid": ["Cereals containing gluten"],
                "diet": "none",
                "goals": [],
            },
        },
    )

    assert response.status_code == 200
    personal = response.json()["personal"]
    assert personal["verdict"] == "not_recommended"
    assert personal["allergen_alerts"] == ["Cereals containing gluten"]


def test_analyze_text_rejects_invalid_profile_with_clear_422() -> None:
    """Unknown allergen names in a submitted profile are rejected."""
    response = client.post(
        "/analyze/text",
        json={
            "text": "A label",
            "profile": {"allergens_to_avoid": ["Wheat"]},
        },
    )

    assert response.status_code == 422
    assert "Invalid profile" in response.json()["detail"]
    assert "allergen group names" in response.json()["detail"]


def test_analyze_image_rejects_malformed_profile() -> None:
    """The image form profile field must contain a valid JSON object."""
    response = client.post(
        "/analyze/image",
        files={"file": ("label.png", b"image bytes", "image/png")},
        data={"profile": "{bad json"},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "Invalid profile: malformed JSON."


def test_analyze_images_preserves_upload_order_and_profile(monkeypatch) -> None:
    """Multiple uploads pass through the shared image pipeline in form order."""
    received: list[bytes] = []

    def extract_images(images: list[bytes]) -> ImageExtractionResult:
        received.extend(images)
        return ImageExtractionResult(
            label=ExtractedLabel(ingredients=["wheat"]),
            source="ocr",
            ocr_text="first photo\n\nsecond photo",
        )

    monkeypatch.setattr(main, "extract_image_label", extract_images)
    monkeypatch.setattr(
        explain,
        "chat_json",
        lambda *_args: explain._Explanation(explanation="Label explanation."),
    )

    response = client.post(
        "/analyze/images",
        files=[
            ("files", ("front.png", b"first", "image/png")),
            ("files", ("back.png", b"second", "image/png")),
        ],
        data={
            "profile": (
                '{"allergens_to_avoid":["Cereals containing gluten"],'
                '"diet":"none","goals":[]}'
            )
        },
    )

    assert response.status_code == 200
    assert received == [b"first", b"second"]
    assert response.json()["raw_ocr_text"] == "first photo\n\nsecond photo"
    assert response.json()["personal"]["verdict"] == "not_recommended"


def test_analyze_images_rejects_more_than_three_uploads(monkeypatch) -> None:
    """The multi-image endpoint rejects requests beyond its three-photo limit."""
    extraction = Mock(side_effect=AssertionError("Pipeline must not run"))
    monkeypatch.setattr(main, "extract_image_label", extraction)

    response = client.post(
        "/analyze/images",
        files=[
            ("files", (f"label-{index}.png", b"image", "image/png"))
            for index in range(4)
        ],
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Upload between one and three images."
    extraction.assert_not_called()


def test_analyze_images_rejects_oversize_upload(monkeypatch) -> None:
    """Each image in a multi-photo request uses the configured upload limit."""
    monkeypatch.setattr(
        main,
        "settings",
        Settings(_env_file=None, max_upload_mb=1),
    )

    response = client.post(
        "/analyze/images",
        files=[
            ("files", ("small.png", b"small", "image/png")),
            ("files", ("large.png", b"x" * (1024 * 1024 + 1), "image/png")),
        ],
    )

    assert response.status_code == 413
