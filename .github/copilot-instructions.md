# FoodLabel AI: project instructions

FoodLabel AI is a B.Tech AIML major project. A consumer uploads a photo of a packaged-food label and gets: extracted ingredients and nutrition facts, a health grade (A-E) with a 0-100 score, allergen warnings, additives of concern, and a plain-language explanation.

## Stack
- Python 3.12, FastAPI backend, Pydantic v2 for all schemas
- OCR: pytesseract + Pillow (Tesseract installed locally)
- LLM: Groq via the OpenAI-compatible API (openai SDK, base_url https://api.groq.com/openai/v1). Model name comes from env var GROQ_MODEL (default openai/gpt-oss-120b). Never hardcode keys or model names elsewhere.
- Frontend: Streamlit (frontend/streamlit_app.py, frontend/components.py). An HTML/CSS/JS frontend is optional future work.
- Tests: pytest (pytest.ini sets pythonpath). Linting: ruff. Dev deps in requirements-dev.txt.

## Environment
- Development is on Windows with PowerShell and a .venv. Give PowerShell-compatible commands, not bash-only ones.
- If you cannot run a command or test, say so clearly instead of claiming it passed.

## Layout
backend/main.py (routes only), backend/config.py, backend/schemas.py, backend/ocr.py, backend/extraction.py, backend/scoring.py, backend/flags.py, backend/explain.py, backend/llm.py (shared Groq client), backend/data/*.json, frontend/, tests/ (with tests/fixtures/), evaluation/

## Rules
1. Routes contain no business logic; they call service modules.
2. The LLM never computes the health score. Scoring is deterministic Python in scoring.py (an approximation inspired by Nutri-Score, not official).
3. All LLM calls: temperature <= 0.2, JSON mode where available, output validated with Pydantic, one retry on validation failure, then a clear HTTP error.
4. Type hints and short docstrings on every public function. No bare except.
5. Every new module ships with pytest tests in the same change. Tests must not call the network (mock the LLM and OCR).
6. Config via environment variables loaded in backend/config.py (pydantic-settings). No secrets in code or logs. Never read or print .env.
7. All user-facing health output must say it is general guidance, not medical advice.
8. Keep changes small and runnable at every step. Do not add dependencies without adding them to requirements.txt (or requirements-dev.txt for dev tools).
9. Do not refactor files unrelated to the current task. Read existing code before changing it and keep existing tests passing.
10. Use the field names that actually exist in backend/schemas.py.
11. Entries in backend/data/additives.json are curated and marked "needs manual review"; keep wording cautious and factual, with no disease or cancer claims.
12. Run pytest and ruff check . before finishing a task.