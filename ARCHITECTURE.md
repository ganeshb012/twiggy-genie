# System Architecture — Twiggy Genie

## 1. System Overview

Twiggy Genie is an AI-powered food ordering platform designed around three main components: a commerce backend, a remote MCP server, and a conversational AI web application.

I chose a modular monolith architecture to keep deployment and maintenance simple while maintaining clear separation between authentication, commerce services, AI reasoning, guardrails, and database operations.

The language model is responsible for understanding user requests and selecting appropriate tools. Important operations such as pricing, dietary validation, budget approval, and order placement are controlled by the backend rather than relying entirely on the language model.

## 2. High-Level Architecture

```mermaid
flowchart TD
    U["Customer"] --> F["React + TypeScript Web Application"]

    E["External MCP Client"] --> M

    F <-->|"REST API / SSE"| API

    subgraph Backend["FastAPI Backend"]
        API["API Routes and JWT Authentication"]
        AG["LangGraph Conversational Agent"]
        MC["Authenticated MCP Client"]
        M["MCP Server /mcp"]
        G["Deterministic Guardrails"]
        S["Commerce Services"]
        SIM["Order Lifecycle Simulator"]

        API --> AG
        API --> S
        AG --> MC
        MC <-->|"Streamable HTTP + Bearer JWT"| M
        M --> S
        S <--> G
        SIM --> S
    end

    AG <-->|"AI Reasoning"| LLM["Google Gemini API"]
    API <-->|"Speech Processing"| LLM
    S <-->|"SQLAlchemy"| DB[("Neon PostgreSQL")]
    AG <-->|"Conversation Persistence"| DB
```

The frontend communicates with the FastAPI application through authenticated REST APIs and Server-Sent Events. The conversational agent performs commerce operations by connecting to the MCP server through an authenticated MCP client.

Both the REST API and MCP server reuse the same commerce services and guardrail logic. This avoids maintaining separate business rules for different interfaces.

## 3. Component Responsibilities

| Component | Responsibility |
|---|---|
| `frontend/` | Chat interface, discovery cards, cart, checkout, voice ordering, and order history |
| `backend/app/api/` | REST endpoints, authentication enforcement, and SSE communication |
| `backend/app/auth/` | Password hashing, JWT generation, and authentication |
| `backend/app/agents/` | LangGraph execution, intent understanding, memory, and confirmation handling |
| `backend/app/mcp/` | Authenticated MCP server, tool definitions, and typed output schemas |
| `backend/app/guardrails/` | Dietary, allergen, availability, and untrusted-data validation |
| `backend/app/services/` | Restaurant discovery, cart management, checkout, orders, and group ordering |
| `backend/app/models/` | SQLAlchemy database models |
| `backend/app/schemas/` | Pydantic request and response validation |
| `backend/app/simulator/` | Database-backed order lifecycle simulation |
| `backend/app/database/` | Database connections and session management |
| `backend/alembic/` | Version-controlled database schema migrations |
| `evals/` | Reproducible end-to-end evaluation runner |

## 4. Database Design

PostgreSQL is used as the main database because the application requires relational integrity, transactional order placement, user isolation, and persistent conversation history.

The current documented schema consists of 17 application tables, excluding Alembic's internal migration version table.

### Database Entities

| Table | Purpose |
|---|---|
| `users` | User identity, password hashes, account status, and evaluation identity |
| `user_profiles` | Delivery details, dietary preferences, allergens, and budget |
| `restaurants` | Original restaurant catalogue |
| `dishes` | Menu items, prices, ingredients metadata, and dietary information |
| `carts` | Active shopping carts and cart versions |
| `cart_items` | Selected dishes and quantities |
| `orders` | Confirmed orders, totals, payment method, and delivery details |
| `order_items` | Historical snapshots of ordered dishes and prices |
| `order_confirmations` | Single-use confirmation token records |
| `order_status_history` | Timestamped order lifecycle transitions |
| `conversations` | User-owned conversation threads |
| `messages` | Conversation messages, tool results, and structured memory |
| `pending_agent_confirmations` | Durable, encrypted pending order confirmation state |
| `order_feedback` | Customer ratings for delivered orders |
| `group_orders` | Shared group ordering sessions |
| `group_order_members` | Group membership and participant ownership |
| `group_order_items` | Individual members' contributions to the shared cart |

### Entity Relationship Diagram

The following diagram represents the main logical relationships.

```mermaid
erDiagram
    USERS ||--|| USER_PROFILES : has
    USERS ||--o{ CARTS : owns
    USERS ||--o{ ORDERS : places
    USERS ||--o{ CONVERSATIONS : creates
    USERS ||--o{ GROUP_ORDER_MEMBERS : joins

    RESTAURANTS ||--o{ DISHES : offers
    RESTAURANTS ||--o{ CARTS : serves
    RESTAURANTS ||--o{ ORDERS : receives
    RESTAURANTS ||--o{ GROUP_ORDERS : serves

    CARTS ||--o{ CART_ITEMS : contains
    CARTS ||--o{ ORDER_CONFIRMATIONS : validates
    DISHES ||--o{ CART_ITEMS : selected

    ORDERS ||--o{ ORDER_ITEMS : contains
    ORDERS ||--o{ ORDER_STATUS_HISTORY : records
    ORDERS ||--o| ORDER_FEEDBACK : receives

    CONVERSATIONS ||--o{ MESSAGES : contains
    CONVERSATIONS ||--o| PENDING_AGENT_CONFIRMATIONS : maintains

    GROUP_ORDERS ||--o{ GROUP_ORDER_MEMBERS : includes
    GROUP_ORDERS ||--o{ GROUP_ORDER_ITEMS : contains
    GROUP_ORDER_MEMBERS ||--o{ GROUP_ORDER_ITEMS : contributes
    DISHES ||--o{ GROUP_ORDER_ITEMS : selected
```

### Database Design Decisions

- The original restaurant and dish identifiers are preserved during seeding.
- Monetary values use decimal arithmetic instead of binary floating-point calculations.
- Foreign keys, unique constraints, and transaction boundaries maintain data consistency.
- Order items retain historical names and prices independently of future catalogue updates.
- Only one active personal cart is permitted per user.
- Cart versions are used to invalidate outdated checkout confirmations.
- PostgreSQL JSONB supports structured allergen information and conversation metadata.

Database changes are managed through Alembic. The existing Neon database has been migrated to revision `0008_group_orders`.

## 5. AI Agent and MCP Architecture

The conversational agent uses LangGraph with a bounded tool-calling workflow and Google Gemini (`gemini-3.5-flash-lite`).

Rather than providing unrestricted database access to the language model, the application exposes specific commerce capabilities through the MCP server.

### Agent Workflow

```mermaid
flowchart TD
    A["User Message"] --> B["Load Conversation and Constraints"]
    B --> C{"Pending Approval?"}

    C -->|Yes| D["Deterministic Approval Handling"]
    C -->|No| E["Gemini Intent and Tool Selection"]

    E --> F{"Tool Required?"}
    F -->|Yes| G["Validate Tool Arguments"]
    G --> H["Authenticated MCP Tool"]
    H --> I["Verified Tool Result"]
    I --> E

    F -->|No| J["Generate Grounded Response"]
    E -->|"Iteration Limit or Incomplete Response"| K["Finalization and Grounded Fallback"]
    
    D --> L["Persist State and Stream Response"]
    J --> L
    K --> L
```

The agent supports persistent preferences, contextual follow-up questions, quantity changes, budget constraints, and multilingual requests.

It uses bounded execution, request timeouts, response finalization, and grounded fallback handling to reduce incomplete or unsupported responses.

The `place_order` tool is deliberately excluded from direct LLM tool selection. Order placement is executed through a deterministic server-side confirmation gate after explicit user approval.

### MCP Tools

| Tool | Responsibility |
|---|---|
| `search_restaurants` | Discover restaurants matching user requirements |
| `get_menu` | Retrieve compatible menu items |
| `add_to_cart` | Validate and add a dish |
| `view_cart` | Retrieve the current cart |
| `preview_order` | Generate an authoritative order preview |
| `place_order` | Place an explicitly confirmed order |
| `track_order` | Retrieve order status and history |
| `cancel_order` | Cancel an eligible order |
| `update_cart_item` | Modify item quantity |
| `remove_from_cart` | Remove an item |
| `clear_cart` | Clear the active cart |

The MCP server uses Streamable HTTP at `/mcp`, with per-request Bearer JWT authentication and typed Pydantic tool schemas.

## 6. Guardrail Architecture

Safety rules are implemented independently of the AI model and are enforced by shared backend services.

| Guardrail | Implementation |
|---|---|
| Dietary restrictions | Validate dishes against the user's effective dietary preference |
| Allergen exclusions | Normalize supported allergen names and enforce excluded allergens |
| Missing metadata | Reject dishes when required safety metadata is missing or invalid |
| Restaurant availability | Reject orders from closed or unavailable restaurants |
| Delivery city | Validate restaurant deliverability against the selected city |
| Budget limits | Calculate cart totals on the server and require explicit approval for additional spending |
| High-value orders | Require additional confirmation above ₹2,000 |
| Prompt injection | Treat catalogue text as untrusted and expose allowlisted content to the agent |
| Duplicate orders | Validate single-use confirmation tokens and cart versions |

The catalogue search applies combined filters to the same dish rather than matching unrelated dishes across a restaurant's menu.

User-specified dietary restrictions cannot silently weaken the restrictions stored in the profile. Allergen exclusions are combined conservatively.

An approved budget increase applies only to the current ordering context. It does not automatically modify the user's saved default budget.

## 7. Cart and Order Confirmation

The cart service maintains authoritative prices, quantities, restaurant ownership, and calculated totals.

Whenever the cart changes, its version is updated. Existing order confirmations are invalidated if their associated cart or pricing snapshot becomes outdated.

### Checkout Workflow

```mermaid
flowchart TD
    A["Build Cart"] --> B["Validate Cart"]
    B --> C{"Additional Budget Approval?"}
    C -->|Required| D["Request Explicit Approval"]
    D -->|Approved| E["Review Order"]
    C -->|Not Required| E
    
    E --> F["Confirm Delivery Address"]
    F --> G["Select Payment Method"]
    G --> H["Final Order Preview"]
    H --> I["Explicit Order Confirmation"]
    I --> J{"Total Above INR 2000?"}
    J -->|Yes| K["Additional Confirmation"]
    K -->|Approved| L["Atomic Order Placement"]
    J -->|No| L
    L --> M["Live Order Tracking"]
```

The backend validates applicable approvals and confirmation stages before creating an order. Rejected or stale confirmations do not result in order placement.

### Secure Confirmation Design

- Confirmation tokens are generated securely and stored in hashed form.
- Pending conversational confirmation tokens are encrypted at rest using Fernet.
- Confirmations are bound to the authenticated user, cart version, prices, delivery address, payment method, and applicable constraints.
- Confirmation records have expiration and replay protection.
- Database transactions and consistent lock ordering help prevent conflicting purchases.
- Uncertain order-placement attempts are not automatically retried.

External MCP clients must obtain actual human consent before submitting each required confirmation stage.

## 8. Order Lifecycle and Tracking

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED

    PLACED --> CANCELLED
    ACCEPTED --> CANCELLED

    DELIVERED --> [*]
    CANCELLED --> [*]
```

The order simulator uses persisted database timestamps to advance orders through the delivery lifecycle. This allows order state to survive backend restarts.

Cancellation is permitted while an order is placed or accepted. Orders that have entered preparation or delivery cannot be cancelled through the normal cancellation flow.

The frontend receives status changes through authenticated Server-Sent Events and displays the corresponding timeline.

Delivery ETA is calculated using the maximum preparation time for selected dishes plus estimated travel time. Travel time uses Haversine distance, a configurable road-distance factor, and a configurable delivery speed.

## 9. Additional Application Features

### Voice and Multilingual Ordering

The frontend records voice input and sends audio to the authenticated transcription endpoint. Gemini converts speech into text, which remains editable before the user submits the message.

Responses can be prepared for pronunciation-aware speech playback through the browser's speech synthesis API. The backend does not persist raw recorded audio.

### Shared Group Ordering

Group ordering maintains separate collaborative carts and personal carts.

Participants join through expiring invitation links. Each participant controls their own contributions, while the host manages the final checkout.

The group applies the strictest dietary restrictions and combined allergen exclusions across its members without exposing individual private preferences.

### Personalized Recommendations

The agent uses conversation history and previous orders to support contextual recommendations and reorder requests.

Time-based recommendations use the Asia/Kolkata timezone. Explicit user requests take priority over default meal-time suggestions.

### Payment and Post-Delivery

The checkout supports simulated cash-on-delivery orders, with payment by cash or UPI at delivery.

Delivered orders support customer feedback and reorder functionality. Reorders are revalidated against current prices, availability, and applicable guardrails.

## 10. Real-Time Communication

Server-Sent Events are used for two types of communication:

- AI conversation streaming, including text responses, tool activity, catalogue results, cart updates, and confirmation requests.
- Live order tracking, including order snapshots, status changes, and terminal events.

The frontend uses authenticated fetch-based SSE clients rather than exposing authentication tokens in query strings.

Order tracking supports reconnection using `Last-Event-ID`. Conversation requests use request identifiers and per-conversation coordination to reduce duplicate submissions.

## 11. Security

The security model is based on enforcing important restrictions at the server rather than trusting client input or AI-generated text.

- Passwords are stored using salted scrypt hashes.
- JWT authentication protects user-specific operations.
- User identity is derived from verified authentication tokens.
- Pydantic schemas reject unexpected request fields where configured.
- Database queries enforce ownership for private resources.
- MCP requests are authenticated independently using Bearer tokens.
- Confirmation tokens and credentials are excluded from model prompts and user-facing tool traces.
- Catalogue descriptions are treated as untrusted data.
- Secrets are stored in environment variables rather than Git.
- Evaluation tokens create isolated evaluation identities.

Allergen validation is based on the supplied catalogue metadata and does not guarantee the absence of real-world kitchen cross-contact.

## 12. Deployment Architecture

The target production architecture uses Vercel for the frontend, Render for the backend and MCP server, and Neon for persistent database storage.

```mermaid
flowchart TD
    U["Users and Evaluators"] --> V["Vercel Frontend"]
    V <-->|"HTTPS REST API / SSE"| R["Render FastAPI and MCP Server"]
    X["External MCP Clients"] <-->|"Streamable HTTP"| R
    R <-->|"PostgreSQL"| N[("Neon Database")]
    R <-->|"Gemini API"| G["Google Gemini"]
```

The backend hosts the commerce API, conversational agent, MCP server, and order simulator within the same application service.

Sensitive environment variables are configured exclusively on the backend. Production frontend configuration contains the public backend API URL.

Persistent state is stored in PostgreSQL. The current design uses in-process coordination for active conversation requests, so a single application worker is the intended initial deployment configuration.

Verified public deployment URLs are maintained in the README.

## 13. Technical Trade-Offs

| Decision | Reason | Trade-off |
|---|---|---|
| Modular monolith | Simplifies integration, development, and deployment | Less independent scaling than microservices |
| PostgreSQL | Supports transactional orders and relational integrity | Requires database connectivity |
| SQLite for automated testing | Enables lightweight isolated tests without Docker | Does not fully reproduce PostgreSQL concurrency behaviour |
| LangGraph | Provides structured agent workflows and bounded execution | Adds orchestration complexity |
| MCP-based commerce access | Separates AI reasoning from business operations | Introduces tool-call communication overhead |
| Deterministic guardrails | Prevents reliance on unpredictable model output for safety | Requires explicit business rules |
| SSE | Suitable for unidirectional response and status streaming | Not designed for bidirectional real-time communication |
| Database-backed simulator | Supports persistent, reproducible order lifecycle demonstrations | Does not represent actual delivery logistics |
| Single application worker | Simplifies active-turn coordination | Limits horizontal scaling without additional distributed coordination |
| Catalogue-based ETA | Provides reproducible delivery estimates | Does not account for live traffic or road conditions |

## 14. Evaluation and Reliability

The application includes backend regression tests, frontend component tests, and a reusable end-to-end evaluation runner.

Evaluation requests use the actual Gemini, FastAPI, MCP, and PostgreSQL integration. Results, measurement coverage, retesting history, and known dataset limitations are documented separately.

Refer to [EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md) for the complete evaluation methodology and recorded results.