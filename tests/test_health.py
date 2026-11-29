"""API health, upload-limit, and route contract tests."""

from fastapi.testclient import TestClient

from backend import main
from backend.config import Settings
from backend.ocr import OcrResult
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
    text = "Nutrition facts " + "label words " * 7
    monkeypatch.setattr(
        main,
        "extract_text",
        lambda _image: OcrResult(
            text=text,
            mean_confidence=80,
            attempts=["grayscale_autocontrast"],
        ),
    )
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
    assert response.json()["raw_ocr_text"] == text


def test_analyze_image_rejects_low_quality_ocr(monkeypatch) -> None:
    """Image analysis asks for a retake when OCR quality is insufficient."""
    monkeypatch.setattr(
        main,
        "extract_text",
        lambda _image: OcrResult(
            text="Nutrition facts " + "label words " * 7,
            mean_confidence=39,
            attempts=["grayscale_autocontrast"],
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
        "extract_text",
        lambda _image: OcrResult(
            text=(
                "only fourteen recognized words are not quite enough for a label "
                "and nutrition details"
            ),
            mean_confidence=90,
            attempts=["grayscale_autocontrast"],
        ),
    )

    response = client.post(
        "/analyze/image",
        files={"file": ("label.png", b"image bytes", "image/png")},
    )

    assert response.status_code == 422


def test_analyze_image_returns_bad_request_for_invalid_image(monkeypatch) -> None:
    """Malformed image bytes are reported as a client error."""

    def reject_image(_image: bytes) -> OcrResult:
        raise ValueError("The uploaded data is not a valid image.")

    monkeypatch.setattr(main, "extract_text", reject_image)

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
