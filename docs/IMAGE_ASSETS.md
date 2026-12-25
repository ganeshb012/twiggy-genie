# Twiggy Genie — Image Assets & Licensing

All restaurant and dish photographs displayed in Twiggy Genie are **original, AI-generated editorial food photographs** created specifically for this project and stored locally as compressed WebP files under:

- `frontend/public/images/restaurants/` (8 files, `800×450`, WebP quality `78`)
- `frontend/public/images/dishes/` (5 files, `640×480`, WebP quality `78`)

**Total size:** **613.0 KB** across 13 files (zero external image hotlinks).

## Provenance & Disclosure

- **Source / Generator:** Original images generated via Google's built-in Nano Banana (`gemini-nano-banana-3`) image generation tool during development.
- **License / Usage:** Original synthetic assets generated for the Twiggy Genie project; no third-party stock photography or watermarked imagery is used.
- **Representative Imagery Disclosure:** All images are representative food photography aligned to Twiggy Genie's warm-white (`#FAF9F6`) and dark forest-green (`#263F34`) visual aesthetic. They are **not** actual photographs of the synthetic restaurants in the AccioJob dataset.
- **Original Dataset Integrity:** No restaurant names, IDs, prices, ratings, cuisines, dietary classifications, or allergen metadata in `twiggy_genie_v1/` were modified.

## Restaurant Covers (100% Coverage — 120 / 120 Restaurants)

| File | Cuisine | Dataset Restaurants | Dimensions | Size |
|---|---|---|---|---|
| `south-indian.webp` | South Indian | 18 | 800×450 | 50.8 KB |
| `north-indian.webp` | North Indian | 15 | 800×450 | 53.8 KB |
| `chinese.webp` | Chinese | 15 | 800×450 | 51.4 KB |
| `street-food.webp` | Street Food | 15 | 800×450 | 62.4 KB |
| `healthy.webp` | Healthy | 15 | 800×450 | 65.2 KB |
| `seafood.webp` | Seafood | 15 | 800×450 | 50.9 KB |
| `biryani.webp` | Biryani | 14 | 800×450 | 54.0 KB |
| `desserts.webp` | Desserts | 13 | 800×450 | 42.0 KB |

**Subtotal:** 430.5 KB

## Dedicated Dish Photographs

| File | Mapped Base Dishes | Diet Class | Dimensions | Size |
|---|---|---|---|---|
| `paneer-butter-masala.webp` | Paneer Butter Masala, Kadai Paneer | `veg` | 640×480 | 40.7 KB |
| `dal-makhani.webp` | Dal Makhani | `veg` | 640×480 | 43.6 KB |
| `idli-sambar.webp` | Idli Sambar | `veg` | 640×480 | 30.1 KB |
| `masala-dosa.webp` | Masala Dosa, Mysore Masala Dosa | `veg` | 640×480 | 33.1 KB |
| `jeera-rice.webp` | Jeera Rice | `veg` | 640×480 | 34.9 KB |

**Subtotal:** 182.4 KB

## Diet-Safety Invariant & Coverage

Exact coverage verified against `twiggy_genie_v1/` (120 restaurants, 3,000 dishes):

- **Restaurants with cover photo:** **120 / 120 (100.0%)**
- **Dishes with dedicated close-up photo:** **391 / 3,000 (13.0%)**
- **Dishes with diet-safe representative spread:** **2,168 / 3,000 (72.3%)**
- **Dishes with neutral fallback:** **441 / 3,000 (14.7%)**
- **Total dishes with photography:** **2,559 / 3,000 (85.3%)**

Managed centrally in `frontend/src/lib/imageAssets.ts`:

- Variant suffixes such as `(Regular)`, `(Special)`, `(Large)`, `(Combo)`, and `(Jain)` are stripped before lookup so variants reuse the representative image cleanly.
- **Strict diet safety:** `veg` and `jain` dishes can **only** resolve to `veg`-classified images. A vegetarian dish at a Seafood restaurant (e.g., `Veg Thali (Coastal)`) never displays `seafood.webp` and instead renders a neutral fallback icon.
- **Representative cuisine spread fallback:** Base dishes whose dedicated close-up image hit the generator quota (HTTP 429) reuse their matching diet-safe cuisine spread (e.g., `Pav Bhaji` → `street-food.webp`, `Gulab Jamun` → `desserts.webp`, `Fish Fry` → `seafood.webp`).
- **Neutral fallback:** Dishes without a visually appropriate, diet-safe photograph (such as `Veg Thali (Coastal)`, `Butter Chicken`, `Rogan Josh`, `Chettinad Chicken`, `Chicken Kathi Roll`, `Grilled Chicken Bowl`, and `Kung Pao Chicken`) render a calm neutral `UtensilsCrossed` placeholder on `#FAF9F6`.

## Known Limitations

- Generating dedicated close-ups for the remaining base dishes paused after hitting the image generation tool's temporary quota limit (`HTTP 429 RESOURCE_EXHAUSTED`). Those dishes gracefully use either diet-safe cuisine spreads or the neutral fallback until additional dedicated close-ups are generated.
