# FoodLabel AI

AI-powered food label and nutrition analysis. Upload a photo of a food label (or paste its text) and get ingredients, allergens, additives of concern, a health score and a verdict.

**Stack:** FastAPI · Tesseract OCR · Groq (OpenAI-compatible LLM API) · Streamlit prototype

## Structure

```
foodlabel-ai/
├── backend/
│   ├── main.py      # FastAPI routes
│   ├── ocr.py       # image -> text (pytesseract)
│   └── llm.py       # text -> structured JSON analysis (Groq)
├── frontend/
│   └── streamlit_app.py
├── requirements.txt
└── .env.example
```

## Setup

1. Install the Tesseract binary (`sudo apt install tesseract-ocr` / `brew install tesseract` / Windows installer).
2. Create a virtualenv and install deps:
   ```
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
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

## Next steps

- Test OCR on real Indian packaged-food labels; tune preprocessing
- Add a nutrition-score rubric (e.g. FSSAI / Nutri-Score style) to the prompt
- Build the planned HTML/CSS/JS frontend
- Add tests and deploy
