# FoodLabel AI

Turn a packaged-food label photo into a structured nutrition summary, a transparent score, and practical label-based guidance.

**Live demo:** [foodlabel-ai.onrender.com](https://foodlabel-ai.onrender.com/)

The free tier sleeps after about 15 minutes of inactivity, so the first load may take 30-60 seconds.

## Screenshots

The screenshot files are maintained separately and can be added under `docs/screenshots/`.

![FoodLabel AI landing page](docs/screenshots/01-landing.png)
![Product analysis result](docs/screenshots/02-result.png)
![Personal allergen alert banner](docs/screenshots/03-allergy-banner.png)
![Category-aware alternatives](docs/screenshots/04-alternatives.png)
![Insufficient-data result that cannot be rated](docs/screenshots/05-cannot-rate.png)

## What it does

1. Accepts label text or one to three photos of the same packaged-food label.
2. Uses vision extraction for images, with Tesseract OCR and text extraction as a fallback; results may combine both paths.
3. Validates extracted fields against Pydantic schemas.
4. Calculates a deterministic Nutri-Score-style grade (A-E) and score (0-100). This is an approximation, not the official Nutri-Score.
5. Matches possible additive, allergen, and nutrient flags, then prepares a plain-language explanation.
6. Optionally checks request-scoped food preferences and suggests category-aware swaps or cached products.

The LLM extracts and explains label information; it never decides the grade. If the nutrition basis or enough required values cannot be confirmed, the score is **N/A** and the app says it cannot rate the product instead of guessing.

## Architecture

```text
Browser (web/) or Streamlit UI
              |
              v
         FastAPI routes
              |
       +------+--------------------------+
       |                                 |
  Pasted label text                 Label photos
       |                         Vision extraction (Groq)
       |                                 |
  Structured extraction        if unavailable/unusable:
  (Groq text model)              Tesseract OCR -> text extraction
       |                         (merge when both are usable)
       +------------------+--------------+
                          |
               Pydantic-validated label
                          |
       +------------------+-------------------+
       |                  |                   |
 Deterministic score   Flags and profile   Category and cached
 (or N/A)              checks              alternatives
       |                  |                   |
       +------------------+-------------------+
                          |
          Plain-language explanation and API response
```

| File | Responsibility |
|---|---|
| `backend/main.py` | FastAPI endpoints, request validation, and static web app hosting |
| `backend/config.py` | Environment-based application settings |
| `backend/pipeline.py` | Vision-first extraction, OCR fallback, and merging |
| `backend/vision.py` | Image preparation and Groq vision extraction |
| `backend/ocr.py` | Tesseract OCR and image/text preprocessing |
| `backend/extraction.py` | Label-text extraction and post-processing |
| `backend/schemas.py` | Pydantic request, extraction, and response models |
| `backend/scoring.py` | Deterministic grade and score calculation |
| `backend/flags.py` | Additive, allergen, and nutrient matching |
| `backend/category.py` | Category classification and curated swap metadata |
| `backend/alternatives.py` | Category-specific suggestions from the local product cache |
| `backend/personalize.py` | Request-scoped preference verdicts |
| `backend/explain.py` | Validated explanation generation and deterministic fallback |
| `backend/llm.py` | Shared Groq client and validated JSON calls |
| `backend/data/` | Curated matching data, categories, and alternatives cache |
| `web/` | Browser-based HTML, CSS, and JavaScript client |
| `frontend/` | Optional Streamlit client for the API |
| `scripts/` | Open Food Facts cache and image utilities |
| `evaluation/` | Batch evaluation runner, dataset, and result reports |

## Tech stack

- Python 3.12, FastAPI, and Pydantic v2
- Groq through the OpenAI-compatible Python SDK for image/text extraction and explanations
- Tesseract OCR through `pytesseract`, with Pillow for image processing
- Browser client: HTML, CSS, and vanilla JavaScript; optional Streamlit UI
- Docker for deployment; pytest and Ruff for development checks

## API

| Method and path | Purpose |
|---|---|
| `GET /health` | Check that the API process is responsive |
| `POST /analyze/text` | Analyze JSON containing `text` and optional `profile` |
| `POST /analyze/image` | Analyze one multipart image (`file`) and optional profile |
| `POST /analyze/images` | Analyze one to three multipart images (`files`) and optional profile |
| `GET /meta/options` | Return supported profile allergens, diets, and goals |

Example (replace the text with the contents of a real label):

```powershell
curl.exe -X POST http://localhost:8000/analyze/text `
  -H "Content-Type: application/json" `
  -d '{"text":"Ingredients and nutrition facts copied from a food label"}'
```

## Evaluation

On the current evaluation dataset of **15 products / 30 label images** (an ingredients image and a nutrition image per product), the vision run rated **14/15** products; the Tesseract baseline rated **6/15**. These figures compare whether the available data was sufficient for a rating; they are not a guarantee of extraction accuracy.

Reference nutrition values come from crowd-sourced Open Food Facts data and are partly unverified against product packs. Treat the results as indicative. The latest vision report records a mean latency of about 48 seconds and a P95 of about 85 seconds.

## Setup and run locally

Use Python 3.12. Install Tesseract locally for OCR fallback. The Docker image installs Tesseract automatically; on Windows, set `TESSERACT_CMD` if `tesseract.exe` is not on `PATH`.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Edit `.env` and set `GROQ_API_KEY` to your own Groq API key. Then start the API:

```powershell
uvicorn backend.main:app --reload
```

Open [http://localhost:8000](http://localhost:8000). To run the optional Streamlit client in a second terminal:

```powershell
streamlit run frontend/streamlit_app.py
```

### macOS or Linux

Install Tesseract with your package manager, then create the environment, install dependencies, and copy the example settings:

```sh
python3.12 -m venv .venv && source .venv/bin/activate && python -m pip install -r requirements-dev.txt && cp .env.example .env
```

Set `GROQ_API_KEY` in `.env`, then run `uvicorn backend.main:app --reload` and open [http://localhost:8000](http://localhost:8000). The optional UI command is `streamlit run frontend/streamlit_app.py`.

Run the checks from the repository root:

```powershell
pytest -q
ruff check .
```

## Configuration

These settings are defined in `backend/config.py`.

| Variable | Default | Purpose |
|---|---|---|
| `GROQ_API_KEY` | Unset | API key required for Groq model calls |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq-compatible text model |
| `GROQ_VISION_MODEL` | `qwen/qwen3.8-27b` | Groq-compatible vision model |
| `VISION_ENABLED` | `true` | Enable vision extraction; image requests can fall back to OCR when disabled |
| `VISION_MAX_IMAGE_SIDE` | `1600` | Maximum image dimension sent to vision extraction |
| `VISION_JPEG_QUALITY` | `85` | JPEG quality used when preparing images for vision extraction |
| `MAX_UPLOAD_MB` | `8` | Maximum size of each uploaded image, in megabytes |
| `ALLOWED_ORIGINS` | `*` | Comma-separated CORS origins, or `*` to allow any origin |

The optional Streamlit client reads `API_URL` (default `http://localhost:8000`). OCR reads `TESSERACT_CMD` when set; otherwise it expects Tesseract on `PATH`.

## Deployment

The repository Dockerfile installs Tesseract and starts Uvicorn using Render's `PORT` (defaulting to `10000`). Deploy it as a Docker web service on Render's free tier. Set `GROQ_API_KEY` in the service environment; model names and other settings can be overridden with the variables above. Configure the health check path as `/health`.

The hosted service uses HTTPS. Browsers require a secure context for mobile camera access, so use the HTTPS demo URL when scanning with a phone.

## Limitations

- The grade is an approximation inspired by Nutri-Score; it is not an official Nutri-Score or certification.
- The additive knowledge base is small, and entries are marked as needing manual review.
- Product alternatives come from an offline Open Food Facts cache that currently covers only some categories; suggestions can include zero-sugar variants.
- Vision and OCR can misread blurry, dark, reflective, or partially obscured labels. Always check the physical pack, especially for allergens.
- Uploaded photos are sent to Groq for analysis.
- A request may take roughly 10-25 seconds in ordinary use; measured vision evaluation was slower (mean about 48 seconds, P95 about 85 seconds). A sleeping free-tier service can add a separate cold-start delay.
- This tool does not know a person's complete dietary needs and does not provide medical advice.

## Data attribution

The alternatives cache uses data from [Open Food Facts](https://world.openfoodfacts.org/), available under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/). Product data is crowd-sourced and may be incomplete or inaccurate.

## Project structure

```text
foodlabel-ai/
|-- backend/
|   |-- data/
|   |-- alternatives.py
|   |-- category.py
|   |-- config.py
|   |-- explain.py
|   |-- extraction.py
|   |-- flags.py
|   |-- llm.py
|   |-- main.py
|   |-- ocr.py
|   |-- personalize.py
|   |-- pipeline.py
|   |-- schemas.py
|   |-- scoring.py
|   `-- vision.py
|-- docs/
|   |-- screenshots/
|   `-- VIVA_NOTES.md
|-- evaluation/
|   |-- dataset/
|   `-- results/
|-- frontend/
|-- scripts/
|-- tests/
|-- web/
|-- .env.example
|-- Dockerfile
|-- requirements-dev.txt
`-- requirements.txt
```

## Future work

- Expand category coverage and validate category tags.
- Grow and manually verify the additive knowledge base.
- Add barcode lookup with clear provenance for returned product data.
- Add user accounts only with an explicit privacy and data-retention design.

## Disclaimer

FoodLabel AI is for informational purposes only. It is not medical or dietary advice. Verify label details with the product packaging and consult a qualified professional for individual health or nutrition guidance.
