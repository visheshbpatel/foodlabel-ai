"""Download nutrition + ingredients label photos for Indian products from Open Food Facts.

Usage (from the project root, with .venv active):
    python scripts/fetch_off_images.py 15

Writes images and a draft labels_draft.csv to OUT. The nutrition numbers in the CSV come
from Open Food Facts (crowd-sourced) and MUST be checked against the photo before use.
"""
import csv
import sys
import time
from pathlib import Path

import requests

HEADERS = {
    "User-Agent": "FoodLabelAI-student-project/0.1 (https://github.com/visheshbpatel/foodlabel-ai)"
}
SEARCH = "https://world.openfoodfacts.org/api/v2/search"
IMG_BASE = "https://images.openfoodfacts.org/images/products/"
OUT = Path(r"V:\Project Eagle\label-photos")
TARGET = int(sys.argv[1]) if len(sys.argv) > 1 else 30


def barcode_path(code: str) -> str:
    """Turn a barcode into Open Food Facts' folder path, e.g. 343/566/076/8163."""
    code = code.zfill(13)
    return f"{code[:3]}/{code[3:6]}/{code[6:9]}/{code[9:]}"


def pick(images: dict, prefix: str):
    """Pick the best image key for a prefix such as 'nutrition', preferring English."""
    keys = [
        k for k, v in images.items()
        if k.startswith(prefix) and isinstance(v, dict) and v.get("rev")
    ]
    keys.sort(key=lambda k: (not k.endswith("_en"), k))
    return keys[0] if keys else None


def download(code: str, key: str, rev, dest: Path) -> bool:
    """Download one full-size image; return True if it looks valid."""
    url = f"{IMG_BASE}{barcode_path(code)}/{key}.{rev}.full.jpg"
    try:
        r = requests.get(url, headers=HEADERS, timeout=30)
    except requests.RequestException:
        return False
    if r.ok and len(r.content) > 5000:
        dest.write_bytes(r.content)
        return True
    return False


def search(page: int) -> list:
    """Query Open Food Facts with retries when the server is busy."""
    for attempt in range(5):
        r = requests.get(
            SEARCH,
            headers=HEADERS,
            timeout=60,
            params={
                "countries_tags_en": "india",
                "page": page,
                "page_size": 20,
                "fields": "code,product_name,brands,images,nutriments",
            },
        )
        if r.status_code in (429, 500, 502, 503, 504):
            wait = 5 * 2**attempt
            print(f"Server busy ({r.status_code}); retrying in {wait}s...")
            time.sleep(wait)
            continue
        r.raise_for_status()
        return r.json().get("products", [])
    raise SystemExit("Open Food Facts is busy right now. Try again in a few minutes.")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows, brand_count, page = [], {}, 1
    while len(rows) < TARGET and page <= 60:
        products = search(page)
        if not products:
            break
        for p in products:
            if len(rows) >= TARGET:
                break
            code, images = p.get("code", ""), p.get("images") or {}
            brand = (p.get("brands") or "unknown").split(",")[0].strip().lower()
            nut, ing = pick(images, "nutrition"), pick(images, "ingredients")
            if not (code and nut and ing) or brand_count.get(brand, 0) >= 2:
                continue
            idx = f"{len(rows) + 1:03d}"
            ok1 = download(code, nut, images[nut]["rev"], OUT / f"{idx}_{code}_nutrition.jpg")
            time.sleep(1)
            ok2 = download(code, ing, images[ing]["rev"], OUT / f"{idx}_{code}_ingredients.jpg")
            time.sleep(1)
            if not (ok1 and ok2):
                continue
            n = p.get("nutriments", {})
            sodium_g = n.get("sodium_100g")
            rows.append(
                {
                    "id": idx,
                    "barcode": code,
                    "product_name": p.get("product_name", ""),
                    "brand": brand,
                    "energy_kcal": n.get("energy-kcal_100g", ""),
                    "sugars_g": n.get("sugars_100g", ""),
                    "saturated_fat_g": n.get("saturated-fat_100g", ""),
                    "sodium_mg": round(sodium_g * 1000)
                    if isinstance(sodium_g, (int, float))
                    else "",
                    "fibre_g": n.get("fiber_100g", ""),
                    "protein_g": n.get("proteins_100g", ""),
                    "VERIFIED_AGAINST_PACK": "NO",
                }
            )
            brand_count[brand] = brand_count.get(brand, 0) + 1
            print("saved", idx, p.get("product_name"))
        page += 1
    if rows:
        with open(OUT / "labels_draft.csv", "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    print(f"Done: {len(rows)} products in {OUT}")


if __name__ == "__main__":
    main()