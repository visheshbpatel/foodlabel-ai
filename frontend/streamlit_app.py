import os

import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000")

st.set_page_config(page_title="FoodLabel AI", page_icon="🥗", layout="centered")
st.title("🥗 FoodLabel AI")
st.caption("Upload a food label photo or paste its text to get a nutrition analysis.")

tab_img, tab_txt = st.tabs(["📷 Upload image", "📝 Paste text"])
result = None

with tab_img:
    file = st.file_uploader("Label photo", type=["png", "jpg", "jpeg", "webp"])
    if file and st.button("Analyze image", type="primary"):
        with st.spinner("Reading label and analyzing..."):
            r = requests.post(
                f"{API_URL}/analyze/image",
                files={"file": (file.name, file.getvalue(), file.type)},
                timeout=120,
            )
        result = r.json() if r.ok else {"error": r.text}

with tab_txt:
    text = st.text_area("Label text", height=200)
    if text.strip() and st.button("Analyze text", type="primary"):
        with st.spinner("Analyzing..."):
            r = requests.post(f"{API_URL}/analyze/text", json={"text": text}, timeout=120)
        result = r.json() if r.ok else {"error": r.text}

if result:
    if "error" in result:
        st.error(result["error"])
    else:
        a = result.get("analysis", result)
        if "extracted" in a:
            extracted = a["extracted"]
            score = a.get("score")
            c1, c2 = st.columns(2)
            c1.metric(
                "Health score",
                f"{score['score_0_100']}/100" if score else "Not available",
            )
            c2.metric("Grade", score["grade"] if score else "Not available")
            if extracted.get("product_name"):
                st.subheader(extracted["product_name"])
            if a.get("explanation"):
                st.write(a["explanation"])
            if extracted.get("allergen_statement"):
                st.warning(
                    "Allergens: " + ", ".join(extracted["allergen_statement"])
                )
            for flag in a.get("flags", []):
                st.info(f"{flag['name']}: {flag['reason']}")
            with st.expander("Nutrition facts"):
                st.json(extracted.get("nutrition", {}))
            with st.expander("Ingredients"):
                st.write(", ".join(extracted.get("ingredients", [])))
            with st.expander("Raw OCR text"):
                st.text(a.get("raw_ocr_text", ""))
            st.caption(a.get("disclaimer", "General guidance only, not medical advice."))
        else:
            c1, c2 = st.columns(2)
            c1.metric("Health score", f"{a.get('health_score', '-')}/100")
            c2.metric("Verdict", str(a.get("verdict", "-")).title())
            st.write(a.get("product_summary", ""))
            left, right = st.columns(2)
            with left:
                st.subheader("Pros")
                for p in a.get("pros", []):
                    st.markdown(f"- {p}")
            with right:
                st.subheader("Cons")
                for p in a.get("cons", []):
                    st.markdown(f"- {p}")
            if a.get("allergens"):
                st.warning("Allergens: " + ", ".join(a["allergens"]))
            if a.get("additives_of_concern"):
                st.subheader("Additives of concern")
                for ad in a["additives_of_concern"]:
                    st.markdown(f"- **{ad['name']}**: {ad['reason']}")
            with st.expander("Nutrition facts"):
                st.json(a.get("nutrition_facts", {}))
            with st.expander("Ingredients"):
                st.write(", ".join(a.get("ingredients", [])))
            with st.expander("Raw OCR text"):
                st.text(result.get("extracted_text", ""))
            st.caption("General guidance only, not medical advice.")
