"""Tests for validated JSON responses from the Groq-compatible client."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from backend import llm
from backend.config import Settings
from backend.schemas import ExtractedLabel


def test_get_client_uses_configured_key_and_is_cached(monkeypatch) -> None:
    """The client uses configured credentials and is reused."""
    client = object()
    openai = Mock(return_value=client)
    monkeypatch.setattr(llm, "OpenAI", openai)
    monkeypatch.setattr(
        llm,
        "get_settings",
        lambda: Settings(_env_file=None, groq_api_key="test-key"),
    )
    llm.get_client.cache_clear()

    try:
        assert llm.get_client() is client
        assert llm.get_client() is client
    finally:
        llm.get_client.cache_clear()

    openai.assert_called_once_with(
        api_key="test-key",
        base_url="https://api.groq.com/openai/v1",
    )


def _response(content: str) -> SimpleNamespace:
    """Build the minimal chat completion response used by the helper."""
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


@pytest.mark.parametrize(
    "invalid_content",
    ["not json", '{"ingredients": 5}'],
)
def test_chat_json_retries_invalid_json_and_validation(
    monkeypatch, invalid_content: str
) -> None:
    """Invalid JSON and schema results each trigger one retry."""
    completion = Mock(
        side_effect=[
            _response(invalid_content),
            _response('{"ingredients": ["oats"]}'),
        ]
    )
    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=completion))
    )
    monkeypatch.setattr(llm, "get_client", lambda: fake_client)
    monkeypatch.setattr(
        llm,
        "get_settings",
        lambda: Settings(_env_file=None, groq_model="test-model"),
    )

    result = llm.chat_json("system", "user", ExtractedLabel)

    assert result.ingredients == ["oats"]
    assert completion.call_count == 2
    first_request = completion.call_args_list[0].kwargs
    assert first_request["temperature"] == 0.2
    assert first_request["response_format"] == {"type": "json_object"}


def test_chat_json_raises_502_after_second_invalid_response(monkeypatch) -> None:
    """Two invalid model responses surface as an HTTP 502."""
    completion = Mock(side_effect=[_response("bad"), _response("still bad")])
    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=completion))
    )
    monkeypatch.setattr(llm, "get_client", lambda: fake_client)
    monkeypatch.setattr(
        llm,
        "get_settings",
        lambda: Settings(_env_file=None, groq_model="test-model"),
    )

    with pytest.raises(HTTPException) as error:
        llm.chat_json("system", "user", ExtractedLabel)

    assert error.value.status_code == 502
    assert completion.call_count == 2


def test_chat_json_with_images_sends_multimodal_json_request(monkeypatch) -> None:
    """The vision helper uses the selected model, images, and JSON mode."""
    completion = Mock(return_value=_response('{"ingredients": ["oats"]}'))
    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=completion))
    )
    monkeypatch.setattr(llm, "get_client", lambda: fake_client)

    result = llm.chat_json_with_images(
        "system",
        "read the label",
        ["data:image/jpeg;base64,abc"],
        ExtractedLabel,
        "vision-model",
    )

    request = completion.call_args.kwargs
    assert result.ingredients == ["oats"]
    assert request["model"] == "vision-model"
    assert request["temperature"] == 0.2
    assert request["response_format"] == {"type": "json_object"}
    assert request["messages"][1]["content"] == [
        {"type": "text", "text": "read the label"},
        {
            "type": "image_url",
            "image_url": {"url": "data:image/jpeg;base64,abc"},
        },
    ]
