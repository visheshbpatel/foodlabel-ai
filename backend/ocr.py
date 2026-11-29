import io
import os

import pytesseract
from dotenv import load_dotenv
from PIL import Image, ImageOps

load_dotenv()

# Windows: set TESSERACT_CMD in .env if tesseract.exe is not on PATH, e.g.
# TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
if os.getenv("TESSERACT_CMD"):
    pytesseract.pytesseract.tesseract_cmd = os.environ["TESSERACT_CMD"]


def extract_text(image_bytes: bytes) -> str:
    """Run OCR on an uploaded label photo and return the raw text."""
    img = Image.open(io.BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img).convert("L")  # fix rotation, grayscale
    img = ImageOps.autocontrast(img)
    return pytesseract.image_to_string(img, config="--psm 6")
