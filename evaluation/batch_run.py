"""Run the label-analysis pipeline against the evaluation dataset."""

import argparse
import csv
import hashlib
import json
import logging
import math
import re
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from time import sleep
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from openai import OpenAIError, RateLimitError
from pydantic import ValidationError

from backend import extraction, llm, vision
from backend.config import get_settings
from backend.extraction import EXTRACTION_PROMPT_VERSION
from backend.flags import match_flags
from backend.ocr import OcrResult, extract_text
from backend.pipeline import ImageStrategy, merge_labels
from backend.schemas import ExtractedLabel, ScoreResult
from backend.scoring import score_label

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent
OCR_CACHE_VERSION = "v1"
DATASET_PATH = ROOT / "dataset" / "labels.csv"
IMAGE_DIRECTORY = ROOT / "dataset" / "images"
CACHE_DIRECTORY = ROOT / "cache"
RESULTS_DIRECTORY = ROOT / "results"
FIELD_NAMES = (
    "energy_kcal",
    "sugars_g",
    "saturated_fat_g",
    "sodium_mg",
    "fibre_g",
    "protein_g",
)


def compare_value(extracted: float | None, reference: float | None) -> str:
    """Compare a value within max(10% of its reference, 0.5 absolute)."""
    if reference is None:
        return "not_evaluated"
    if extracted is None:
        return "missing"
    tolerance = max(abs(reference) * 0.1, 0.5)
    return "match" if abs(extracted - reference) <= tolerance else "mismatch"


def aggregate_results(
    rows: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    """Summarize field accuracy, distributions, and latency for result rows."""
    fields: dict[str, dict[str, float | int]] = {}
    for field in FIELD_NAMES:
        statuses = [str(row.get(f"{field}_match", "")) for row in rows]
        evaluated = sum(status != "not_evaluated" and status != "" for status in statuses)
        matches = statuses.count("match")
        missing = statuses.count("missing")
        mismatches = statuses.count("mismatch")
        fields[field] = {
            "evaluated": evaluated,
            "matches": matches,
            "mismatches": mismatches,
            "missing": missing,
            "accuracy": matches / evaluated if evaluated else 0.0,
            "missing_rate": missing / evaluated if evaluated else 0.0,
        }

    grades = Counter(str(row["grade"]) for row in rows if row.get("grade"))
    confidences = Counter(
        str(row["confidence"]) for row in rows if row.get("confidence")
    )
    extraction_sources = Counter(
        str(row["extraction_source"])
        for row in rows
        if row.get("extraction_source")
    )
    latencies = sorted(
        float(row["latency_ms"])
        for row in rows
        if row.get("latency_ms") not in (None, "")
    )
    p95_latency = (
        latencies[max(0, math.ceil(0.95 * len(latencies)) - 1)]
        if latencies
        else 0.0
    )
    rated = sum(
        row.get("rated") is True
        or str(row.get("rated", "")).casefold() in {"true", "yes", "1"}
        for row in rows
    )
    return {
        "fields": fields,
        "grades": {grade: grades[grade] for grade in "ABCDE"},
        "confidences": {
            level: confidences[level] for level in ("high", "medium", "low")
        },
        "extraction_sources": {
            source: extraction_sources[source]
            for source in ("vision", "ocr", "merged")
        },
        "rated": rated,
        "unrated": len(rows) - rated,
        "mean_latency_ms": sum(latencies) / len(latencies) if latencies else 0.0,
        "p95_latency_ms": p95_latency,
    }


def _file_hash(data: bytes) -> str:
    """Return a stable SHA-256 digest for file contents."""
    return hashlib.sha256(data).hexdigest()


def _cache_path(kind: str, file_hash: str) -> Path:
    """Build a cache path using independent OCR and extraction versions."""
    cache_versions = {
        "ocr": OCR_CACHE_VERSION,
        "extraction": EXTRACTION_PROMPT_VERSION,
    }
    if kind == "vision":
        return CACHE_DIRECTORY / f"vision_{file_hash}.json"
    return CACHE_DIRECTORY / f"{kind}_{file_hash}_{cache_versions[kind]}.json"


def _read_cache(path: Path) -> object | None:
    """Read valid JSON cache data, treating malformed JSON as a cache miss."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except json.JSONDecodeError:
        logger.warning("Ignoring invalid cache file: %s", path.name)
        return None


def _write_cache(path: Path, value: object) -> None:
    """Write JSON cache data and report filesystem errors without stopping a run."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    except OSError as exc:
        logger.warning("Could not write cache file %s: %s", path.name, type(exc).__name__)


def _cached_ocr(
    image_path: Path, use_cache: bool
) -> tuple[OcrResult, str]:
    """Run OCR for an image, caching its result by file hash and prompt version."""
    image_bytes = image_path.read_bytes()
    image_hash = _file_hash(image_bytes)
    cache_path = _cache_path("ocr", image_hash)
    if use_cache:
        cached = _read_cache(cache_path)
        if isinstance(cached, dict):
            try:
                return OcrResult.model_validate(cached), image_hash
            except ValidationError:
                logger.warning("Ignoring invalid OCR cache file: %s", cache_path.name)

    result = extract_text(image_bytes)
    if use_cache:
        _write_cache(cache_path, result.model_dump())
    return result, image_hash


class _LlmThrottle:
    """Throttle extraction requests and retry Groq rate limits with backoff."""

    def __init__(self) -> None:
        self.last_call: float | None = None

    def _wait_for_slot(self) -> None:
        if self.last_call is not None:
            elapsed = time.monotonic() - self.last_call
            if elapsed < 1:
                sleep(1 - elapsed)
        self.last_call = time.monotonic()

    def create_completion(
        self, create: Callable[..., object], *args: object, **kwargs: object
    ) -> object:
        """Throttle and retry each underlying completion request."""
        for attempt in range(4):
            self._wait_for_slot()
            try:
                return create(*args, **kwargs)
            except RateLimitError:
                if attempt == 3:
                    raise
                sleep(2**attempt)
        raise RuntimeError("Rate-limit retry loop ended unexpectedly.")

    def call(self, *args: object, **kwargs: object) -> ExtractedLabel:
        """Call the shared JSON helper with throttling on each model request."""
        client = llm.get_client()
        create = client.chat.completions.create
        proxy = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda *call_args, **call_kwargs: self.create_completion(
                        create, *call_args, **call_kwargs
                    )
                )
            )
        )
        with patch.object(llm, "get_client", return_value=proxy):
            return llm.chat_json(*args, **kwargs)

    def call_with_images(self, *args: object, **kwargs: object) -> ExtractedLabel:
        """Call the shared multimodal JSON helper with throttling."""
        client = llm.get_client()
        create = client.chat.completions.create
        proxy = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda *call_args, **call_kwargs: self.create_completion(
                        create, *call_args, **call_kwargs
                    )
                )
            )
        )
        with patch.object(llm, "get_client", return_value=proxy):
            return llm.chat_json_with_images(*args, **kwargs)


def _cached_extraction(
    text: str, image_hashes: Sequence[str], use_cache: bool, throttle: _LlmThrottle
) -> ExtractedLabel:
    """Extract a label, caching output for the source images and prompt version."""
    composite_hash = _file_hash(":".join(image_hashes).encode("utf-8"))
    cache_path = _cache_path("extraction", composite_hash)
    if use_cache:
        cached = _read_cache(cache_path)
        if isinstance(cached, dict):
            try:
                return ExtractedLabel.model_validate(cached)
            except ValidationError:
                logger.warning(
                    "Ignoring invalid extraction cache file: %s", cache_path.name
                )

    with patch.object(extraction, "chat_json", throttle.call):
        result = extraction.extract_label(text)
    if use_cache:
        _write_cache(cache_path, result.model_dump())
    return result


def _cached_vision(
    images: list[bytes],
    image_hashes: Sequence[str],
    use_cache: bool,
    throttle: _LlmThrottle,
) -> ExtractedLabel:
    """Cache vision results by image content, model, and prompt version."""
    settings = get_settings()
    cache_key = _vision_cache_key(
        image_hashes,
        settings.groq_vision_model,
        vision.vision_prompt_fingerprint(),
    )
    cache_path = _cache_path("vision", cache_key)
    if use_cache:
        cached = _read_cache(cache_path)
        if isinstance(cached, dict):
            try:
                return ExtractedLabel.model_validate(cached)
            except ValidationError:
                logger.warning("Ignoring invalid vision cache file: %s", cache_path.name)

    with patch.object(vision, "chat_json_with_images", throttle.call_with_images):
        result = vision.extract_label_from_images(images)
    if use_cache:
        _write_cache(cache_path, result.model_dump())
    return result


def _vision_cache_key(
    image_hashes: Sequence[str], model_name: str, prompt_version: str
) -> str:
    """Hash all inputs that can change a vision extraction result."""
    cache_data = json.dumps(
        {
            "image_hashes": list(image_hashes),
            "model": model_name,
            "prompt_version": prompt_version,
        },
        sort_keys=True,
    )
    return _file_hash(cache_data.encode("utf-8"))


def _parse_reference(value: str) -> float | None:
    """Parse a nonblank dataset reference value."""
    stripped = value.strip()
    return float(stripped) if stripped else None


def _reference_issues(
    references: Mapping[str, float | None], product_name: str
) -> dict[str, str]:
    """Identify implausible reference fields that must not affect accuracy."""
    issues = {
        field: "over 100 g"
        for field, value in references.items()
        if field.endswith("_g") and value is not None and value > 100
    }
    sodium = references.get("sodium_mg")
    if (
        sodium is not None
        and sodium > 5000
        and "salt" not in product_name.casefold()
    ):
        issues["sodium_mg"] = "over 5000 mg for a non-salt product"

    energy = references.get("energy_kcal")
    sugars = references.get("sugars_g")
    if energy is not None and sugars is not None and energy < 3.5 * sugars:
        issues["energy_kcal"] = "below 3.5 times the sugar reference"
    return issues


def _display_number(value: float | None) -> str:
    """Format optional numeric data compactly for CSV output."""
    return "" if value is None else f"{value:g}"


def _record_failure(
    failures: list[tuple[str, str]], stage: str, error: BaseException
) -> None:
    """Record a stage failure without retaining potentially sensitive error text."""
    reason = type(error).__name__
    failures.append((stage, reason))
    logger.warning("Evaluation stage %s failed (%s)", stage, reason)


def _run_product(
    source: Mapping[str, str],
    use_cache: bool,
    throttle: _LlmThrottle,
    strategy: ImageStrategy = "auto",
) -> tuple[dict[str, object], str]:
    """Run the selected extraction strategy for one dataset row."""
    started_at = time.perf_counter()
    product_id = source.get("id", "")
    barcode = source.get("barcode", "")
    failures: list[tuple[str, str]] = []
    image_texts: dict[str, str] = {}
    image_confidences: list[float] = []
    image_hashes: list[str] = []
    ocr_text = ""
    extracted: ExtractedLabel | None = None
    score: ScoreResult | None = None
    extraction_source = ""

    if strategy == "ocr":
        for image_type in ("nutrition", "ingredients"):
            image_path = IMAGE_DIRECTORY / f"{product_id}_{barcode}_{image_type}.jpg"
            try:
                ocr_result, image_hash = _cached_ocr(image_path, use_cache)
                image_texts[image_type] = ocr_result.text
                image_confidences.append(ocr_result.mean_confidence)
                image_hashes.append(image_hash)
            except (OSError, RuntimeError, ValueError) as exc:
                _record_failure(failures, f"ocr:{image_type}", exc)
                image_hashes.append("missing")

        ocr_text = "\n\n".join(
            text
            for text in (image_texts.get("nutrition"), image_texts.get("ingredients"))
            if text
        )
        if not ocr_text:
            failures.append(("ocr", "No usable OCR text from either image."))
        else:
            try:
                extracted = _cached_extraction(
                    ocr_text, image_hashes, use_cache, throttle
                )
                extraction_source = "ocr"
            except (
                HTTPException,
                OpenAIError,
                OSError,
                RuntimeError,
                TypeError,
                ValidationError,
                ValueError,
            ) as exc:
                _record_failure(failures, "extraction", exc)
    else:
        image_paths: list[tuple[str, Path]] = []
        images: list[bytes] = []
        vision_hashes: list[str] = []
        for image_type in ("nutrition", "ingredients"):
            image_path = IMAGE_DIRECTORY / f"{product_id}_{barcode}_{image_type}.jpg"
            try:
                image_bytes = image_path.read_bytes()
                images.append(image_bytes)
                image_paths.append((image_type, image_path))
                image_hash = _file_hash(image_bytes)
                vision_hashes.append(image_hash)
                image_hashes.append(image_hash)
            except OSError as exc:
                _record_failure(failures, f"image:{image_type}", exc)
                image_hashes.append("missing")

        vision_label: ExtractedLabel | None = None
        if get_settings().vision_enabled:
            if images:
                try:
                    vision_label = _cached_vision(
                        images, vision_hashes, use_cache, throttle
                    )
                except (
                    HTTPException,
                    OpenAIError,
                    OSError,
                    RuntimeError,
                    TypeError,
                    ValidationError,
                    ValueError,
                ) as exc:
                    _record_failure(failures, "vision", exc)
            else:
                failures.append(("vision", "No readable image files."))
        elif strategy == "vision":
            failures.append(("vision", "Vision extraction is disabled."))

        if strategy == "vision":
            extracted = vision_label
            extraction_source = "vision" if extracted is not None else ""
        elif (
            vision_label is not None
            and score_label(vision_label).rated
        ):
            extracted = vision_label
            extraction_source = "vision"
        else:
            for image_type, image_path in image_paths:
                try:
                    ocr_result, _ = _cached_ocr(image_path, use_cache)
                    image_texts[image_type] = ocr_result.text
                    image_confidences.append(ocr_result.mean_confidence)
                except (OSError, RuntimeError, ValueError) as exc:
                    _record_failure(failures, f"ocr:{image_type}", exc)

            ocr_text = "\n\n".join(
                text
                for text in (
                    image_texts.get("nutrition"),
                    image_texts.get("ingredients"),
                )
                if text
            )
            if not ocr_text:
                failures.append(("ocr", "No usable OCR text from either image."))
                if vision_label is not None:
                    extracted = vision_label
                    extraction_source = "vision"
            else:
                try:
                    ocr_label = _cached_extraction(
                        ocr_text, image_hashes, use_cache, throttle
                    )
                    if vision_label is None:
                        extracted = ocr_label
                        extraction_source = "ocr"
                    else:
                        extracted = merge_labels(vision_label, ocr_label)
                        extraction_source = "merged"
                except (
                    HTTPException,
                    OpenAIError,
                    OSError,
                    RuntimeError,
                    TypeError,
                    ValidationError,
                    ValueError,
                ) as exc:
                    _record_failure(failures, "extraction", exc)
                    if vision_label is not None:
                        extracted = vision_label
                        extraction_source = "vision"

    if extracted is not None:
        try:
            score = score_label(extracted)
        except (TypeError, ValueError) as exc:
            _record_failure(failures, "scoring", exc)
        try:
            match_flags(extracted)
        except (TypeError, ValueError) as exc:
            _record_failure(failures, "flags", exc)

    references = {
        field: _parse_reference(source.get(field, "")) for field in FIELD_NAMES
    }
    product_name = source.get("product_name", "")
    reference_issues = _reference_issues(references, product_name)
    comparisons: dict[str, str] = {}
    for field in FIELD_NAMES:
        extracted_value = (
            getattr(extracted.nutrition, field) if extracted is not None else None
        )
        comparisons[field] = (
            "not_evaluated"
            if field in reference_issues
            else compare_value(extracted_value, references[field])
        )

    mean_confidence = (
        sum(image_confidences) / len(image_confidences) if image_confidences else None
    )
    row: dict[str, object] = {
        "id": product_id,
        "barcode": barcode,
        "product_name": product_name,
        "brand": source.get("brand", ""),
        "extraction_source": extraction_source,
        "rated": score.rated if score is not None else False,
        "unrated_reason": score.unrated_reason if score is not None else "",
        "reference_issues": "; ".join(
            f"{field}={references[field]:g} ({reason})"
            for field, reason in reference_issues.items()
        ),
    }
    for field in FIELD_NAMES:
        row[f"extracted_{field}"] = _display_number(
            getattr(extracted.nutrition, field) if extracted is not None else None
        )
        row[f"reference_{field}"] = _display_number(references[field])
        row[f"{field}_match"] = comparisons[field]
    row.update(
        {
            "grade": score.grade if score is not None else "",
            "score": score.score_0_100 if score is not None else "",
            "confidence": score.confidence if score is not None else "",
            "ocr_mean_confidence": _display_number(mean_confidence),
            "latency_ms": f"{(time.perf_counter() - started_at) * 1000:.2f}",
            "failure_stage": "; ".join(stage for stage, _ in failures),
            "failure_reason": "; ".join(reason for _, reason in failures),
        }
    )
    return row, ocr_text


def _csv_columns() -> list[str]:
    """Return stable output CSV columns."""
    columns = ["id", "barcode", "product_name", "brand", "extraction_source"]
    for field in FIELD_NAMES:
        columns.extend(
            [
                f"extracted_{field}",
                f"reference_{field}",
                f"{field}_match",
            ]
        )
    return columns + [
        "grade",
        "score",
        "rated",
        "unrated_reason",
        "reference_issues",
        "confidence",
        "ocr_mean_confidence",
        "latency_ms",
        "failure_stage",
        "failure_reason",
    ]


def _failure_reason(row: Mapping[str, object], ocr_text: str) -> str:
    """Explain a poor result using observed OCR quality and comparison statuses."""
    stage = str(row.get("failure_stage", ""))
    if stage:
        return f"Stage failed: {stage} ({row.get('failure_reason', '')})"
    try:
        confidence = float(str(row.get("ocr_mean_confidence", "")))
    except ValueError:
        confidence = 0.0
    if confidence < 40:
        return "Poor OCR confidence."
    for field in FIELD_NAMES:
        status = row.get(f"{field}_match")
        if status == "mismatch":
            return f"Wrong number for {field}."
        if status == "missing":
            keywords = {
                "energy_kcal": r"\b(?:energy|kcal|kj)\b",
                "sugars_g": r"\bsugars?\b",
                "saturated_fat_g": r"\bsaturated\s+fat\b",
                "sodium_mg": r"\b(?:sodium|salt)\b",
                "fibre_g": r"\b(?:fibre|fiber)\b",
                "protein_g": r"\bprotein\b",
            }[field]
            if re.search(keywords, ocr_text, re.IGNORECASE) is None:
                return f"Field missing in OCR text: {field}."
            return f"Field missing after extraction: {field}."
    return "No nutrient comparison failure identified."


def _worst_products(
    rows: Sequence[Mapping[str, object]], ocr_texts: Mapping[str, str]
) -> list[tuple[Mapping[str, object], str]]:
    """Select up to five products with the most failed reference comparisons."""
    ranked: list[tuple[int, int, Mapping[str, object]]] = []
    for index, row in enumerate(rows):
        misses = sum(
            row.get(f"{field}_match") in {"missing", "mismatch"}
            for field in FIELD_NAMES
        )
        failed_stage = bool(row.get("failure_stage"))
        if misses or failed_stage:
            ranked.append((misses + (len(FIELD_NAMES) if failed_stage else 0), index, row))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [
        (
            row,
            _failure_reason(row, ocr_texts.get(str(row.get("id", "")), "")),
        )
        for _, _, row in ranked[:5]
    ]


def _write_report(
    rows: Sequence[Mapping[str, object]],
    ocr_texts: Mapping[str, str],
    hand_verified: int,
    total_products: int,
) -> None:
    """Write the requested per-product CSV and aggregate Markdown report."""
    RESULTS_DIRECTORY.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    csv_path = RESULTS_DIRECTORY / f"batch_{timestamp}.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=_csv_columns())
        writer.writeheader()
        writer.writerows(rows)

    summary = aggregate_results(rows)
    lines = [
        "# Batch evaluation",
        "",
        f"- Products processed: {total_products}",
        f"- Hand-verified against pack: {hand_verified}",
        (
            "Reference values are from Open Food Facts and are only partly "
            "hand-verified; treat these comparisons as an evaluation aid."
        ),
        "Health grades are general guidance, not medical advice.",
        "",
        "## Per-field results",
        "",
        "| Field | Accuracy | Missing rate | Matches / evaluated |",
        "|---|---:|---:|---:|",
    ]
    field_summary = summary["fields"]
    assert isinstance(field_summary, dict)
    for field in FIELD_NAMES:
        stats = field_summary[field]
        assert isinstance(stats, dict)
        lines.append(
            f"| {field} | {stats['accuracy']:.1%} | {stats['missing_rate']:.1%} "
            f"| {stats['matches']} / {stats['evaluated']} |"
        )

    lines.extend(
        [
            "",
            "## Rated vs unrated",
            "",
            f"- Rated: {summary['rated']} of {total_products}",
            f"- Unrated: {summary['unrated']} of {total_products}",
            "",
            "## Reference data issues",
            "",
        ]
    )
    issue_rows = [row for row in rows if row.get("reference_issues")]
    if issue_rows:
        for row in issue_rows:
            name = str(row.get("product_name", "")).replace("|", r"\|")
            lines.append(
                f"- {name} ({row.get('id', '')}): {row['reference_issues']}"
            )
    else:
        lines.append("No invalid reference values detected.")

    grades = summary["grades"]
    confidences = summary["confidences"]
    assert isinstance(grades, dict) and isinstance(confidences, dict)
    lines.extend(
        [
            "",
            "## Extraction sources",
            "",
            "| Source | Products |",
            "|---|---:|",
        ]
    )
    extraction_sources = summary["extraction_sources"]
    assert isinstance(extraction_sources, dict)
    lines.extend(
        f"| {source} | {extraction_sources[source]} |"
        for source in ("vision", "ocr", "merged")
    )
    lines.extend(
        [
            "",
            "## Grade distribution",
            "",
            "| Grade | Products |",
            "|---|---:|",
        ]
    )
    lines.extend(f"| {grade} | {grades[grade]} |" for grade in "ABCDE")
    lines.extend(
        [
            "",
            "## Confidence distribution",
            "",
            "| Confidence | Products |",
            "|---|---:|",
        ]
    )
    lines.extend(
        f"| {level} | {confidences[level]} |"
        for level in ("high", "medium", "low")
    )
    lines.extend(
        [
            "",
            f"- Mean latency: {summary['mean_latency_ms']:.2f} ms",
            f"- P95 latency: {summary['p95_latency_ms']:.2f} ms",
            "",
            "## Product comparisons",
            "",
            "| Product | Energy kcal | Sugars g | Saturated fat g | Sodium mg | Fibre g | Protein g |",
            "|---|:---:|:---:|:---:|:---:|:---:|:---:|",
        ]
    )
    for row in rows:
        product = str(row.get("product_name", "")).replace("|", r"\|")
        product_id = str(row.get("id", ""))
        cells = []
        for field in FIELD_NAMES:
            status = row.get(f"{field}_match")
            cells.append("✓" if status == "match" else "✗" if status in {"missing", "mismatch"} else "—")
        lines.append(f"| {product} ({product_id}) | " + " | ".join(cells) + " |")
    lines.extend(["", "## Failure cases", ""])
    worst = _worst_products(rows, ocr_texts)
    if not worst:
        lines.append("No comparison or pipeline failures recorded.")
    else:
        lines.extend(
            [
                "| Product | Failing stage | Reason |",
                "|---|---|---|",
            ]
        )
        for row, reason in worst:
            name = str(row.get("product_name", "")).replace("|", r"\|")
            stage = str(row.get("failure_stage", "")) or "comparison"
            lines.append(
                f"| {name} ({row.get('id', '')}) | {stage} | {reason} |"
            )
    (RESULTS_DIRECTORY / "latest.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    print(f"Wrote {csv_path}")
    print(f"Wrote {RESULTS_DIRECTORY / 'latest.md'}")
    print(f"Rated: {summary['rated']}; unrated: {summary['unrated']}")


def _positive_limit(value: str) -> int:
    """Parse a nonnegative product limit for argparse."""
    limit = int(value)
    if limit < 0:
        raise argparse.ArgumentTypeError("--limit must be zero or greater")
    return limit


def main(argv: Sequence[str] | None = None) -> int:
    """Run the batch evaluation and write results."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=_positive_limit, help="process at most N rows")
    parser.add_argument(
        "--no-cache", action="store_true", help="do not read or write evaluation cache"
    )
    parser.add_argument(
        "--strategy",
        choices=("ocr", "vision", "auto"),
        default="auto",
        help="image extraction strategy (default: auto)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")

    with DATASET_PATH.open(encoding="utf-8", newline="") as dataset:
        reader = csv.DictReader(dataset)
        source_rows = list(reader)
    if args.limit is not None:
        source_rows = source_rows[: args.limit]

    results: list[dict[str, object]] = []
    ocr_texts: dict[str, str] = {}
    throttle = _LlmThrottle()
    for source in source_rows:
        row, ocr_text = _run_product(
            source, not args.no_cache, throttle, strategy=args.strategy
        )
        results.append(row)
        ocr_texts[str(row["id"])] = ocr_text

    hand_verified = sum(
        source.get("VERIFIED_AGAINST_PACK", "").strip().upper() == "YES"
        for source in source_rows
    )
    _write_report(results, ocr_texts, hand_verified, len(source_rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
