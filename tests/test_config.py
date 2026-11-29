"""Configuration parsing tests."""

from backend.config import Settings


def test_settings_load_defaults_and_parse_environment(monkeypatch) -> None:
    """Settings read environment values and apply development defaults."""
    for name in ("GROQ_API_KEY", "GROQ_MODEL", "MAX_UPLOAD_MB", "ALLOWED_ORIGINS"):
        monkeypatch.delenv(name, raising=False)

    defaults = Settings(_env_file=None)
    assert defaults.groq_model == "openai/gpt-oss-120b"
    assert defaults.max_upload_mb == 8
    assert defaults.allowed_origins == ["*"]

    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_MODEL", "test-model")
    monkeypatch.setenv("MAX_UPLOAD_MB", "3")
    monkeypatch.setenv(
        "ALLOWED_ORIGINS",
        " https://example.com, http://localhost:8501 ",
    )
    settings = Settings(_env_file=None)

    assert settings.groq_api_key == "test-key"
    assert settings.groq_model == "test-model"
    assert settings.allowed_origins == [
        "https://example.com",
        "http://localhost:8501",
    ]
    assert settings.max_upload_mb == 3
