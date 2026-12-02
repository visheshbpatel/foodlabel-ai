"""Tests for batch evaluation comparisons and summaries."""

import pytest

from evaluation.batch_run import aggregate_results, compare_value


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
        },
        {
            "energy_kcal_match": "mismatch",
            "sugars_g_match": "not_evaluated",
            "grade": "B",
            "confidence": "medium",
            "latency_ms": "30",
        },
        {
            "energy_kcal_match": "missing",
            "sugars_g_match": "match",
            "grade": "B",
            "confidence": "low",
            "latency_ms": "20",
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
    assert summary["mean_latency_ms"] == pytest.approx(20)
    assert summary["p95_latency_ms"] == pytest.approx(30)
