# Batch evaluation

- Products processed: 15
- Hand-verified against pack: 0
Reference values are from Open Food Facts and are only partly hand-verified; treat these comparisons as an evaluation aid.
Health grades are general guidance, not medical advice.

## Per-field results

| Field | Accuracy | Missing rate | Matches / evaluated |
|---|---:|---:|---:|
| energy_kcal | 46.2% | 46.2% | 6 / 13 |
| sugars_g | 42.9% | 50.0% | 6 / 14 |
| saturated_fat_g | 21.4% | 64.3% | 3 / 14 |
| sodium_mg | 7.7% | 76.9% | 1 / 13 |
| fibre_g | 11.1% | 77.8% | 1 / 9 |
| protein_g | 35.7% | 64.3% | 5 / 14 |

## Rated vs unrated

- Rated: 6 of 15
- Unrated: 9 of 15

## Reference data issues

- Parle-G (002): energy_kcal=3.4 (below 3.5 times the sugar reference)
- bourbon (003): sodium_mg=118000 (over 5000 mg for a non-salt product)

## Grade distribution

| Grade | Products |
|---|---:|
| A | 0 |
| B | 1 |
| C | 1 |
| D | 1 |
| E | 3 |

## Confidence distribution

| Confidence | Products |
|---|---:|
| high | 0 |
| medium | 3 |
| low | 12 |

- Mean latency: 19149.21 ms
- P95 latency: 45434.81 ms

## Product comparisons

| Product | Energy kcal | Sugars g | Saturated fat g | Sodium mg | Fibre g | Protein g |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| Parle-G Biscuit (001) | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| Parle-G (002) | — | ✓ | ✓ | ✗ | ✓ | ✓ |
| bourbon (003) | ✓ | ✓ | ✗ | — | — | ✓ |
| Sting Energy (004) | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ |
| balaji wafers chataka pataka (005) | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| Good Day - Cashew Cookies (006) | ✓ | ✗ | ✓ | ✗ | ✗ | ✓ |
| Mung Dal (007) | ✗ | ✗ | ✗ | ✗ | — | ✗ |
| Thums up (008) | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| Balaji Wafers Masala Sev Murmura (009) | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| Wheelos Masala Flavour (010) | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| Sprite (011) | ✓ | ✓ | ✗ | ✓ | — | ✓ |
| Original Oreo (012) | ✗ | ✗ | ✗ | ✗ | — | ✗ |
| Tata Salt (013) | ✓ | ✓ | ✗ | ✗ | ✗ | ✓ |
| maggi (014) | — | — | — | — | — | — |
| Sprite (015) | ✓ | ✓ | ✗ | ✗ | — | ✗ |

## Failure cases

| Product | Failing stage | Reason |
|---|---|---|
| Parle-G Biscuit (001) | comparison | Poor OCR confidence. |
| balaji wafers chataka pataka (005) | comparison | Wrong number for energy_kcal. |
| Thums up (008) | comparison | Field missing in OCR text: energy_kcal. |
| Balaji Wafers Masala Sev Murmura (009) | comparison | Field missing after extraction: energy_kcal. |
| Wheelos Masala Flavour (010) | comparison | Field missing in OCR text: energy_kcal. |
