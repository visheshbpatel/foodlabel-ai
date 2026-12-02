"""Tests for batch evaluation comparisons and summaries."""

import pytest

from evaluation.batch_run import (
    _cache_path,
    _reference_issues,
    _vision_cache_key,
    _write_report,
    aggregate_results,
    compare_value,
    main,
)


@pytest.mark.parametrize(
    ("extracted", "reference", "expected"),
    [
        (110, 100, "match"),
        (110.01, 100, "mismatch"),
        (0.5, 0, "match"),
        (0.51, 0, "mismatch"),
        (None, 12, "missing"),
        (12, None, "not_evaluated"),
    ],
)
def test_compare_value(
    extracted: float | None, reference: float | None, expected: str
) -> None:
    """Comparisons honor the 10% or 0.5 tolerance and skip blank references."""
    assert compare_value(extracted, reference) == expected


def test_aggregate_results_calculates_accuracy_missing_and_distributions() -> None:
    """Aggregation counts only populated references and computes nearest-rank p95."""
    rows = [
        {
            "energy_kcal_match": "match",
            "sugars_g_match": "missing",
            "grade": "A",
            "confidence": "high",
            "latency_ms": "10",
            "rated": True,
            "extraction_source": "vision",
        },
        {
            "energy_kcal_match": "mismatch",
            "sugars_g_match": "not_evaluated",
            "grade": "B",
            "confidence": "medium",
            "latency_ms": "30",
            "rated": False,
            "extraction_source": "merged",
        },
        {
            "energy_kcal_match": "missing",
            "sugars_g_match": "match",
            "grade": "B",
            "confidence": "low",
            "latency_ms": "20",
            "rated": True,
            "extraction_source": "ocr",
        },
    ]

    summary = aggregate_results(rows)

    fields = summary["fields"]
    assert fields["energy_kcal"] == {
        "evaluated": 3,
        "matches": 1,
        "mismatches": 1,
        "missing": 1,
        "accuracy": pytest.approx(1 / 3),
        "missing_rate": pytest.approx(1 / 3),
    }
    assert fields["sugars_g"]["evaluated"] == 2
    assert fields["sugars_g"]["accuracy"] == pytest.approx(0.5)
    assert summary["grades"] == {"A": 1, "B": 2, "C": 0, "D": 0, "E": 0}
    assert summary["confidences"] == {"high": 1, "medium": 1, "low": 1}
    assert summary["rated"] == 2
    assert summary["unrated"] == 1
    assert summary["extraction_sources"] == {
        "vision": 1,
        "ocr": 1,
        "merged": 1,
    }
    assert summary["mean_latency_ms"] == pytest.approx(20)
    assert summary["p95_latency_ms"] == pytest.approx(30)


def test_reference_sanity_excludes_implausible_fields() -> None:
    """Reference values outside basic nutrition bounds are listed by field."""
    issues = _reference_issues(
        {
            "energy_kcal": 3.4,
            "sugars_g": 25.5,
            "saturated_fat_g": 4,
            "sodium_mg": 5100,
            "fibre_g": 2,
            "protein_g": 101,
        },
        "Bourbon biscuits",
    )

    assert issues == {
        "protein_g": "over 100 g",
        "sodium_mg": "over 5000 mg for a non-salt product",
        "energy_kcal": "below 3.5 times the sugar reference",
    }


def test_salt_product_is_exempt_from_high_sodium_reference_check() -> None:
    """The high-sodium sanity rule permits products explicitly named salt."""
    issues = _reference_issues(
        {
            "energy_kcal": None,
            "sugars_g": None,
            "saturated_fat_g": None,
            "sodium_mg": 118000,
            "fibre_g": None,
            "protein_g": None,
        },
        "Tata Salt",
    )

    assert "sodium_mg" not in issues


def test_extraction_prompt_version_does_not_invalidate_ocr_cache() -> None:
    """Only extraction caches use the prompt version; OCR remains reusable."""
    assert _cache_path("ocr", "digest").name == "ocr_digest_v1.json"
    assert _cache_path("extraction", "digest").name == "extraction_digest_v2.json"


def test_vision_cache_key_includes_images_model_and_prompt_version() -> None:
    """A changed image, model, or prompt creates a distinct vision cache key."""
    initial = _vision_cache_key(["image-a", "image-b"], "model-a", "prompt-v1")

    assert _vision_cache_key(["image-a"], "model-a", "prompt-v1") != initial
    assert _vision_cache_key(["image-a", "image-b"], "model-b", "prompt-v1") != initial
    assert _vision_cache_key(["image-a", "image-b"], "model-a", "prompt-v2") != initial


def test_strategy_argument_accepts_vision(tmp_path, monkeypatch) -> None:
    """The CLI accepts the vision strategy without making model requests."""
    dataset = tmp_path / "labels.csv"
    dataset.write_text("id,barcode,product_name\n", encoding="utf-8")
    monkeypatch.setattr("evaluation.batch_run.DATASET_PATH", dataset)
    monkeypatch.setattr("evaluation.batch_run.RESULTS_DIRECTORY", tmp_path / "results")

    assert main(["--strategy", "vision", "--limit", "0"]) == 0


def test_report_lists_rating_counts_and_reference_issues(tmp_path, monkeypatch) -> None:
    """The report exposes unrated counts and excluded reference data."""
    monkeypatch.setattr("evaluation.batch_run.RESULTS_DIRECTORY", tmp_path)
    _write_report(
        [
            {
                "id": "001",
                "product_name": "Biscuit",
                "grade": "N/A",
                "score": "",
                "rated": False,
                "confidence": "low",
                "latency_ms": "10",
                "reference_issues": "energy_kcal=3.4 (below 3.5 times sugar)",
            }
        ],
        {},
        hand_verified=0,
        total_products=1,
    )

    report = (tmp_path / "latest.md").read_text(encoding="utf-8")

    assert "## Rated vs unrated" in report
    assert "- Rated: 0 of 1" in report
    assert "- Unrated: 1 of 1" in report
    assert "## Reference data issues" in report
    assert "Biscuit (001): energy_kcal=3.4" in report
    assert "## Extraction sources" in report
