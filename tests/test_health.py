"""API health, upload-limit, and route contract tests."""

from fastapi.testclient import TestClient

from backend import main
from backend.config import Settings
from backend.schemas import ExtractedLabel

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


def test_analyze_text_returns_analysis_response(monkeypatch) -> None:
    """Text analysis returns the typed response while preserving raw input."""
    extracted = ExtractedLabel(product_name="Oats", ingredients=["whole grain oats"])
    monkeypatch.setattr(main, "extract_label", lambda _text: extracted)

    response = client.post("/analyze/text", json={"text": " Oats label "})

    assert response.status_code == 200
    assert response.json()["extracted"]["product_name"] == "Oats"
    assert response.json()["raw_ocr_text"] == "Oats label"
    assert response.json()["score"] is None


def test_analyze_image_returns_analysis_response(monkeypatch) -> None:
    """Image analysis keeps the OCR step isolated from the API test."""
    monkeypatch.setattr(main, "extract_text", lambda _image: "Label text")
    monkeypatch.setattr(
        main,
        "extract_label",
        lambda _text: ExtractedLabel(product_name="Test product"),
    )

    response = client.post(
        "/analyze/image",
        files={"file": ("label.png", b"image bytes", "image/png")},
    )

    assert response.status_code == 200
    assert response.json()["extracted"]["product_name"] == "Test product"
    assert response.json()["raw_ocr_text"] == "Label text"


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
