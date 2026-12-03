"""Consumer-facing Streamlit app for FoodLabel AI."""

from __future__ import annotations

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import TypedDict
from uuid import uuid4

import requests
import streamlit as st
from pydantic import ValidationError

# Streamlit adds the app directory, not always the repository root, to sys.path.
PROJECT_ROOT = str(Path(__file__).resolve().parents[1])
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from backend.schemas import AnalysisResponse, UserProfile
from frontend.components import render_analysis

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
IMAGE_TIP = "Fill the frame with the nutrition table and ingredient list; avoid glare."
PROGRESS_STAGES = (
    (0, "Reading label"),
    (2, "Understanding ingredients"),
    (6, "Scoring"),
)


class AnalysisHistoryEntry(TypedDict):
    """One analysis retained for the current Streamlit session."""

    id: str
    source: str
    created_at: str
    response: AnalysisResponse


class BackendResponseError(Exception):
    """An API request failed with a non-success HTTP status."""

    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(f"Analysis API returned HTTP {status_code}.")


class InvalidAnalysisResponse(Exception):
    """The API response could not be validated against AnalysisResponse."""


@st.cache_data(ttl=300)
def _request_profile_options() -> dict[str, list[str]]:
    """Fetch server-defined profile options for the preference form."""
    response = requests.get(f"{API_URL}/meta/options", timeout=10)
    if not response.ok:
        raise BackendResponseError(response.status_code)
    try:
        payload = response.json()
        if not isinstance(payload, dict) or any(
            not isinstance(payload.get(key), list)
            or not all(isinstance(value, str) for value in payload[key])
            for key in ("allergens", "diets", "goals")
        ):
            raise ValueError("Invalid profile option payload.")
        return {
            "allergens": payload["allergens"],
            "diets": payload["diets"],
            "goals": payload["goals"],
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidAnalysisResponse from exc


def _render_profile_form() -> UserProfile | None:
    """Collect request-only profile preferences using API-provided choices."""
    try:
        options = _request_profile_options()
    except (BackendResponseError, InvalidAnalysisResponse, requests.exceptions.RequestException):
        with st.sidebar:
            st.error("Personal preferences are unavailable; analysis still works.")
        return None

    with st.sidebar:
        st.subheader("Your preferences")
        with st.form("profile_preferences"):
            allergens = st.multiselect(
                "Allergens to avoid",
                options["allergens"],
                key="profile_allergens",
            )
            diet = st.selectbox(
                "Diet",
                options["diets"],
                format_func=lambda value: value.replace("_", " ").title(),
                key="profile_diet",
            )
            goals = st.multiselect(
                "Food goals",
                options["goals"],
                format_func=lambda value: value.replace("_", " "),
                key="profile_goals",
            )
            st.form_submit_button("Apply preferences")
        st.caption("Preferences are used for this analysis, not saved by the API.")

    profile = UserProfile(
        allergens_to_avoid=allergens,
        diet=diet,
        goals=goals,
    )
    if not profile.allergens_to_avoid and profile.diet == "none" and not profile.goals:
        return None
    return profile


def _request_analysis(
    endpoint: str,
    *,
    files: list[tuple[str, tuple[str, bytes, str]]] | None = None,
    data: dict[str, str] | None = None,
    json_body: dict[str, object] | None = None,
) -> AnalysisResponse:
    """Send an analysis request and validate its response schema."""
    response = requests.post(
        f"{API_URL}{endpoint}",
        files=files,
        data=data,
        json=json_body,
        timeout=60,
    )
    if not response.ok:
        raise BackendResponseError(response.status_code)
    try:
        return AnalysisResponse.model_validate(response.json())
    except (ValueError, ValidationError) as exc:
        raise InvalidAnalysisResponse from exc


def _request_with_progress(
    endpoint: str,
    *,
    files: list[tuple[str, tuple[str, bytes, str]]] | None = None,
    data: dict[str, str] | None = None,
    json_body: dict[str, object] | None = None,
) -> AnalysisResponse:
    """Run a request while showing the expected analysis stages."""
    started_at = time.monotonic()
    stage_index = 0
    with st.status(PROGRESS_STAGES[0][1], expanded=True) as progress:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                _request_analysis,
                endpoint,
                files=files,
                data=data,
                json_body=json_body,
            )
            while not future.done():
                elapsed = time.monotonic() - started_at
                next_stage = max(
                    index
                    for index, (threshold, _) in enumerate(PROGRESS_STAGES)
                    if elapsed >= threshold
                )
                if next_stage != stage_index:
                    stage_index = next_stage
                    progress.update(label=PROGRESS_STAGES[stage_index][1])
                time.sleep(0.2)
            result = future.result()
        progress.update(label="Analysis complete", state="complete", expanded=False)
    return result


def _friendly_error(error: Exception) -> tuple[str, str]:
    """Return a consumer-friendly title and action for a request failure."""
    if isinstance(error, BackendResponseError):
        if error.status_code == 413:
            return (
                "Image is too large",
                "Choose a smaller image or crop it to the label before uploading.",
            )
        if error.status_code == 422:
            return (
                "We couldn't read this label",
                (
                    "Retake the photo in good light, keep it in focus, and fill the "
                    "frame with the nutrition table."
                ),
            )
        if error.status_code == 502:
            return (
                "Label analysis is temporarily unavailable",
                "Try again in a moment, or paste the ingredient and nutrition text.",
            )
        if error.status_code == 400:
            return (
                "This input couldn't be analyzed",
                "Use a supported image format or enter the label text again.",
            )
        return (
            "The analysis couldn't be completed",
            (
                f"The service returned an unexpected response ({error.status_code}). "
                "Please try again."
            ),
        )
    if isinstance(error, requests.exceptions.Timeout):
        return (
            "The analysis took too long",
            "Please try again, or paste the label text instead of uploading a photo.",
        )
    if isinstance(error, requests.exceptions.ConnectionError):
        return (
            "FoodLabel AI couldn't reach the analysis service",
            "Check that the API is running and try again.",
        )
    if isinstance(error, InvalidAnalysisResponse):
        return (
            "We couldn't read the analysis result",
            "Please try again. If the problem continues, contact the app maintainer.",
        )
    return (
        "Something went wrong",
        "Please try again in a moment.",
    )


def _record_analysis(source: str, response: AnalysisResponse) -> None:
    """Save an analysis in the current session, keeping only the latest five."""
    entry: AnalysisHistoryEntry = {
        "id": uuid4().hex,
        "source": source,
        "created_at": datetime.now().strftime("%b %d, %H:%M"),
        "response": response,
    }
    history: list[AnalysisHistoryEntry] = st.session_state["analysis_history"]
    history.insert(0, entry)
    del history[5:]
    st.session_state["active_analysis"] = response
    st.session_state["history_choice"] = entry["id"]


def _render_history() -> AnalysisResponse | None:
    """Render the session-only history picker and return the selected result."""
    history: list[AnalysisHistoryEntry] = st.session_state["analysis_history"]
    with st.sidebar:
        st.subheader("Recent analyses")
        if not history:
            st.caption("Your last five analyses will appear here for this session.")
            return st.session_state.get("active_analysis")

        entry_by_id = {entry["id"]: entry for entry in history}

        def format_history_choice(entry_id: str | None) -> str:
            if entry_id is None:
                return "Current result"
            entry = entry_by_id[entry_id]
            product = entry["response"].extracted.product_name or entry["source"]
            return f"{product} · {entry['created_at']}"

        selected_id = st.selectbox(
            "Choose a recent analysis",
            options=[None, *(entry["id"] for entry in history)],
            format_func=format_history_choice,
            key="history_choice",
            label_visibility="collapsed",
        )
        if selected_id is None:
            return st.session_state.get("active_analysis")
        return entry_by_id[selected_id]["response"]


def main() -> None:
    """Render the label-analysis application."""
    st.set_page_config(page_title="FoodLabel AI", page_icon="🥗", layout="centered")
    st.session_state.setdefault("analysis_history", [])
    st.session_state.setdefault("active_analysis", None)
    st.title("FoodLabel AI")
    st.caption("Understand what’s inside your packaged food—one label at a time.")
    profile = _render_profile_form()
    profile_data = {"profile": profile.model_dump_json()} if profile else None
    profile_json = profile.model_dump(mode="json") if profile else None

    photo_tab, upload_tab, text_tab = st.tabs(["Take photo", "Upload", "Paste text"])
    submitted = False

    with photo_tab:
        camera_photo = st.camera_input(
            "Take a clear photo of the food label",
            key="camera_photo",
        )
        if camera_photo is not None:
            st.image(
                camera_photo.getvalue(),
                caption="Photo preview",
                alt="Preview of the food label photo",
            )
        analyze_photo = st.button(
            "Analyze photo",
            type="primary",
            disabled=camera_photo is None,
            key="analyze_camera",
        )
        if analyze_photo and camera_photo is not None:
            submitted = True
            try:
                result = _request_with_progress(
                    "/analyze/image",
                    files=[
                        ("file", (
                            "camera-label.jpg",
                            camera_photo.getvalue(),
                            camera_photo.type or "image/jpeg",
                        ))
                    ],
                    data=profile_data,
                )
            except (
                BackendResponseError,
                InvalidAnalysisResponse,
                requests.exceptions.RequestException,
            ) as exc:
                title, advice = _friendly_error(exc)
                st.error(advice, title=title)
            else:
                _record_analysis("Camera photo", result)

    with upload_tab:
        uploaded_files = st.file_uploader(
            "Choose up to three label photos",
            type=["png", "jpg", "jpeg", "webp"],
            accept_multiple_files=True,
            key="uploaded_label",
        )
        for uploaded_file in uploaded_files[:3]:
            st.image(
                uploaded_file.getvalue(),
                caption=uploaded_file.name,
                alt="Preview of an uploaded food label photo",
            )
        if len(uploaded_files) > 3:
            st.warning("Choose no more than three photos for one product.")
        analyze_upload = st.button(
            "Analyze upload",
            type="primary",
            disabled=not uploaded_files or len(uploaded_files) > 3,
            key="analyze_upload",
        )
        if analyze_upload and uploaded_files:
            submitted = True
            try:
                result = _request_with_progress(
                    "/analyze/images",
                    files=[
                        (
                            "files",
                            (
                                uploaded_file.name,
                                uploaded_file.getvalue(),
                                uploaded_file.type or "image/jpeg",
                            ),
                        )
                        for uploaded_file in uploaded_files
                    ],
                    data=profile_data,
                )
            except (
                BackendResponseError,
                InvalidAnalysisResponse,
                requests.exceptions.RequestException,
            ) as exc:
                title, advice = _friendly_error(exc)
                st.error(advice, title=title)
            else:
                _record_analysis(uploaded_file.name, result)

    with text_tab:
        label_text = st.text_area(
            "Paste the ingredients and nutrition information",
            height=180,
            key="pasted_label_text",
        )
        analyze_text = st.button(
            "Analyze text",
            type="primary",
            disabled=not label_text.strip(),
            key="analyze_text",
        )
        if analyze_text and label_text.strip():
            submitted = True
            try:
                result = _request_with_progress(
                    "/analyze/text",
                    json_body={
                        "text": label_text.strip(),
                        **({"profile": profile_json} if profile_json else {}),
                    },
                )
            except (
                BackendResponseError,
                InvalidAnalysisResponse,
                requests.exceptions.RequestException,
            ) as exc:
                title, advice = _friendly_error(exc)
                st.error(advice, title=title)
            else:
                _record_analysis("Pasted label text", result)

    st.info(IMAGE_TIP, icon=":material/lightbulb:")
    selected_analysis = _render_history()
    if selected_analysis is not None:
        render_analysis(selected_analysis)
    elif not submitted:
        st.caption("Your analysis will appear here.")


if __name__ == "__main__":
    main()
