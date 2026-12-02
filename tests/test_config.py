"""Configuration parsing tests."""

from backend.config import Settings


def test_settings_load_defaults_and_parse_environment(monkeypatch) -> None:
    """Settings read environment values and apply development defaults."""
    for name in (
        "GROQ_API_KEY",
        "GROQ_MODEL",
        "GROQ_VISION_MODEL",
        "VISION_ENABLED",
        "VISION_MAX_IMAGE_SIDE",
        "VISION_JPEG_QUALITY",
        "MAX_UPLOAD_MB",
        "ALLOWED_ORIGINS",
    ):
        monkeypatch.delenv(name, raising=False)

    defaults = Settings(_env_file=None)
    assert defaults.groq_model == "openai/gpt-oss-120b"
    assert defaults.groq_vision_model == "qwen/qwen3.8-27b"
    assert defaults.vision_enabled is True
    assert defaults.vision_max_image_side == 1600
    assert defaults.vision_jpeg_quality == 85
    assert defaults.max_upload_mb == 8
    assert defaults.allowed_origins == ["*"]

    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_MODEL", "test-model")
    monkeypatch.setenv("GROQ_VISION_MODEL", "test-vision-model")
    monkeypatch.setenv("VISION_ENABLED", "false")
    monkeypatch.setenv("VISION_MAX_IMAGE_SIDE", "1200")
    monkeypatch.setenv("VISION_JPEG_QUALITY", "75")
    monkeypatch.setenv("MAX_UPLOAD_MB", "3")
    monkeypatch.setenv(
        "ALLOWED_ORIGINS",
        " https://example.com, http://localhost:8501 ",
    )
    settings = Settings(_env_file=None)

    assert settings.groq_api_key == "test-key"
    assert settings.groq_model == "test-model"
    assert settings.groq_vision_model == "test-vision-model"
    assert settings.vision_enabled is False
    assert settings.vision_max_image_side == 1200
    assert settings.vision_jpeg_quality == 75
    assert settings.allowed_origins == [
        "https://example.com",
        "http://localhost:8501",
    ]
    assert settings.max_upload_mb == 3
