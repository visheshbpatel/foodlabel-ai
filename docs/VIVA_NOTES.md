# FoodLabel AI: VIVA notes

## Problem

Packaged-food labels are dense and difficult to compare quickly. This project turns a label photo or pasted label text into structured ingredients and nutrition, visible flags, and a plain-language summary. It provides general information, not medical or dietary advice.

## Approach

Images go through vision extraction first, with Tesseract OCR and text extraction as a fallback. Extracted fields are validated with Pydantic, then a deterministic Python scorer produces a grade only when required nutrition data is available. The API also matches curated flags, checks optional request-scoped preferences, and looks up category-aware alternatives in a local Open Food Facts cache.

## Six design decisions

1. **Deterministic scoring:** the same validated label should produce the same grade, and the score can be inspected and tested. The LLM does not assign grades.
2. **Vision-first extraction:** label photos contain layout and context that can help read table values; OCR remains available when vision fails or does not yield enough rating data.
3. **Offline alternatives cache:** product suggestions do not depend on a live Open Food Facts request during analysis, making request behavior more predictable and keeping the request path independent of that service.
4. **N/A for insufficient data:** do not manufacture a grade when the nutrition basis, energy, or enough critical values cannot be confirmed.
5. **Validated model output:** parse model JSON into explicit Pydantic schemas and reject invalid structures rather than passing unvalidated fields through the API.
6. **Request-scoped preferences:** use the submitted profile for that analysis without storing it in the backend; the browser client separately stores its preferences locally on the device.

## Known limitations

- The score is a Nutri-Score-style approximation, not official Nutri-Score.
- The additive knowledge base is small and marked for manual review.
- The alternatives cache covers only some categories and can contain zero-sugar products.
- Image extraction can misread poor-quality labels. Users should verify the physical package.
- Photos are sent to Groq. Latency varies; the latest vision batch averaged about 48 seconds (P95 about 85 seconds), apart from free-tier cold starts.
- Evaluation references are crowd-sourced Open Food Facts values and are partly unverified.

## Likely examiner questions

1. **What problem does the project address?**  
   It makes label information easier to inspect by extracting and organizing it into a readable summary.
2. **How is the grade calculated?**  
   A deterministic Python implementation applies threshold-based Nutri-Score-style rules and maps the result to a grade and 0-100 score.
3. **Why not let the LLM assign the grade?**  
   A deterministic scorer is reproducible and auditable; the model is used for extraction and explanation, not scoring.
4. **What happens when a label is incomplete?**  
   The scorer returns N/A when the basis or minimum required nutrient data is missing, and explains what data could not be confirmed.
5. **Why use vision before OCR?**  
   Vision can interpret the photographed label directly; OCR is retained as a fallback and may provide fields to merge.
6. **What did the evaluation show?**  
   On 15 products represented by 30 label images, vision rated 14 products and the Tesseract baseline rated 6. This is indicative, not a fully verified accuracy claim.
7. **How are product alternatives selected?**  
   Category rules and a constrained classifier identify a category; curated swaps and better-scoring products are drawn from local data, including an Open Food Facts cache.
8. **What are the privacy and advice limits?**  
   Photos are sent to Groq. The app is informational only, not medical or dietary advice; users should check the physical label.
