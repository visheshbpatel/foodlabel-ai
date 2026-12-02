# Batch evaluation

- Products processed: 15
- Hand-verified against pack: 0
Reference values are from Open Food Facts and are only partly hand-verified; treat these comparisons as an evaluation aid.
Health grades are general guidance, not medical advice.

## Per-field results

| Field | Accuracy | Missing rate | Matches / evaluated |
|---|---:|---:|---:|
| energy_kcal | 100.0% | 0.0% | 13 / 13 |
| sugars_g | 92.9% | 0.0% | 13 / 14 |
| saturated_fat_g | 50.0% | 35.7% | 7 / 14 |
| sodium_mg | 69.2% | 15.4% | 9 / 13 |
| fibre_g | 22.2% | 77.8% | 2 / 9 |
| protein_g | 100.0% | 0.0% | 14 / 14 |

## Rated vs unrated

- Rated: 14 of 15
- Unrated: 1 of 15

## Reference data issues

- Parle-G (002): energy_kcal=3.4 (below 3.5 times the sugar reference)
- bourbon (003): sodium_mg=118000 (over 5000 mg for a non-salt product)

## Extraction sources

| Source | Products |
|---|---:|
| vision | 15 |
| ocr | 0 |
| merged | 0 |

## Grade distribution

| Grade | Products |
|---|---:|
| A | 0 |
| B | 0 |
| C | 1 |
| D | 1 |
| E | 12 |

## Confidence distribution

| Confidence | Products |
|---|---:|
| high | 2 |
| medium | 12 |
| low | 1 |

- Mean latency: 48432.80 ms
- P95 latency: 84597.98 ms

## Product comparisons

| Product | Energy kcal | Sugars g | Saturated fat g | Sodium mg | Fibre g | Protein g |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| Parle-G Biscuit (001) | ✓ | ✓ | ✗ | ✓ | ✗ | ✓ |
| Parle-G (002) | — | ✓ | ✓ | ✗ | ✗ | ✓ |
| bourbon (003) | ✓ | ✓ | ✗ | — | — | ✓ |
| Sting Energy (004) | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ |
| balaji wafers chataka pataka (005) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Good Day - Cashew Cookies (006) | ✓ | ✓ | ✓ | ✗ | ✗ | ✓ |
| Mung Dal (007) | ✓ | ✗ | ✗ | ✗ | — | ✓ |
| Thums up (008) | ✓ | ✓ | ✗ | ✓ | ✗ | ✓ |
| Balaji Wafers Masala Sev Murmura (009) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Wheelos Masala Flavour (010) | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ |
| Sprite (011) | ✓ | ✓ | ✗ | ✓ | — | ✓ |
| Original Oreo (012) | ✓ | ✓ | ✓ | ✓ | — | ✓ |
| Tata Salt (013) | ✓ | ✓ | ✗ | ✗ | ✗ | ✓ |
| maggi (014) | — | — | — | — | — | — |
| Sprite (015) | ✓ | ✓ | ✗ | ✓ | — | ✓ |

## Failure cases

| Product | Failing stage | Reason |
|---|---|---|
| Mung Dal (007) | comparison | Poor OCR confidence. |
| Tata Salt (013) | comparison | Poor OCR confidence. |
| Parle-G Biscuit (001) | comparison | Poor OCR confidence. |
| Parle-G (002) | comparison | Poor OCR confidence. |
| Good Day - Cashew Cookies (006) | comparison | Poor OCR confidence. |
