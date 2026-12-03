# FoodLabel AI

AI-powered food label and nutrition analysis. Upload a photo of a food label (or paste its text) and get ingredients, allergens, additives of concern, a health score and a verdict.

Uploaded label photos are sent to Groq for analysis.

**Stack:** FastAPI · Tesseract OCR · Groq (OpenAI-compatible LLM API) · Streamlit prototype

## Structure

```
foodlabel-ai/
├── backend/
│   ├── config.py    # environment-based settings
│   ├── main.py      # FastAPI routes
│   ├── schemas.py   # validated API models
│   ├── ocr.py       # image -> text (pytesseract)
│   ├── extraction.py # label-text extraction service
│   └── llm.py       # shared Groq client and JSON helper
├── frontend/
│   └── streamlit_app.py
├── requirements.txt
├── requirements-dev.txt
├── tests/
└── .env.example
```

## Setup

1. Install the Tesseract binary (`sudo apt install tesseract-ocr` / `brew install tesseract` / Windows installer).
2. Create a virtualenv and install deps:
   ```
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements-dev.txt
   ```
3. Copy `.env.example` to `.env` and add your Groq API key.

## Run

```
# terminal 1 (from foodlabel-ai/)
uvicorn backend.main:app --reload

# terminal 2
streamlit run frontend/streamlit_app.py
```

API docs: http://localhost:8000/docs

## Better product cache

Better packaged-product suggestions are loaded from a local cache; the app does
not query Open Food Facts while handling a request. Cache data is sourced from
[Open Food Facts](https://world.openfoodfacts.org/) and is available under the
[Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/).

Rebuild or resume the cache manually from the repository root:

```powershell
python scripts/build_alternatives_cache.py
python scripts/build_alternatives_cache.py --category soft_drinks --refresh
python scripts/build_alternatives_cache.py --category soft_drinks --dry-run
```

By default, categories that already have cached products are skipped. The
builder searches up to three pages per Open Food Facts category tag and retains
up to 15 locally scored products per category.

## Development tasks

- **run:** `uvicorn backend.main:app --reload`
- **test:** `pytest`
- **lint:** `ruff check .`

## Next steps

- Test OCR on real Indian packaged-food labels; tune preprocessing
- Add a nutrition-score rubric (e.g. FSSAI / Nutri-Score style) to the prompt
- Build the planned HTML/CSS/JS frontend
- Add tests and deploy
