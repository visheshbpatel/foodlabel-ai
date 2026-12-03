"""Build an offline better-products cache from Open Food Facts."""

import argparse
import json
import logging
import math
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from pydantic import ValidationError

from backend.alternatives import (
    AlternativeCache,
    CachedProduct,
    CacheFetchLog,
)
from backend.category import FoodCategory, get_categories
from backend.schemas import ExtractedLabel, NutritionFacts
from backend.scoring import score_label

_DATA_DIRECTORY = _PROJECT_ROOT / "backend" / "data"
_CACHE_PATH = _DATA_DIRECTORY / "alternatives_cache.json"
_API_URL = "https://world.openfoodfacts.org/api/v2/search"
_USER_AGENT = "FoodLabelAI alternatives cache builder (offline cache; contact project maintainers)"
_ATTRIBUTION = (
    "Data from Open Food Facts, available under the Open Database License (ODbL): "
    "https://world.openfoodfacts.org/data"
)
_logger = logging.getLogger(__name__)


def _number(value: Any) -> float | None:
    """Convert a finite numeric value from OFF nutriments."""
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def off_product_to_label(
    product: dict[str, Any], nutrition_basis: str
) -> ExtractedLabel | None:
    """Convert an OFF product's per-100 g nutriments to the app's label schema."""
    nutriments = product.get("nutriments")
    if not isinstance(nutriments, dict):
        return None

    energy_kj = _number(nutriments.get("energy-kj_100g"))
    energy_kcal = _number(nutriments.get("energy-kcal_100g"))
    if energy_kj is None and energy_kcal is not None:
        energy_kj = energy_kcal * 4.184
    elif energy_kcal is None and energy_kj is not None:
        energy_kcal = energy_kj / 4.184

    salt_g = _number(nutriments.get("salt_100g"))
    sodium_g = _number(nutriments.get("sodium_100g"))
    sodium_mg = sodium_g * 1000 if sodium_g is not None else (
        salt_g * 400 if salt_g is not None else None
    )
    nutrition = NutritionFacts(
        energy_kj=energy_kj,
        energy_kcal=energy_kcal,
        protein_g=_number(nutriments.get("proteins_100g")),
        carbs_g=_number(nutriments.get("carbohydrates_100g")),
        sugars_g=_number(nutriments.get("sugars_100g")),
        added_sugars_g=_number(nutriments.get("added-sugars_100g")),
        fat_g=_number(nutriments.get("fat_100g")),
        saturated_fat_g=_number(nutriments.get("saturated-fat_100g")),
        trans_fat_g=_number(nutriments.get("trans-fat_100g")),
        fibre_g=_number(nutriments.get("fiber_100g")),
        salt_g=salt_g,
        sodium_mg=sodium_mg,
        basis=nutrition_basis,
    )
    product_name = product.get("product_name")
    name = product_name.strip() if isinstance(product_name, str) else None
    code = product.get("code")
    barcode = str(code).strip() if code is not None else None
    return ExtractedLabel(
        product_name=name or None,
        barcode=barcode or None,
        nutrition=nutrition,
    )


class OpenFoodFactsClient:
    """Rate-limited client with retries for transient OFF search failures."""

    def __init__(self) -> None:
        """Initialize request-throttling state."""
        self._last_request_at: float | None = None

    def _wait_before_request(self, retry_delay: float = 0) -> None:
        """Enforce at least one second between requests, including retries."""
        now = time.monotonic()
        if self._last_request_at is None:
            delay = retry_delay
        else:
            delay = max(
                retry_delay,
                1 - (now - self._last_request_at),
            )
        if delay > 0:
            time.sleep(delay)

    def search(
        self, country: str, category_tag: str, page: int
    ) -> list[dict[str, Any]]:
        """Fetch one OFF search page, retrying rate limits and server errors."""
        query = urlencode(
            {
                "countries_tags_en": country,
                "categories_tags_en": category_tag,
                "fields": "code,product_name,brands,nutriments",
                "page_size": 20,
                "page": page,
            }
        )
        request = Request(
            f"{_API_URL}?{query}",
            headers={"User-Agent": _USER_AGENT, "Accept": "application/json"},
        )
        for attempt in range(4):
            self._wait_before_request(
                retry_delay=2**attempt if attempt else 0
            )
            self._last_request_at = time.monotonic()
            try:
                with urlopen(request, timeout=30) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                products = payload.get("products", [])
                if not isinstance(products, list):
                    raise TypeError("Open Food Facts returned an invalid products list")
                return products
            except HTTPError as exc:
                retryable = exc.code == 429 or 500 <= exc.code <= 599
                if not retryable or attempt == 3:
                    raise
                _logger.warning(
                    "Open Food Facts returned HTTP %s; retrying page %s",
                    exc.code,
                    page,
                )
        raise RuntimeError("Open Food Facts retry loop ended unexpectedly")


def fetch_category_products(
    category: FoodCategory,
    max_pages: int,
    client: OpenFoodFactsClient,
) -> tuple[list[dict[str, Any]], list[CacheFetchLog], int]:
    """Fetch category tags and return products, tag logs, and scorable count."""
    all_products: dict[str, dict[str, Any]] = {}
    logs: list[CacheFetchLog] = []
    fetched_count = 0
    scorable_count = 0
    for tag in category.off_category_tags:
        print(f"  Fetching {category.id}: {tag}")
        tag_products: list[dict[str, Any]] = []
        for page in range(1, max_pages + 1):
            page_products = client.search("india", tag, page)
            tag_products.extend(page_products)
            if len(page_products) < 20:
                break
        fetched_count += len(tag_products)
        if not tag_products:
            warning = (
                f"WARNING: Open Food Facts tag {tag!r} returned 0 products; "
                "the tag may need verifying at "
                "world.openfoodfacts.org/categories."
            )
            _logger.warning(warning)
            print(warning)

        tag_scorable = 0
        for product in tag_products:
            if not isinstance(product, dict):
                continue
            label = off_product_to_label(product, category.nutrition_basis)
            if label is None:
                continue
            result = score_label(label)
            if not result.rated or result.confidence not in {"medium", "high"}:
                continue
            tag_scorable += 1
            scorable_count += 1
            if label.product_name and label.barcode:
                all_products[label.barcode] = product
        logs.append(
            CacheFetchLog(
                category_id=category.id,
                off_category_tag=tag,
                fetched_count=len(tag_products),
                retained_count=tag_scorable,
            )
        )
    return list(all_products.values()), logs, scorable_count


def score_products(
    products: list[dict[str, Any]], category: FoodCategory, fetched_at: datetime
) -> list[CachedProduct]:
    """Score, validate, deduplicate, and rank products for the category."""
    best_by_barcode: dict[str, CachedProduct] = {}
    for product in products:
        label = off_product_to_label(product, category.nutrition_basis)
        if label is None or not label.product_name or not label.barcode:
            continue
        result = score_label(label)
        if (
            not result.rated
            or result.confidence not in {"medium", "high"}
            or result.score_0_100 is None
        ):
            continue
        cached = CachedProduct(
            name=label.product_name,
            brand=(
                product["brands"].strip()
                if isinstance(product.get("brands"), str)
                and product["brands"].strip()
                else None
            ),
            barcode=label.barcode,
            grade=result.grade,
            score_0_100=result.score_0_100,
            key_nutrients_per_100g={
                key: getattr(label.nutrition, key)
                for key in (
                    "energy_kj",
                    "sugars_g",
                    "saturated_fat_g",
                    "sodium_mg",
                    "fibre_g",
                    "protein_g",
                )
            },
            source="Open Food Facts",
            fetched_at=fetched_at,
        )
        previous = best_by_barcode.get(cached.barcode)
        if previous is None or cached.score_0_100 > previous.score_0_100:
            best_by_barcode[cached.barcode] = cached
    return sorted(
        best_by_barcode.values(),
        key=lambda item: (-item.score_0_100, item.name.casefold(), item.barcode),
    )[:15]


def merge_category_products(
    cache: AlternativeCache,
    category_id: str,
    products: list[CachedProduct],
) -> bool:
    """Replace a category only when its new scored result is non-empty."""
    if not products:
        return False
    cache.categories[category_id] = products
    return True


def _load_existing_cache(cache_path: Path) -> AlternativeCache:
    """Load the existing validated cache, or create an attributed empty cache."""
    try:
        return AlternativeCache.model_validate_json(
            cache_path.read_text(encoding="utf-8")
        )
    except FileNotFoundError:
        return AlternativeCache(attribution=_ATTRIBUTION)
    except ValidationError as exc:
        raise ValueError(f"Invalid alternatives cache at {cache_path}: {exc}") from exc


def build_cache(
    category_id: str | None = None,
    max_pages: int = 3,
    dry_run: bool = False,
    refresh: bool = False,
    cache_path: Path = _CACHE_PATH,
) -> None:
    """Fetch and merge requested category products into the offline cache."""
    categories = get_categories()
    by_id = {category.id: category for category in categories}
    if category_id is not None and category_id not in by_id:
        raise ValueError(f"Unknown category id: {category_id}")

    cache = _load_existing_cache(cache_path)
    target_categories = (
        [by_id[category_id]] if category_id else categories
    )
    summaries: list[tuple[str, int, int, int]] = []
    fetch_logs = [
        entry
        for entry in cache.fetch_log
        if entry.category_id not in {category.id for category in target_categories}
    ]
    client = OpenFoodFactsClient()
    for category in target_categories:
        if cache.categories.get(category.id) and not refresh:
            print(
                f"Skipping {category.id}: already cached "
                f"(fetched 0, scorable 0, kept {len(cache.categories[category.id])}; "
                "use --refresh to refetch)."
            )
            continue
        print(f"Building alternatives for {category.id}")
        products, logs, scorable_count = fetch_category_products(
            category, max_pages, client
        )
        now = datetime.now(UTC)
        scored = score_products(products, category, now)
        fetched_count = sum(entry.fetched_count for entry in logs)
        if not dry_run:
            merge_category_products(cache, category.id, scored)
            fetch_logs.extend(logs)
        summaries.append(
            (category.id, fetched_count, scorable_count, len(scored))
        )
        print(
            f"{category.id}: fetched {fetched_count}, "
            f"scorable {scorable_count}, kept {len(scored)}"
        )

    if not dry_run:
        cache.fetch_log = fetch_logs
        cache.attribution = cache.attribution or _ATTRIBUTION
        cache.fetched_at = datetime.now(UTC)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(
            json.dumps(cache.model_dump(mode="json"), indent=2) + "\n",
            encoding="utf-8",
        )
    if not summaries:
        print("No categories fetched.")


def main() -> None:
    """Parse CLI options and build the requested cache."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--category", help="Build one category id only")
    parser.add_argument(
        "--max-pages",
        type=int,
        default=3,
        help="Maximum search pages per OFF tag (default: 3)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and print summaries without writing the cache",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Refetch categories that already have cached entries",
    )
    args = parser.parse_args()
    if args.max_pages < 1:
        parser.error("--max-pages must be at least 1")
    try:
        build_cache(
            category_id=args.category,
            max_pages=args.max_pages,
            dry_run=args.dry_run,
            refresh=args.refresh,
        )
    except (OSError, ValueError, HTTPError) as exc:
        parser.exit(1, f"Error building alternatives cache: {exc}\n")


if __name__ == "__main__":
    main()
