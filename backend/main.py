import json
import logging
from pathlib import Path
from time import perf_counter
from typing import Annotated, get_args

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAIError
from pydantic import ValidationError
from starlette.middleware.base import RequestResponseEndpoint

from .alternatives import suggest_alternatives
from .category import classify_category
from .config import get_settings
from .explain import explain_result
from .extraction import extract_label
from .flags import match_flags
from .personalize import build_personal_verdict
from .pipeline import ExtractionSource, extract_image_label
from .schemas import (
    ALLERGEN_GROUPS,
    Alternative,
    AnalysisResponse,
    ExtractedLabel,
    Flag,
    ScoreResult,
    UserProfile,
)
from .scoring import score_label

app = FastAPI(title="FoodLabel AI", version="0.1.0")
settings = get_settings()
logger = logging.getLogger(__name__)
DISCLAIMER = "General guidance only, not medical advice."
MAX_IMAGE_REQUEST_BYTES = 8 * 1024 * 1024

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_process_time_header(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    """Add total request duration to the response headers."""
    started_at = perf_counter()
    if request.url.path in {"/analyze/image", "/analyze/images"}:
        content_length = request.headers.get("content-length", "")
        if content_length.isdecimal() and int(content_length) > MAX_IMAGE_REQUEST_BYTES:
            response = JSONResponse(
                status_code=413,
                content={"detail": "The uploaded request exceeds the 8 MB size limit."},
            )
            response.headers["x-process-time-ms"] = (
                f"{(perf_counter() - started_at) * 1000:.2f}"
            )
            return response
    response: Response = await call_next(request)
    response.headers["x-process-time-ms"] = (
        f"{(perf_counter() - started_at) * 1000:.2f}"
    )
    return response


def _log_stage_duration(stage: str, started_at: float) -> None:
    """Log a stage duration without including user or credential data."""
    logger.info(
        "stage=%s duration_ms=%.2f", stage, (perf_counter() - started_at) * 1000
    )


def _parse_profile(value: object, *, json_encoded: bool = False) -> UserProfile | None:
    """Validate an optional profile without retaining it outside this request."""
    if value is None:
        return None
    if json_encoded:
        if not isinstance(value, str):
            raise HTTPException(422, "Invalid profile: expected a JSON object.")
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise HTTPException(422, "Invalid profile: malformed JSON.") from exc
    try:
        return UserProfile.model_validate(value)
    except ValidationError as exc:
        errors = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        )
        raise HTTPException(422, f"Invalid profile: {errors}") from exc


def _log_image_request(
    files: list[UploadFile],
    image_sizes: list[int],
    extraction_seconds: float,
    started_at: float,
) -> None:
    """Log image request metadata and processing durations without file contents."""
    content_types = [file.content_type or "unknown" for file in files]
    sizes_kb = [round(size / 1024, 2) for size in image_sizes]
    logger.info(
        "image_request content_types=%s sizes_kb=%s extraction_seconds=%.3f "
        "request_seconds=%.3f",
        content_types,
        sizes_kb,
        extraction_seconds,
        perf_counter() - started_at,
    )


def _run_analysis(
    text: str, profile: UserProfile | None = None
) -> AnalysisResponse:
    """Run the non-OCR stages and assemble a complete analysis response."""
    started_at = perf_counter()
    try:
        extracted = extract_label(text)
    except (HTTPException, OpenAIError) as exc:
        raise HTTPException(502, "Label extraction failed.") from exc
    finally:
        _log_stage_duration("extraction", started_at)

    return _assemble_analysis(extracted, text, "text", profile)


def _assemble_analysis(
    extracted: ExtractedLabel,
    text: str,
    extraction_source: ExtractionSource,
    profile: UserProfile | None = None,
) -> AnalysisResponse:
    """Run scoring, flags, and explanation for an extracted label."""
    started_at = perf_counter()
    try:
        score: ScoreResult = score_label(extracted)
    except (TypeError, ValueError) as exc:
        raise HTTPException(500, "Scoring failed.") from exc
    finally:
        _log_stage_duration("scoring", started_at)

    category: str | None = None
    alternatives: list[Alternative] = []
    try:
        category = classify_category(extracted)
        alternatives = suggest_alternatives(extracted, score, category)
    except Exception as exc:  # noqa: BLE001 - optional suggestions must not fail analysis.
        logger.warning("Alternative suggestions failed (%s)", type(exc).__name__)

    started_at = perf_counter()
    try:
        flags: list[Flag] = match_flags(extracted)
    finally:
        _log_stage_duration("flags", started_at)

    started_at = perf_counter()
    try:
        explanation = explain_result(extracted, score, flags)
    finally:
        _log_stage_duration("explanation", started_at)
    personal = (
        build_personal_verdict(extracted, score, flags, profile)
        if profile is not None
        else None
    )
    return AnalysisResponse(
        extracted=extracted,
        score=score,
        flags=flags,
        explanation=explanation,
        category=category,
        alternatives=alternatives,
        raw_ocr_text=text,
        extraction_source=extraction_source,
        disclaimer=DISCLAIMER,
        personal=personal,
    )


@app.get("/health")
def health() -> dict[str, str]:
    """Report that the API process is responsive."""
    return {"status": "ok"}


@app.get("/meta/options")
def meta_options() -> dict[str, list[str]]:
    """Return server-defined profile options for client forms."""
    goal_type = get_args(UserProfile.model_fields["goals"].annotation)[0]
    return {
        "allergens": list(ALLERGEN_GROUPS),
        "diets": list(get_args(UserProfile.model_fields["diet"].annotation)),
        "goals": list(get_args(goal_type)),
    }


@app.post("/analyze/image", response_model=AnalysisResponse)
async def analyze_image(
    file: Annotated[UploadFile, File()],
    profile: Annotated[str | None, Form()] = None,
) -> AnalysisResponse:
    """Read an uploaded label image and return its extracted information."""
    started_at = perf_counter()
    extraction_seconds = 0.0
    image_bytes = b""
    try:
        validated_profile = _parse_profile(profile, json_encoded=True)
        image_bytes = await _read_image(file)
        extraction_started = perf_counter()
        try:
            extraction_result = extract_image_label([image_bytes])
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except HTTPException:
            raise
        except (OpenAIError, OSError, RuntimeError, TypeError) as exc:
            raise HTTPException(502, "Image extraction failed.") from exc
        finally:
            extraction_seconds = perf_counter() - extraction_started
        return _assemble_analysis(
            extraction_result.label,
            extraction_result.ocr_text,
            extraction_result.source,
            validated_profile,
        )
    finally:
        _log_image_request(
            [file],
            [len(image_bytes) if image_bytes else file.size or 0],
            extraction_seconds,
            started_at,
        )


async def _read_image(file: UploadFile) -> bytes:
    """Validate and read one uploaded image under the configured byte limit."""
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(400, "Please upload an image file.")
    max_bytes = min(settings.max_upload_mb * 1024 * 1024, MAX_IMAGE_REQUEST_BYTES)
    image_bytes = await file.read(max_bytes + 1)
    if len(image_bytes) > max_bytes:
        raise HTTPException(413, "The uploaded image exceeds the 8 MB size limit.")
    return image_bytes


@app.post("/analyze/images", response_model=AnalysisResponse)
async def analyze_images(
    files: Annotated[list[UploadFile], File()],
    profile: Annotated[str | None, Form()] = None,
) -> AnalysisResponse:
    """Analyze one to three ordered photos of the same packaged-food label."""
    started_at = perf_counter()
    extraction_seconds = 0.0
    image_bytes: list[bytes] = []
    try:
        if not 1 <= len(files) <= 3:
            raise HTTPException(400, "Upload between one and three images.")
        validated_profile = _parse_profile(profile, json_encoded=True)
        image_bytes = [await _read_image(file) for file in files]
        if sum(map(len, image_bytes)) > MAX_IMAGE_REQUEST_BYTES:
            raise HTTPException(413, "The uploaded request exceeds the 8 MB size limit.")
        extraction_started = perf_counter()
        try:
            extraction_result = extract_image_label(image_bytes)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except HTTPException:
            raise
        except (OpenAIError, OSError, RuntimeError, TypeError) as exc:
            raise HTTPException(502, "Image extraction failed.") from exc
        finally:
            extraction_seconds = perf_counter() - extraction_started
        return _assemble_analysis(
            extraction_result.label,
            extraction_result.ocr_text,
            extraction_result.source,
            validated_profile,
        )
    finally:
        _log_image_request(
            files,
            [
                len(data) if data else file.size or 0
                for file, data in zip(files, image_bytes)
            ]
            if image_bytes
            else [file.size or 0 for file in files],
            extraction_seconds,
            started_at,
        )


@app.post("/analyze/text", response_model=AnalysisResponse)
def analyze_text(payload: dict[str, object]) -> AnalysisResponse:
    """Analyze provided label text and return its extracted information."""
    value = payload.get("text")
    if not isinstance(value, str) or not value.strip():
        raise HTTPException(400, "Field 'text' is required.")
    text = value.strip()
    profile = _parse_profile(payload.get("profile"))
    return _run_analysis(text, profile)


app.mount(
    "/",
    StaticFiles(directory=Path(__file__).resolve().parent.parent / "web", html=True),
    name="web",
)
