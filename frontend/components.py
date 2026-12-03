"""Reusable Streamlit renderers for validated food-label analysis responses."""

from __future__ import annotations

from collections.abc import Sequence
from html import escape
from typing import TypedDict

import altair as alt
import pandas as pd
import streamlit as st

from backend.schemas import (
    Alternative,
    AnalysisResponse,
    Flag,
    NutritionFacts,
    PersonalVerdict,
    ScoreResult,
)

GRADE_COLORS = {
    "A": ("#14532d", "#ffffff"),
    "B": ("#84cc16", "#17220a"),
    "C": ("#facc15", "#29220a"),
    "D": ("#f97316", "#ffffff"),
    "E": ("#dc2626", "#ffffff"),
}
SEVERITY_ORDER = {"warning": 0, "caution": 1, "info": 2}
SCORED_NUTRIENTS = (
    "energy_kj",
    "sugars_g",
    "saturated_fat_g",
    "sodium_mg",
    "fibre_g",
    "protein_g",
)
NUTRIENT_LABELS = {
    "energy_kj": ("Energy", "kJ"),
    "energy_kcal": ("Energy", "kcal"),
    "protein_g": ("Protein", "g"),
    "carbs_g": ("Carbohydrate", "g"),
    "sugars_g": ("of which sugars", "g"),
    "added_sugars_g": ("Added sugars", "g"),
    "fat_g": ("Fat", "g"),
    "saturated_fat_g": ("Saturated fat", "g"),
    "trans_fat_g": ("Trans fat", "g"),
    "fibre_g": ("Fibre", "g"),
    "salt_g": ("Salt", "g"),
    "sodium_mg": ("Sodium", "mg"),
}
NEGATIVE_NUTRIENTS = {
    "energy_kj",
    "sugars_g",
    "saturated_fat_g",
    "sodium_mg",
}
POSITIVE_NUTRIENTS = {"fibre_g", "protein_g", "fruit_veg_percent"}


class BreakdownRow(TypedDict):
    """A chart datum for one score component."""

    nutrient: str
    points: int
    chart_points: int
    impact: str


def missing_scored_nutrients(response: AnalysisResponse) -> list[str]:
    """Return the scored nutrients that were not present in the extracted label."""
    nutrition = response.extracted.nutrition
    return [
        NUTRIENT_LABELS.get(nutrient, (nutrient.replace("_", " ").title(), ""))[0]
        for nutrient in SCORED_NUTRIENTS
        if getattr(nutrition, nutrient) is None
    ]


def build_breakdown_rows(score: ScoreResult) -> list[BreakdownRow]:
    """Convert score components to signed chart values and readable labels."""
    rows: list[BreakdownRow] = []
    for nutrient, points in score.breakdown.items():
        is_positive = nutrient in POSITIVE_NUTRIENTS
        label = (
            "Fruit and vegetables"
            if nutrient == "fruit_veg_percent"
            else NUTRIENT_LABELS.get(
                nutrient, (nutrient.replace("_", " ").title(), "")
            )[0]
        )
        rows.append(
            {
                "nutrient": label,
                "points": points,
                "chart_points": -points if is_positive else points,
                "impact": "Benefit" if is_positive else "Concern",
            }
        )
    return rows


def sort_flags(flags: Sequence[Flag]) -> list[Flag]:
    """Sort flags from highest to lowest severity while preserving ties."""
    return sorted(flags, key=lambda flag: SEVERITY_ORDER[flag.severity])


def nutrition_table_rows(nutrition: NutritionFacts) -> list[dict[str, str]]:
    """Build readable nutrient rows from the extracted nutrition facts."""
    rows = [
        {"Nutrient": label, "Amount": f"{getattr(nutrition, field):g} {unit}"}
        for field, (label, unit) in NUTRIENT_LABELS.items()
        if getattr(nutrition, field) is not None
    ]
    if nutrition.serving_size_g is not None:
        rows.append(
            {"Nutrient": "Serving size", "Amount": f"{nutrition.serving_size_g:g} g"}
        )
    return rows


def render_grade_badge(score: ScoreResult) -> None:
    """Render a prominent color-coded grade badge."""
    background, foreground = GRADE_COLORS[score.grade]
    st.html(
        f"""
        <div style="display:inline-flex;flex-direction:column;align-items:center;
                    justify-content:center;min-width:132px;padding:14px 22px;
                    border-radius:18px;background:{background};color:{foreground};
                    font-family:inherit;text-align:center;">
          <span style="font-size:0.78rem;font-weight:700;letter-spacing:0.08em;">
            HEALTH GRADE
          </span>
          <span style="font-size:3.2rem;font-weight:800;line-height:1.05;">
            {escape(score.grade)}
          </span>
        </div>
        """,
        width="content",
    )


def render_confidence_chip(score: ScoreResult) -> None:
    """Render the analysis confidence as a compact colored chip."""
    colors = {
        "high": ("#dcfce7", "#166534"),
        "medium": ("#fef3c7", "#92400e"),
        "low": ("#fee2e2", "#991b1b"),
    }
    background, foreground = colors[score.confidence]
    st.html(
        f"""
        <span style="display:inline-block;padding:5px 10px;border-radius:999px;
                     background:{background};color:{foreground};
                     font:600 0.8rem/1.3 sans-serif;">
          {escape(score.confidence.title())} confidence
        </span>
        """,
        width="content",
    )


def render_breakdown(score: ScoreResult) -> None:
    """Render the signed horizontal breakdown of the score."""
    rows = build_breakdown_rows(score)
    if not rows:
        st.caption("A score breakdown is not available for this analysis.")
        return

    limit = max(1, max(abs(row["chart_points"]) for row in rows))
    chart = (
        alt.Chart(pd.DataFrame(rows))
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            x=alt.X(
                "chart_points:Q",
                title="Points (concerns →, benefits ←)",
                scale=alt.Scale(domain=[-limit, limit], nice=False),
            ),
            y=alt.Y(
                "nutrient:N",
                title=None,
                sort=alt.SortField(field="chart_points", order="descending"),
            ),
            color=alt.Color(
                "impact:N",
                title="Impact",
                scale=alt.Scale(
                    domain=["Concern", "Benefit"],
                    range=["#dc2626", "#16a34a"],
                ),
            ),
            tooltip=[
                alt.Tooltip("nutrient:N", title="Component"),
                alt.Tooltip("impact:N", title="Impact"),
                alt.Tooltip("points:Q", title="Points", format=".0f"),
            ],
        )
        .properties(height=max(150, len(rows) * 32))
    )
    st.altair_chart(
        chart,
        width="stretch",
        alt="Score components, with concerns to the right and beneficial points to the left",
    )


def render_flags(flags: Sequence[Flag]) -> None:
    """Render severity-sorted flags as colored alert cards."""
    if not flags:
        st.caption("No specific concerns were identified from the label.")
        return

    alert_renderers = {
        "warning": st.error,
        "caution": st.warning,
        "info": st.info,
    }
    for flag in sort_flags(flags):
        with st.container(border=True):
            alert_renderers[flag.severity](
                f"**{flag.name}** — {flag.reason}",
                icon=(
                    ":material/error:"
                    if flag.severity == "warning"
                    else ":material/info:"
                ),
            )


def render_personal_verdict(personal: PersonalVerdict) -> None:
    """Render the profile-specific summary and any allergen alert banner."""
    verdict_renderers = {
        "good_fit": st.success,
        "okay": st.warning,
        "not_recommended": st.error,
    }
    with st.container(border=True):
        st.subheader("For you")
        verdict_renderers[personal.verdict](
            personal.headline,
            title=personal.verdict.replace("_", " ").title(),
        )
        for reason in personal.reasons:
            st.caption(f"{reason.severity.title()} · {reason.text}")
        st.caption("General guidance only, not medical advice.")
    if personal.allergen_alerts:
        st.error(
            "You chose to avoid: "
            + ", ".join(personal.allergen_alerts)
            + ". Always double-check the physical pack.",
            title="Allergen alert",
            icon=":material/warning:",
        )


def render_alternatives(
    alternatives: Sequence[Alternative], category: str | None, grade: str | None
) -> None:
    """Render curated swaps and a positive note for products with top grades."""
    st.subheader("Better alternatives")
    if grade in {"A", "B"}:
        st.success("This product has a top grade; no alternatives are suggested.")
        return
    if category:
        st.caption(f"Product category: {category.replace('_', ' ').title()}")
    if not alternatives:
        st.caption("No curated swaps are available for this product category.")
        return

    for alternative in alternatives:
        with st.container(border=True):
            st.markdown(f"**{alternative.name}**")
            st.caption(alternative.reason)


def render_analysis(response: AnalysisResponse) -> None:
    """Render every consumer-facing section of an analysis response."""
    label = response.extracted
    score = response.score
    if response.personal is not None:
        render_personal_verdict(response.personal)
    if label.product_name:
        st.subheader(label.product_name)

    if score is not None:
        if score.rated and score.score_0_100 is not None:
            grade_column, score_column = st.columns(2, vertical_alignment="center")
            with grade_column:
                render_grade_badge(score)
            with score_column:
                st.metric("Health score", f"{score.score_0_100}/100", border=True)
                render_confidence_chip(score)

            if score.confidence == "low":
                missing = missing_scored_nutrients(response)
                if missing:
                    reason = "The grade may be less reliable because these scored "
                    reason += "nutrients were not found: " + ", ".join(missing) + "."
                elif label.nutrition.basis == "unknown":
                    reason = (
                        "The nutrient values were available, but the serving basis "
                        "could not be confirmed."
                    )
                else:
                    reason = (
                        "The label did not provide enough information to make this "
                        "grade reliable."
                    )
                st.warning(
                    reason,
                    title="Low confidence",
                    icon=":material/priority_high:",
                )
        else:
            st.markdown("**N/A / could not rate**")
            st.caption(
                score.unrated_reason
                or "Retake a clearer photo of the nutrition table."
            )

    if response.explanation:
        st.markdown(response.explanation)

    if score is not None and score.rated and score.score_0_100 is not None:
        st.subheader("Why this grade")
        st.caption(
            f"{score.negative_points} concern points · "
            f"{score.positive_points} beneficial points"
        )
        render_breakdown(score)
    elif score is not None:
        st.subheader("Rating status")
    else:
        st.subheader("Why this grade")
        st.info("A grade could not be calculated from this label.")

    st.subheader("Label highlights")
    render_flags(response.flags)
    render_alternatives(
        response.alternatives,
        response.category,
        score.grade if score is not None else None,
    )

    with st.expander("Nutrition facts"):
        nutrition_rows = nutrition_table_rows(label.nutrition)
        if nutrition_rows:
            st.dataframe(
                nutrition_rows,
                hide_index=True,
                alt="Nutrition values extracted from the label",
            )
        else:
            st.caption("No nutrition values were extracted.")
        st.caption(f"Reported basis: {label.nutrition.basis.replace('_', ' ')}")

    with st.expander("Ingredients"):
        if label.ingredients:
            st.markdown(
                "\n".join(f"- {ingredient}" for ingredient in label.ingredients)
            )
        else:
            st.caption("No ingredients were extracted.")
        if label.allergen_statement:
            st.markdown(
                "**Allergens declared on the label:** "
                + ", ".join(label.allergen_statement)
            )

    with st.expander("Extraction notes"):
        notes = list(label.extraction_notes)
        if score is not None:
            notes.extend(score.notes)
        unique_notes = list(dict.fromkeys(notes))
        if unique_notes:
            for note in unique_notes:
                st.markdown(f"- {note}")
        else:
            st.caption("There are no additional extraction notes.")

    with st.expander("Raw OCR text"):
        if response.raw_ocr_text:
            st.text(response.raw_ocr_text)
        else:
            st.caption("No OCR text was returned.")

    st.divider()
    st.caption(response.disclaimer)
