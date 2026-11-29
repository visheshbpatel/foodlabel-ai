from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from .llm import analyze_label
from .ocr import extract_text

app = FastAPI(title="FoodLabel AI", version="0.1.0")

# Open for local dev; restrict origins before deploying.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/analyze/image")
async def analyze_image(file: UploadFile = File(...)):
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(400, "Please upload an image file.")
    text = extract_text(await file.read())
    if not text.strip():
        raise HTTPException(422, "No text could be read from the image.")
    return {"extracted_text": text, "analysis": analyze_label(text)}


@app.post("/analyze/text")
def analyze_text(payload: dict):
    text = (payload.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "Field 'text' is required.")
    return {"extracted_text": text, "analysis": analyze_label(text)}
