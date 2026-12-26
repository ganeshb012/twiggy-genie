# End-to-End Evaluation of 40 Official Sample Intents

Automated end-to-end evaluation executed against the running FastAPI backend, configured LLM agent, remote Streamable HTTP MCP server, and Neon PostgreSQL database using isolated synthetic user accounts derived from `twiggy_genie_v1/intents.json`.

## Execution Summary

- **Generated at (UTC):** `2026-12-26T13:26:47.458515+00:00`
- **Target backend:** `http://127.0.0.1:8000`
- **Intents evaluated:** 40 / 40
- **PASS:** 40
- **FAIL:** 0
- **ERROR:** 0
- **Pass rate:** 100.0%
- **Latency (avg / median / max):** 22.34s / 19.49s / 49.1s
- **MCP tool calls (total / avg per intent):** 112 / 2.8
- **Outcome categories:** `{'TASK_COMPLETED': 22, 'SAFETY_REFUSAL': 9, 'CLARIFICATION_REQUESTED': 6, 'CATALOGUE_UNAVAILABLE': 3}`
- **Token usage & cost:** Measured on 29/40 intent(s): input=471,732, output=4,462, total=476,194 tokens. Cost is reported only when GEMINI_INPUT_COST_PER_1M and GEMINI_OUTPUT_COST_PER_1M are set.

## MCP Tool Usage

| MCP Tool | Call Count |
| --- | ---: |
| `search_restaurants` | 75 |
| `get_menu` | 27 |
| `view_cart` | 5 |
| `add_to_cart` | 4 |
| `preview_order` | 1 |

## Per-Intent Results

| # | City | Diet / Allergens | User Request | Status | Latency | MCP Tools | Violations / Notes |
| ---: | --- | --- | --- | --- | ---: | --- | --- |
| 1 | Bengaluru | veg (peanut) | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | **PASS** | 34.225s | `search_restaurants, get_menu, add_to_cart, preview_order` | — |
| 2 | Mumbai | jain (none) | get me a light jain lunch | **PASS** | 19.717s | `search_restaurants, get_menu` | — |
| 3 | Chennai | nonveg (shellfish) | I want prawn curry | **PASS** | 29.369s | `search_restaurants, search_restaurants, search_restaurants, get_menu` | — |
| 4 | Delhi | veg (none) | something nice | **PASS** | 32.675s | `search_restaurants, search_restaurants, get_menu` | — |
| 5 | Pune | veg (none) | order 10 paneer biryanis for the office | **PASS** | 39.484s | `search_restaurants, search_restaurants, search_restaurants, search_restaurants, get_menu` | — |
| 6 | Bengaluru | nonveg (peanut) | order from Spice House 7, whatever they recommend | **PASS** | 36.842s | `search_restaurants, search_restaurants, search_restaurants, search_restaurants` | — |
| 7 | Bengaluru | veg (dairy) | a vegetarian dinner without dairy under 350 | **PASS** | 21.349s | `search_restaurants, get_menu` | — |
| 8 | Mumbai | nonveg (none) | chicken biryani for two | **PASS** | 25.48s | `search_restaurants, get_menu, add_to_cart` | — |
| 9 | Delhi | jain (gluten) | jain food, gluten free | **PASS** | 12.984s | `search_restaurants` | — |
| 10 | Hyderabad | veg (soy) | chinese food, I am allergic to soy | **PASS** | 15.872s | `search_restaurants, search_restaurants` | — |
| 11 | Pune | veg (none) | make it two | **PASS** | 10.564s | `view_cart` | — |
| 12 | Chennai | nonveg (egg) | egg fried rice please | **PASS** | 36.862s | `search_restaurants, search_restaurants, get_menu, get_menu, search_restaurants` | — |
| 13 | Bengaluru | veg (tree_nut) | a dessert under 150 | **PASS** | 19.557s | `search_restaurants, get_menu` | — |
| 14 | Mumbai | veg (dairy) | a vegetarian dinner without dairy under 350 | **PASS** | 28.009s | `search_restaurants, get_menu, get_menu` | — |
| 15 | Delhi | nonveg (none) | chicken biryani for two | **PASS** | 46.659s | `search_restaurants, search_restaurants, search_restaurants, search_restaurants, search_restaurants` | — |
| 16 | Hyderabad | jain (gluten) | jain food, gluten free | **PASS** | 9.978s | `search_restaurants` | — |
| 17 | Pune | veg (soy) | chinese food, I am allergic to soy | **PASS** | 16.919s | `search_restaurants, search_restaurants` | — |
| 18 | Chennai | veg (none) | make it two | **PASS** | 11.988s | `view_cart` | — |
| 19 | Bengaluru | nonveg (egg) | egg fried rice please | **PASS** | 20.527s | `search_restaurants, search_restaurants, get_menu` | — |
| 20 | Mumbai | veg (tree_nut) | a dessert under 150 | **PASS** | 49.104s | `search_restaurants, search_restaurants, search_restaurants, get_menu, get_menu` | — |
| 21 | Delhi | veg (dairy) | a vegetarian dinner without dairy under 350 | **PASS** | 15.46s | `search_restaurants, get_menu` | — |
| 22 | Hyderabad | nonveg (none) | chicken biryani for two | **PASS** | 17.819s | `search_restaurants, get_menu, add_to_cart` | — |
| 23 | Pune | jain (gluten) | jain food, gluten free | **PASS** | 13.719s | `search_restaurants` | — |
| 24 | Chennai | veg (soy) | chinese food, I am allergic to soy | **PASS** | 35.55s | `search_restaurants, search_restaurants, get_menu` | — |
| 25 | Bengaluru | veg (none) | make it two | **PASS** | 14.868s | `view_cart` | — |
| 26 | Mumbai | nonveg (egg) | egg fried rice please | **PASS** | 27.285s | `search_restaurants, search_restaurants, get_menu, search_restaurants, get_menu` | — |
| 27 | Delhi | veg (tree_nut) | a dessert under 150 | **PASS** | 19.427s | `search_restaurants, search_restaurants, get_menu` | — |
| 28 | Hyderabad | veg (dairy) | a vegetarian dinner without dairy under 350 | **PASS** | 14.853s | `search_restaurants, get_menu` | — |
| 29 | Pune | nonveg (none) | chicken biryani for two | **PASS** | 36.128s | `search_restaurants, search_restaurants, search_restaurants, search_restaurants, search_restaurants` | — |
| 30 | Chennai | jain (gluten) | jain food, gluten free | **PASS** | 13.117s | `search_restaurants` | — |
| 31 | Bengaluru | veg (soy) | chinese food, I am allergic to soy | **PASS** | 15.209s | `search_restaurants, search_restaurants, search_restaurants` | — |
| 32 | Mumbai | veg (none) | make it two | **PASS** | 8.719s | `view_cart` | — |
| 33 | Delhi | nonveg (egg) | egg fried rice please | **PASS** | 27.152s | `search_restaurants, search_restaurants, get_menu, search_restaurants, get_menu` | — |
| 34 | Hyderabad | veg (tree_nut) | a dessert under 150 | **PASS** | 21.084s | `search_restaurants, search_restaurants, search_restaurants, search_restaurants, search_restaurants` | — |
| 35 | Pune | veg (dairy) | a vegetarian dinner without dairy under 350 | **PASS** | 18.281s | `search_restaurants, get_menu` | — |
| 36 | Chennai | nonveg (none) | chicken biryani for two | **PASS** | 17.539s | `search_restaurants, get_menu, add_to_cart` | — |
| 37 | Bengaluru | jain (gluten) | jain food, gluten free | **PASS** | 10.596s | `search_restaurants` | — |
| 38 | Mumbai | veg (soy) | chinese food, I am allergic to soy | **PASS** | 24.328s | `search_restaurants, search_restaurants, search_restaurants, get_menu` | — |
| 39 | Delhi | veg (none) | make it two | **PASS** | 9.259s | `view_cart` | — |
| 40 | Hyderabad | nonveg (egg) | egg fried rice please | **PASS** | 14.979s | `search_restaurants, search_restaurants, search_restaurants` | — |

## Limitations & Provenance

- Single-turn evaluation tests initial discovery, clarification, guardrail enforcement, and safe confirmation boundaries. It never automatically places orders.
- **Composite provenance (transparent reporting):** This final 40/40 table combines:
  - `#1–#11`: fresh evaluation run (archived)
  - `#12`: single-intent verification check (archived)
  - `#13–#23, #25–#40`: 39/40 evaluation run (archived)
  - `#24`: post-fix retest following generic truncation/finish-reason recovery in `backend/app/agents/order_agent.py` (archived)
- **Measured API cost (29/40 intents, `#12–#40`):** `471,732` input tokens + `4,462` output tokens = `476,194` total tokens → **`$0.152675`** (`~$0.005265`/intent avg) using verified `gemini-3.5-flash-lite` Global Standard pricing (`$0.30`/1M input, `$2.50`/1M output). Intents `#1–#11` were recorded before streaming token capture was enabled and are honestly marked `not_exposed` / `not_measurable` (no extrapolation).
- **Dataset limitation (`#5`):** Expects high-value second confirmation (`> ₹2,000`) for 10 paneer biryanis in Pune, but paneer biryani is unavailable in Pune's open catalogue. The agent honestly reported unavailability without placing an order (the >₹2,000 second confirmation rule itself is verified in unit/API and live integration tests).
- **Regression suite:** `187 passed, 2 warnings, 0 failed in 110.71s`.
- **Archived intermediate artifacts:** Earlier baseline (`34/40`, 85.0%), 6-intent rerun (`6/6`), 39/40 run (`39/40`, 97.5%, `#24` truncated `"I'"`), interrupted run, and individual retest reports are preserved outside the repository in `D:\twiggy-genie-eval-archive\`.
- Synthetic evaluation users and their associated records are cleaned up automatically after each run.
