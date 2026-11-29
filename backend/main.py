from typing import Annotated

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .extraction import extract_label
from .ocr import extract_text
from .schemas import AnalysisResponse

app = FastAPI(title="FoodLabel AI", version="0.1.0")
settings = get_settings()

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    """Report that the API process is responsive."""
    return {"status": "ok"}


@app.post("/analyze/image", response_model=AnalysisResponse)
async def analyze_image(file: Annotated[UploadFile, File()]) -> AnalysisResponse:
    """Read an uploaded label image and return its extracted information."""
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(400, "Please upload an image file.")
    max_bytes = settings.max_upload_mb * 1024 * 1024
    image_bytes = await file.read(max_bytes + 1)
    if len(image_bytes) > max_bytes:
        raise HTTPException(413, "The uploaded image exceeds the size limit.")
    try:
        ocr_result = extract_text(image_bytes)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if ocr_result.mean_confidence < 40 or len(ocr_result.text.split()) < 15:
        raise HTTPException(
            422,
            "Photo too blurry or dark. Retake with the nutrition table filling the frame.",
        )
    text = ocr_result.text
    extracted = extract_label(text)
    return AnalysisResponse(extracted=extracted, raw_ocr_text=text)


@app.post("/analyze/text", response_model=AnalysisResponse)
def analyze_text(payload: dict[str, object]) -> AnalysisResponse:
    """Analyze provided label text and return its extracted information."""
    value = payload.get("text")
    if not isinstance(value, str) or not value.strip():
        raise HTTPException(400, "Field 'text' is required.")
    text = value.strip()
    extracted = extract_label(text)
    return AnalysisResponse(extracted=extracted, raw_ocr_text=text)
