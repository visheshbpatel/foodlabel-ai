import json
import os

from dotenv import load_dotenv
from fastapi import HTTPException
from openai import OpenAI

load_dotenv()

MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

SYSTEM_PROMPT = """You are a food label and nutrition analyst.
You receive raw OCR text from a packaged food label (it may be noisy).
Return ONLY a JSON object with these keys:
{
  "product_summary": str,
  "ingredients": [str],
  "nutrition_facts": {"<nutrient>": "<value per serving/100g as printed>"},
  "allergens": [str],
  "additives_of_concern": [{"name": str, "reason": str}],
  "health_score": int (0-100, higher is healthier),
  "verdict": "healthy" | "moderate" | "unhealthy",
  "pros": [str],
  "cons": [str],
  "tips": [str]
}
Only use information present in the text. If something is missing, use an
empty list/object. This is general guidance, not medical advice."""


def _client() -> OpenAI:
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise HTTPException(500, "GROQ_API_KEY is not set.")
    return OpenAI(api_key=key, base_url="https://api.groq.com/openai/v1")


def analyze_label(label_text: str) -> dict:
    resp = _client().chat.completions.create(
        model=MODEL,
        temperature=0.2,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": label_text[:8000]},
        ],
    )
    try:
        return json.loads(resp.choices[0].message.content)
    except json.JSONDecodeError:
        raise HTTPException(502, "The model returned invalid JSON. Try again.")
