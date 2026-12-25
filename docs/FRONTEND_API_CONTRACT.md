# Twiggy Genie — Frontend API & SSE Integration Contract

Derived directly from the verified backend implementation (Phases 1–4E, live Neon PostgreSQL migration `0005_conv_confirm`).

## 1. Base URL & Authentication

- **Local Development Base URL:** `http://localhost:8000` (or configured `VITE_API_BASE_URL`)
- **CORS:** Configured via `CORS_ORIGINS` (default `http://localhost:5173,http://127.0.0.1:5173`)
- **Auth Header (all protected endpoints):**
  ```http
  Authorization: Bearer <jwt_token>
  Content-Type: application/json
  ```
- **Security Rules:**
  - Never send `token` / `access_token` in URL query parameters (rejected with `400` on SSE endpoints).
  - Never send `user_id` as an authority field in request bodies (`extra="forbid"` rejects unexpected fields).
  - User identity is derived strictly from the signed Bearer JWT.

## 2. Authentication, Profile & Evaluation Token APIs

| Method | Path | Auth | Request Body | Response |
| --- | --- | --- | --- | --- |
| `GET` | `/api/health` | Public | — | `{"status": "ok", ...}` |
| `POST` | `/api/auth/register` | Public | `{name, email, password, city, address?, latitude?, longitude?, diet?, allergens?, default_budget?}` | `201`: `{access_token, token_type, profile}` |
| `POST` | `/api/auth/login` | Public | `{email, password}` | `200`: `{access_token, token_type, profile}` |
| `POST` | `/api/eval/token` | Public | `{"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 500}` | `200`: `{"token": "..."}` |
| `GET` | `/api/profile` | Bearer | — | `200`: `{user_id, name, email, city, address, latitude, longitude, diet, allergens, default_budget, is_eval}` |
| `PATCH` | `/api/profile` | Bearer | Partial profile fields (`extra="forbid"`) | `200`: updated profile |

**Supported `diet` values:** `veg`, `jain`, `eggetarian`, `nonveg`
**Supported `allergens` values:** `peanut`, `tree_nut`, `dairy`, `gluten`, `soy`, `egg`, `shellfish`

## 3. Conversation Management APIs

| Method | Path | Auth | Query / Body | Response |
| --- | --- | --- | --- | --- |
| `POST` | `/api/conversations` | Bearer | `{title?: string}` (`<=200` chars) | `201`: `{id, title, created_at, updated_at, message_count}` |
| `GET` | `/api/conversations` | Bearer | `?page=1&page_size=20` (`page_size <= 100`) | `200`: `{items: [...], total, page, page_size, total_pages}` |
| `GET` | `/api/conversations/{conversation_id}` | Bearer | `?page=1&page_size=50` (`page_size <= 200`) | `200`: `{id, title, created_at, updated_at, messages: [...], total_messages, page, page_size, total_pages}` |

- Messages are ordered deterministically by `sequence_num ASC`.
- Internal `role='system'` memory snapshots are **excluded** from list counts and message retrieval.
- Accessing another user's conversation returns `404`.

## 4. Real-Time Streaming Chat SSE (`POST /api/chat/stream`)

- **Headers:** `Authorization: Bearer <token>`, `Content-Type: application/json`, `Accept: text/event-stream`
- **Request Body (`extra="forbid"`):**
  ```json
  {
    "conversation_id": "uuid",
    "message": "Find open veg restaurants under 400",
    "client_request_id": "unique-client-id-min-8-chars"
  }
  ```
- **Error Responses (before stream starts):**
  - `401` — Missing/invalid/expired JWT
  - `404` — Conversation not found or owned by another user
  - `409` — `DUPLICATE_REQUEST` (same `client_request_id`) or `CONCURRENT_TURN_IN_PROGRESS` (active turn on same conversation)
- **SSE Frame Format:** `event: <type>\ndata: <json>\n\n`

| SSE Event | Payload Fields | UI Action |
| --- | --- | --- |
| `turn_started` | `{conversation_id, client_request_id}` | Show assistant typing indicator |
| `tool_started` | `{tool, args}` | Show live tool activity pill |
| `tool_completed` | `{tool, ok, error_code?}` | Update tool pill status |
| `catalogue_results` | `{tool, kind: "restaurants" \| "menu", data}` | Render verified restaurant/dish discovery cards from allowlisted MCP outputs (`search_restaurants`, `get_menu`) |
| `order_tracking` | `{order}` | Render interactive live order tracking card from verified MCP `track_order` output |
| `text_delta` | `{delta}` | Append incremental text chunk |
| `cart_updated` | `{tool, cart}` | Refresh live cart drawer immediately |
| `confirmation_required` | `{stage, total, expires_at, requires_budget_approval, requires_additional_confirmation, preview?}` | Render explicit Confirm / Cancel card (NO token sent to client) |
| `order_placed` | `{order}` | Show order confirmation & open live tracking |
| `error` | `{error_code, message}` | Display safe error banner |
| `done` | `{status, awaiting_confirmation, confirmation_stage, order_id?}` | End streaming state |

**Confirmation Stages (`confirmation_stage`):**
- `initial` — Normal preview confirmation required
- `budget_approval` — Exceeds profile default budget (`BUDGET_APPROVAL_REQUIRED`); separate explicit approval required
- `high_value` — Total strictly `> Rs 2000` (`ADDITIONAL_CONFIRMATION_REQUIRED`); exact `Rs 2000` requires only single confirmation

> **Frontend rule:** Never auto-confirm or auto-retry an uncertain order placement (`CONFIRMATION_UNCERTAIN` / `MCP_TIMEOUT`). Always prompt the user to check order history (`GET /api/orders`).

## 5. Restaurant, Cart & Order REST APIs

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/restaurants` | Search with `city`, `name`, `dish_name`, `cuisine`, `diet`, `jain_friendly`, `exclude_allergens`, `max_price`, `min_rating`, `spice_level`, `min_spice`, `max_spice`, `max_eta`, `include_closed`, `sort_by`, `sort_order`, `page`, `page_size` |
| `GET` | `/api/restaurants/{restaurant_id}` | Single restaurant detail + sanitized description + ETA |
| `GET` | `/api/restaurants/{restaurant_id}/menu` | Filtered menu with per-dish ETA |
| `GET` | `/api/cart` | View revalidated active cart |
| `POST` | `/api/cart/items` | `{dish_id, quantity?, requested_diet?, exclude_allergens?, max_budget?}` |
| `PATCH` | `/api/cart/items/{dish_id}` | `{quantity}` (absolute, `1..20`) |
| `DELETE` | `/api/cart/items/{dish_id}` | Remove dish (allowed even if now incompatible) |
| `DELETE` | `/api/cart` | Clear cart |
| `POST` | `/api/cart/budget-approval` | `{cart_id, cart_version, approved_total, pending_action?}` — order-only budget increase bound to exact cart ID, version, and DB-computed total (never alters profile budget, never bypasses diet/allergen guardrails, never places an order) |
| `POST` | `/api/orders/preview` | Validate cart & return preview + `confirmation_id` |
| `POST` | `/api/orders/place` | `{confirmation_id}` — atomic placement or next stage token |
| `POST` | `/api/checkout/preview` | `{conversation_id, delivery_address?: {address, city}}` — snapshot-bound preview storing confirmation token strictly server-side (supports order-specific address override without altering profile) |
| `POST` | `/api/checkout/confirm` | `{conversation_id, stage}` — explicit human confirmation using server-side encrypted token (`initial` → `budget_approval`/`high_value` → `PLACED`) |
| `POST` | `/api/checkout/cancel` | `{conversation_id}` — cancel pending server-side preview confirmation |
| `GET` | `/api/orders` | Paginated, status-filtered order history |
| `GET` | `/api/orders/{order_id}` | Full order detail, status history, `can_cancel` |
| `POST` | `/api/orders/{order_id}/cancel` | `{reason?}` (`PLACED` / `ACCEPTED` only; safe idempotent on `CANCELLED`) |

## 6. Real-Time Order Tracking SSE (`GET /api/orders/{order_id}/stream`)

- **Headers:** `Authorization: Bearer <token>`, optional `Last-Event-ID: <order_id>:<history_id>`
- **Error Responses:** `400` (query-string token), `401` (unauthenticated), `404` (missing/other user's order)
- **Lifecycle:** `PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED` (or `CANCELLED` from `PLACED`/`ACCEPTED`)
- **SSE Events:**
  - `order_snapshot` — Initial state + `history_count`
  - `order_status_changed` — Each new transition with stable `id: <order_id>:<history_id>`
  - `order_delivered` — Terminal delivery snapshot (`can_cancel: false`)
  - `order_cancelled` — Terminal cancellation snapshot (`can_cancel: false`)
  - `heartbeat` — Keep-alive event during idle polling
  - `stream_error` — Safe stream error payload
  - `stream_completed` — Final event before stream closes on terminal state

## 7. Common Machine-Readable Error Codes

- **Guardrails:** `DIET_VIOLATION`, `ALLERGEN_VIOLATION`, `INVALID_ALLERGEN`, `RESTAURANT_CLOSED`, `OUTSIDE_DELIVERY_CITY`, `DISH_NOT_FOUND`, `RESTAURANT_NOT_FOUND`
- **Cart / Budget:** `CART_RESTAURANT_CONFLICT`, `BUDGET_EXCEEDED`, `BUDGET_APPROVAL_REQUIRED`, `ADDITIONAL_CONFIRMATION_REQUIRED`
- **Confirmation / Orders:** `CONFIRMATION_EXPIRED`, `CONFIRMATION_MISSING`, `CONFIRMATION_INVALID`, `CONFIRMATION_STALE`, `CONFIRMATION_IN_PROGRESS`, `CONFIRMATION_UNCERTAIN`
- **Streaming:** `DUPLICATE_REQUEST`, `CONCURRENT_TURN_IN_PROGRESS`, `MCP_TIMEOUT`, `STREAM_ERROR`

## 8. Remote MCP Endpoint (`/mcp`)

- **Transport:** Official Streamable HTTP (`mcp==1.30.0`), Bearer JWT required on every request.
- **11 Tools:** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
