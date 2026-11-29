"""Label-text extraction service."""

from .llm import chat_json
from .schemas import ExtractedLabel

EXTRACTION_SYSTEM_PROMPT = """You extract information from packaged-food label text.
Return only a JSON object matching the requested schema. Use null for unknown
numeric values, empty lists for missing lists, and "unknown" for an unknown
nutrition basis. Do not infer information that is not present on the label."""


def extract_label(label_text: str) -> ExtractedLabel:
    """Extract the structured label fields from OCR or pasted text."""
    return chat_json(EXTRACTION_SYSTEM_PROMPT, label_text[:8000], ExtractedLabel)
