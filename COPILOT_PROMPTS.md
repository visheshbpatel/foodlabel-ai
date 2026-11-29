# FoodLabel AI: GitHub Copilot Prompt Pack

## How to use this

- Use **Copilot Chat in Agent mode** (VS Code). One prompt = one session = roughly one day of work.
- Do **Step 0 first**. It creates `.github/copilot-instructions.md`, which Copilot reads automatically in every later session, so each prompt can stay short.
- After each step: run the acceptance checks, run `pytest`, then `git commit`. Don't start the next step until the current one passes.
- If Copilot goes off-track or a check fails, paste the prompt + the error back to Claude and ask for a fix prompt.
- Always start a **new chat** for each step (Copilot forgets nothing useful, because the instructions file carries the context).

## Git workflow (GitHub Flow, no develop branch)

- `main` is always working. Never let Copilot work directly on `main`.
- One short-lived branch per step, then a pull request into `main`, then delete the branch.
- Before every Copilot session: `git status` must be clean (commit first), so `git restore .` can undo a mess.

| Step | Branch name |
|---|---|
| 0 | `chore/copilot-instructions` |
| 1 | `refactor/backend-structure` |
| 2 | `feat/ocr-pipeline` |
| 3 | `feat/llm-extraction` |
| 4 | `feat/scoring-engine` |
| 5 | `feat/flags-kb` |
| 6 | `feat/analyze-endpoint` |
| 7 | `feat/streamlit-ui` |
| 8 | `feat/evaluation` |
| 9 | `feat/compare-or-profile` |
| 10 | `chore/docker-ci-docs` |

**PR checklist (tick before merging):**
- [ ] `pytest` passes and `ruff check .` is clean
- [ ] The app runs end to end (backend + Streamlit)
- [ ] No secrets or `.env` in the diff
- [ ] I read the diff and can explain every file Copilot changed

Branch protection on `main` (Settings > Branches): require a pull request before merging. After Step 10 adds CI, also require the CI check to pass.

## Architecture (the idea behind every prompt)

```
photo -> OCR (Tesseract) -> LLM EXTRACTION (raw text -> validated JSON)
      -> DETERMINISTIC SCORING (Nutri-Score-style, pure Python, unit-tested)
      -> RULE-BASED FLAGS (additives, allergens from a curated JSON KB)
      -> LLM EXPLANATION (only explains numbers already computed; never invents scores)
      -> response JSON -> Streamlit UI
```

Why: the LLM never decides the score, so results are consistent, testable and defensible in the viva. The LLM does two things it is good at: cleaning messy OCR text into structure, and explaining results in plain language.

---

## STEP 0: Project rules for Copilot (do this first, 15 min)

Create the file `.github/copilot-instructions.md` with exactly this content:

```markdown
# FoodLabel AI: project instructions

FoodLabel AI is a B.Tech AIML major project. A consumer uploads a photo of a packaged-food label and gets: extracted ingredients and nutrition facts, a health grade (A-E) with a 0-100 score, allergen warnings, additives of concern, and a plain-language explanation.

## Stack
- Python 3.11+, FastAPI backend, Pydantic v2 for all schemas
- OCR: pytesseract + Pillow
- LLM: Groq via the OpenAI-compatible API (openai SDK, base_url https://api.groq.com/openai/v1). Model name comes from env var GROQ_MODEL. Never hardcode keys.
- Frontend: Streamlit prototype (frontend/streamlit_app.py), HTML/CSS/JS frontend later
- Tests: pytest. Linting: ruff.

## Layout
backend/main.py (routes only), backend/config.py, backend/schemas.py, backend/ocr.py, backend/extraction.py, backend/scoring.py, backend/flags.py, backend/explain.py, backend/llm.py (shared Groq client), backend/data/*.json, tests/, frontend/, evaluation/

## Rules
1. Routes contain no business logic; they call service modules.
2. The LLM never computes the health score. Scoring is deterministic Python in scoring.py.
3. All LLM calls: temperature <= 0.2, JSON mode where available, output validated with Pydantic, one retry on validation failure, then a clear HTTP error.
4. Type hints and short docstrings on every public function. No bare except.
5. Every new module ships with pytest tests in the same change. Tests must not call the network (mock the LLM and OCR).
6. Config via environment variables loaded in backend/config.py (pydantic-settings). No secrets in code or logs.
7. All user-facing health output must say it is general guidance, not medical advice.
8. Keep changes small and runnable at every step. Do not add dependencies without adding them to requirements.txt.
9. Do not refactor files unrelated to the current task.
```

**Done when:** the file exists and is committed.

---

## STEP 1: Restructure the prototype into clean modules

```
Context: This repo contains a working prototype: backend/main.py (FastAPI routes), backend/ocr.py, backend/llm.py (currently does the whole analysis), frontend/streamlit_app.py. Follow .github/copilot-instructions.md.

Task: Restructure the backend into the layout described in the instructions WITHOUT changing the external behavior yet.

Do this:
1. Create backend/config.py using pydantic-settings: GROQ_API_KEY, GROQ_MODEL (default "llama-3.3-70b-versatile"), MAX_UPLOAD_MB (default 8), ALLOWED_ORIGINS (comma-separated, default "*" for dev). Expose a cached get_settings().
2. Create backend/schemas.py with Pydantic v2 models (empty-safe defaults):
   - NutritionFacts: energy_kj, energy_kcal, protein_g, carbs_g, sugars_g, added_sugars_g, fat_g, saturated_fat_g, trans_fat_g, fibre_g, sodium_mg, all Optional[float]; basis: Literal["per_100g","per_100ml","per_serving","unknown"]; serving_size_g Optional[float]
   - ExtractedLabel: product_name Optional[str], ingredients: list[str], nutrition: NutritionFacts, claimed_fruit_veg_percent Optional[float], allergen_statement: list[str]
   - ScoreResult: score_0_100: int, grade: Literal["A","B","C","D","E"], negative_points: int, positive_points: int, breakdown: dict[str,int], confidence: Literal["high","medium","low"], notes: list[str]
   - Flag: name, category (additive|allergen|nutrient), severity (info|caution|warning), reason
   - AnalysisResponse: extracted: ExtractedLabel, score: ScoreResult | None, flags: list[Flag], explanation: str | None, raw_ocr_text: str, disclaimer: str
3. Move the shared Groq client creation from llm.py into backend/llm.py as get_client() and a helper chat_json(system, user, response_model) that calls the API with JSON mode, validates with the given Pydantic model, retries once on ValidationError/JSONDecodeError, and raises HTTPException(502) afterwards.
4. Update main.py: use settings for CORS and upload size limit (reject files over MAX_UPLOAD_MB with 413), keep /health and the two /analyze routes working, return AnalysisResponse (fields not yet implemented can be None/empty).
5. Add tests/test_health.py using FastAPI TestClient for /health and a 413 test.
6. Add ruff and pytest to requirements-dev.txt and a Makefile (or tasks in README) with: run, test, lint.

Acceptance: `pytest` passes, `ruff check .` is clean, `uvicorn backend.main:app` starts, /docs loads, Streamlit app still runs against the backend.
Do not: implement scoring, flags or explanation yet.
```

---

## STEP 2: Robust OCR pipeline

```
Context: Follow .github/copilot-instructions.md. Schemas and config exist from the previous step.

Task: Make backend/ocr.py robust for real phone photos of Indian packaged-food labels (curved, glossy, low light, rotated, mixed English/Hindi).

Implement extract_text(image_bytes: bytes) -> OcrResult where OcrResult is a Pydantic model with text: str, mean_confidence: float (0-100), attempts: list[str] (names of preprocessing variants tried).

Pipeline:
1. Open with Pillow, apply EXIF transpose, reject non-images with a clear ValueError, downscale so the longest side <= 2400px, upscale if shorter side < 1000px.
2. Try several preprocessing variants in order: (a) grayscale + autocontrast, (b) grayscale + adaptive-like threshold (use Pillow/NumPy only, no OpenCV unless it is already in requirements; if you add opencv-python-headless, add it to requirements.txt), (c) sharpen + threshold.
3. For each variant run pytesseract.image_to_data (lang "eng", config "--psm 6" then "--psm 4" fallback) and compute mean word confidence ignoring -1 values.
4. Pick the variant with the highest (mean_confidence * log(1+word_count)). Return its text.
5. Normalize text: collapse whitespace, fix common OCR confusions inside numeric contexts only (e.g. "O"->"0" and "l"->"1" when adjacent to digits or units like g, mg, kcal, kJ), keep line breaks.
6. In main.py, if mean_confidence < 40 or fewer than 15 words, return HTTP 422 with a helpful message ("Photo too blurry or dark. Retake with the nutrition table filling the frame.").

Tests (no real Tesseract dependency needed where possible): unit-test the normalizer and the variant-selection logic with mocked pytesseract output. Add one optional integration test marked @pytest.mark.skipif(shutil.which("tesseract") is None) that renders text onto an image with Pillow and checks key words are recovered.

Acceptance: pytest passes with and without Tesseract installed; manual test with 2 real label photos returns readable text.
Do not: call any LLM in this step.
```

---

## STEP 3: LLM extraction to validated JSON

```
Context: Follow .github/copilot-instructions.md. We have OcrResult, ExtractedLabel, NutritionFacts and chat_json().

Task: Implement backend/extraction.py with extract_label(ocr_text: str) -> ExtractedLabel.

Requirements:
1. Build a system prompt (store it as a module constant, versioned: EXTRACTION_PROMPT_VERSION = "v1") that instructs the model to: act as a food-label data extractor; read noisy OCR text; output ONLY JSON matching the ExtractedLabel schema (include the JSON schema generated from the Pydantic model in the prompt); copy numbers exactly as printed; never guess missing values (use null); split ingredients into a clean ordered list (keep INS/E numbers like "INS 330" and bracketed sub-ingredients flattened but preserved, e.g. "Emulsifier (INS 322)"); detect the basis ("per 100 g", "per 100 ml", "per serving"); convert salt to sodium only if sodium is absent (sodium_mg = salt_g * 400) and add that fact to a notes list; convert energy kcal<->kJ only if one is missing (1 kcal = 4.184 kJ); parse a stated fruit/vegetable/nut/legume percentage if present.
2. Add a deterministic post-processing step after the LLM: clamp impossible values (negative numbers -> None, values like sugars_g > carbs_g -> keep but add a note), ensure units are consistent, dedupe ingredients.
3. Add a list field `extraction_notes: list[str]` to ExtractedLabel and fill it.
4. Provide a `data_completeness(label) -> float` helper (share of the key nutrients present: energy, sugars, saturated_fat, sodium, fibre, protein) used later for confidence.
5. Tests with the LLM mocked: three fixture OCR texts in tests/fixtures/ (a biscuit pack, a noodle pack, a fruit juice) with expected parsed values; test salt->sodium conversion, kcal->kJ conversion, retry-on-invalid-JSON behavior, and the clamping rules.

Acceptance: pytest passes; running against 2 real OCR outputs gives sensible JSON.
Do not: compute scores or call the LLM for anything but extraction.
```

---

## STEP 4: Deterministic scoring engine (the core of the project)

```
Context: Follow .github/copilot-instructions.md. This is the most important module; correctness and tests matter more than speed.

Task: Implement backend/scoring.py with score_label(label: ExtractedLabel) -> ScoreResult using a Nutri-Score-style algorithm for general foods (2017 version, per 100 g). Put every threshold table in a module-level constant so they are easy to review. Use the thresholds below EXACTLY. Each tuple means "points = number of thresholds the value strictly exceeds".

NEGATIVE points (per 100 g), thresholds the value must be strictly greater than:
- energy_kj: 335, 670, 1005, 1340, 1675, 2010, 2345, 2680, 3015, 3350 (0-10 points)
- sugars_g: 4.5, 9, 13.5, 18, 22.5, 27, 31, 36, 40, 45 (0-10)
- saturated_fat_g: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 (0-10)
- sodium_mg: 90, 180, 270, 360, 450, 540, 630, 720, 810, 900 (0-10)

POSITIVE points:
- fibre_g: 0.9, 1.9, 2.8, 3.7, 4.7 (0-5)
- protein_g: 1.6, 3.2, 4.8, 6.4, 8.0 (0-5)
- fruit_veg_percent: points 0 if <=40, 1 if >40, 2 if >60, 5 if >80

Final score N = sum of negative points. P = protein points, F = fibre points, V = fruit/veg points.
- If N < 11: final = N - (F + P + V)
- If N >= 11 and V == 5: final = N - (F + P + V)
- If N >= 11 and V < 5: final = N - (F + V)   # protein is not counted
Grade: final <= -1 -> A; 0..2 -> B; 3..10 -> C; 11..18 -> D; >= 19 -> E.
Also map final (range -15..40) linearly to score_0_100 where -15 -> 100 and 40 -> 0, rounded and clamped.

Rules for incomplete data:
- Work only on per_100g (or per_100ml) basis. If basis is per_serving and serving_size_g is known, convert to per 100 g and add a note. If neither, return confidence "low", grade based on available nutrients, and a note explaining what is missing.
- Missing nutrient = treat as 0 points BUT record it in notes and lower confidence: high if all six key nutrients present, medium if 4-5, low otherwise.
- Missing fruit/veg percent defaults to 0 points and must add the note "Fruit/vegetable content not stated; assumed below 40%".
- Beverages (basis per_100ml) are out of scope for this algorithm: still compute but add a note "Beverage scoring is approximate".
- Add a `breakdown` dict with each nutrient's points so the UI can display it.

Tests (tests/test_scoring.py), minimum 15 cases: boundary values exactly on each threshold (e.g. sugars 4.5 -> 0 points, 4.51 -> 1 point), the protein exclusion rule, serving->100g conversion, all-missing data, an obviously healthy food (grade A or B), an obviously unhealthy one (grade D or E), monotonicity (increasing sugar never improves the score), and score_0_100 clamping.

Also add at the top of the module a docstring stating: "Approximation inspired by Nutri-Score (2017 general-food algorithm). Not an official certification."

Acceptance: pytest passes; running the scorer on sample labels produces plausible grades.
Do not: call any LLM or network in this module. Do not invent different thresholds.
```

---

## STEP 5: Additive and allergen flags (rule-based knowledge base)

```
Context: Follow .github/copilot-instructions.md. Extraction and scoring exist.

Task: Implement backend/flags.py plus two curated data files, and a matcher that produces list[Flag].

1. Create backend/data/additives.json: a list of ~40 commonly used additives found in Indian packaged foods, each: {"ins": "102", "names": ["tartrazine", "e102", "ins 102"], "category": "colour", "severity": "caution|warning|info", "reason": "<one plain-language sentence>", "source_note": "needs manual review"}. Include well-known colours (102, 110, 122, 124, 129), preservatives (211, 202, 223, 250, 251), sweeteners (950, 951, 954, 955), flavour enhancers (621, 627, 631), emulsifiers/stabilizers (322, 471, 407), antioxidants (319, 320, 321) and palm oil / hydrogenated fat as non-INS entries. Use cautious, factual wording (e.g. "Some studies link this colour to hyperactivity in children; permitted within limits"). Do not make disease or cancer claims. Every entry must carry "source_note": "needs manual review" because a human will verify them against FSSAI/EFSA before the final report.
2. Create backend/data/allergens.json with the major allergen groups (cereals containing gluten, milk, egg, peanut, tree nuts, soy, fish, crustaceans, sesame, sulphites/sulphur dioxide, mustard, celery) and keyword lists including common Indian-label wording (e.g. "whey", "casein", "skimmed milk powder", "maida", "atta", "groundnut", "cashew", "lecithin (soy)").
3. flags.py: normalize ingredient strings (lowercase, strip punctuation, handle "INS 330", "INS330", "E330", "(330)"), match additives by INS number or name using word-boundary matching (avoid false positives like "ins" inside other words), detect allergens in ingredients AND in the allergen_statement, and add nutrient flags from the scoring result: caution if sugars_g > 22.5 per 100 g, sodium_mg > 600, saturated_fat_g > 5, trans_fat_g > 0.5; info if fibre_g >= 6 or protein_g >= 10 ("good source").
4. Order flags by severity (warning > caution > info), dedupe, and cap additive flags at 8 with a "+N more" info flag.
5. Tests: INS format variants, no false positives on a plain ingredient list, allergen detection via both ingredients and statement, nutrient thresholds, ordering.

Acceptance: pytest passes; JSON files validate against a small Pydantic model that is loaded at import time (fail fast if malformed).
Do not: use any LLM here.
```

---

## STEP 6: Explanation + orchestrated /analyze endpoint

```
Context: Follow .github/copilot-instructions.md. extraction.py, scoring.py and flags.py are done and tested.

Task: Implement backend/explain.py and wire the full pipeline in main.py.

1. explain.py: explain_result(label, score, flags) -> str. Send the LLM ONLY the already-computed facts (score, grade, breakdown points, flags, key nutrients) as JSON, and a system prompt that says: write 3-5 short sentences for a curious everyday consumer; plain English, no jargon; first sentence gives the verdict; mention the 1-2 biggest drivers of the score; mention important flags; give one practical tip (e.g. portion or an alternative type of product); NEVER change, recompute or contradict the provided numbers; no medical claims, no diagnosing, no brand bashing; end with nothing about disclaimers (the app adds that). Keep temperature 0.3. If the LLM fails, fall back to a deterministic template-based explanation built from the same facts so the endpoint never fails because of the explanation step.
2. main.py: POST /analyze/image runs OCR -> extraction -> scoring -> flags -> explanation and returns AnalysisResponse. POST /analyze/text does the same from raw text. Include a constant DISCLAIMER string in the response. Return timing in an `x-process-time-ms` header via middleware. Log each stage's duration (no user content or keys in logs).
3. Handle errors per stage with specific messages (OCR too poor, extraction failed, scoring had too little data -> still return 200 with confidence "low").
4. Tests with all external calls mocked: happy path for both endpoints, low-confidence path, explanation-fallback path, 413/422 paths.

Acceptance: pytest passes; `curl -F file=@label.jpg localhost:8000/analyze/image` returns a full AnalysisResponse.
Do not: let the explanation module see or alter raw OCR text.
```

---

## STEP 7: Streamlit UI that feels like a product

```
Context: Follow .github/copilot-instructions.md. The backend returns AnalysisResponse.

Task: Rewrite frontend/streamlit_app.py into a clean, consumer-friendly UI.

Requirements:
1. Header with the app name and one-line pitch. Use st.set_page_config(layout="centered"). API_URL from env.
2. Input: st.camera_input and st.file_uploader side by side in tabs ("Take photo" / "Upload"), plus a "Paste text" tab. Show a preview of the image. Tip box: "Fill the frame with the nutrition table and ingredient list; avoid glare."
3. On Analyze: spinner with staged messages (Reading label -> Understanding ingredients -> Scoring), 60s timeout, friendly error messages that map backend 413/422/502 to actionable advice.
4. Results layout: a large grade badge (A-E with color: A dark green, B light green, C yellow, D orange, E red) plus the 0-100 score and a confidence chip; the explanation text; a "Why this grade" section showing the breakdown as a horizontal bar chart (negative vs positive points) using st.bar_chart or Altair; flags as colored cards sorted by severity; expandable sections for nutrition table (st.dataframe), ingredients, extraction notes and raw OCR text.
5. If confidence is low, show a clear banner explaining which nutrients were missing.
6. Footer with the disclaimer from the API response.
7. Put reusable rendering functions in frontend/components.py so the code stays short and testable.
8. Add st.session_state history of the last 5 analyses in the sidebar (session only) so users can reopen a result.

Acceptance: the app runs, works end to end on a real photo, and looks good on a phone-width browser.
Do not: change backend code except to fix a bug you find (and say so).
```

---

## STEP 8: Evaluation harness (this is what makes it a strong major project)

```
Context: Follow .github/copilot-instructions.md. The full pipeline works.

Task: Create evaluation/ to measure how accurate the system is, so the report can include real numbers.

1. evaluation/dataset/: instructions (README) for collecting 25-30 real label photos, plus a labels.csv template with columns: image, product_name, ground_truth fields (energy_kcal, sugars_g, saturated_fat_g, sodium_mg, fibre_g, protein_g, ingredients_count, expected_allergens as ';' list, expected_grade optional).
2. evaluation/run_eval.py: runs the pipeline on every image (calling the service functions directly, not HTTP), saves outputs to evaluation/results/<timestamp>.json, and computes: OCR word confidence mean, per-field extraction accuracy (exact match within 5% tolerance for numbers), ingredient-list recall (fuzzy match), allergen precision/recall, grade agreement with expected_grade (accuracy and mean absolute grade distance), end-to-end latency p50/p95, and the share of results with confidence low/medium/high.
3. Write a markdown report evaluation/results/latest.md with tables and a short "failure cases" section listing the 5 worst images and which stage failed.
4. Add a --compare flag to diff two result files (to measure improvements after prompt/preprocessing changes).
5. Tests for the metric functions using tiny synthetic data.

Acceptance: `python -m evaluation.run_eval` works on a 3-image sample and produces the report.
Do not: fabricate ground truth or sample data that looks like real results.
```

---

## STEP 9: One standout feature (pick ONE after Step 8)

**Option A: Compare two products.** 
```
Context: Follow .github/copilot-instructions.md. Add POST /compare taking two images (or two texts). Run the pipeline for each, then return both AnalysisResponse objects plus a deterministic comparison: winner by score, per-nutrient differences per 100 g with direction (better/worse), and a short LLM-written verdict that only uses the computed differences. Add a "Compare" page in Streamlit with two upload slots and a side-by-side view with colored deltas. Tests with mocks for ties, one low-confidence product, and mismatched bases (per 100 g vs per serving -> convert or warn).
```

**Option B: Personal profile.** 
```
Context: Follow .github/copilot-instructions.md. Add an optional user preference object (goals chosen from: low sugar, low sodium, high protein, avoid additives; allergens to avoid; diet: vegetarian/vegan/none) sent with each analyze request and stored only in the Streamlit session. Add backend/personalize.py that deterministically produces extra flags such as "Contains milk, which you chose to avoid" and "Sugar is high for your low-sugar goal", and adjusts nothing in the base score. Show these in a "For you" section at the top of the results. Do not store anything server-side and do not collect health conditions.
```

---

## STEP 10: Polish, deploy, report assets

```
Context: Follow .github/copilot-instructions.md. Features are done.

Task: Prepare the project for demo and submission.
1. Add a Dockerfile (python:3.11-slim, install tesseract-ocr via apt, non-root user) and docker-compose.yml running backend (8000) and Streamlit (8501) with env vars from .env.
2. Add rate limiting (slowapi) on /analyze endpoints and restrict CORS origins via env.
3. Add GitHub Actions workflow: ruff + pytest on push.
4. Rewrite README.md: overview, architecture diagram (Mermaid), screenshots placeholder, setup (local and Docker), env vars table, API reference with example curl, how scoring works (include the threshold tables and the "inspired by Nutri-Score" caveat), evaluation results section (link to evaluation/results/latest.md), limitations (OCR quality, missing fruit/veg %, additive KB is curated and not exhaustive, not medical advice), and future work.
5. Add docs/architecture.md describing each module's responsibility and data flow, suitable to copy into the project report.
6. Deploy guidance for the free tier of Render or Railway for the backend and Streamlit Community Cloud for the frontend, as a short DEPLOY.md.

Acceptance: `docker compose up` brings up a working app; CI is green.
```

---

## Suggested pace (about 2 weeks if you manage ~1 step per day)

| Day | Step |
|---|---|
| 1 | Step 0 + Step 1 |
| 2 | Step 2 |
| 3 | Step 3 |
| 4 | Step 4 |
| 5 | Step 5 |
| 6 | Step 6 |
| 7 | Step 7 (you now have a demo-able product) |
| 8-9 | Collect label photos, Step 8 |
| 10 | Step 9 (one feature) |
| 11-12 | Step 10 + report writing |

**Cut order if time runs out:** drop Step 9 first, then shrink Step 8 to 10 images. Never skip Steps 3-6; they are the project.