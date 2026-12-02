"""Shared Groq client and validated JSON chat helper."""

import json
from collections.abc import Sequence
from functools import lru_cache
from typing import TypeVar

from fastapi import HTTPException
from openai import OpenAI
from pydantic import BaseModel, ValidationError

from .config import get_settings

ModelT = TypeVar("ModelT", bound=BaseModel)


@lru_cache
def get_client() -> OpenAI:
    """Return a cached Groq-compatible OpenAI client."""
    settings = get_settings()
    if not settings.groq_api_key:
        raise HTTPException(500, "GROQ_API_KEY is not set.")
    return OpenAI(
        api_key=settings.groq_api_key,
        base_url="https://api.groq.com/openai/v1",
    )


def _chat_json(
    system: str,
    user_content: str | list[dict[str, object]],
    response_model: type[ModelT],
    model: str,
) -> ModelT:
    """Request model JSON and validate it, retrying once if invalid."""
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user_content},
    ]

    for attempt in range(2):
        response = get_client().chat.completions.create(
            model=model,
            temperature=0.2,
            response_format={"type": "json_object"},
            messages=messages,
        )
        content = response.choices[0].message.content or ""
        try:
            return response_model.model_validate(json.loads(content))
        except (json.JSONDecodeError, ValidationError) as exc:
            if attempt == 1:
                raise HTTPException(
                    502, "The model returned invalid JSON. Try again."
                ) from exc
            messages.extend(
                [
                    {"role": "assistant", "content": content},
                    {
                        "role": "user",
                        "content": (
                            "Your response was invalid. Return corrected JSON "
                            "that matches the requested schema."
                        ),
                    },
                ]
            )

    raise HTTPException(502, "The model returned invalid JSON. Try again.")


def chat_json(system: str, user: str, response_model: type[ModelT]) -> ModelT:
    """Request JSON from the configured text model and validate it."""
    return _chat_json(system, user, response_model, get_settings().groq_model)


def chat_json_with_images(
    system: str,
    user: str,
    images: Sequence[str],
    response_model: type[ModelT],
    model: str,
) -> ModelT:
    """Request JSON from a vision model using base64 data-URL images."""
    content: list[dict[str, object]] = [{"type": "text", "text": user}]
    content.extend(
        {
            "type": "image_url",
            "image_url": {"url": image},
        }
        for image in images
    )
    return _chat_json(system, content, response_model, model)
