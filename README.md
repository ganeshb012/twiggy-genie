# Twiggy Genie

Twiggy Genie is an AI-powered food ordering platform that allows users to discover restaurants, explore menus, and order food through natural language conversations.

The application combines a commerce backend, an authenticated MCP server, and a conversational AI agent while enforcing dietary, allergen, budget, and order confirmation rules.

## Quick Access — Demo Accounts

> [!IMPORTANT]
> **Test Login Credentials**
>
> | Account | Email | Password |
> | --- | --- | --- |
> | Demo User 1 | `demouser1@gmail.com` | `Pass@123` |
> | Demo User 2 | `demouser2@gmail.com` | `Pass@123` |
>>
> You can also create your own account using the registration page and explore the application with your personal preferences and details.
> Use separate browser sessions to test shared group ordering. These accounts are provided for application demonstration and evaluation purposes.

## Key Features

- Conversational food ordering with restaurant discovery, personalized recommendations, and multi-turn conversations.
- Multilingual support for English, Hindi, Marathi, Hinglish, and mixed-language conversations.
- Dietary and allergen filtering with server-side validation.
- Interactive dish cards and real-time cart management.
- Budget validation with explicit approval for additional spending.
- Secure checkout and additional confirmation for orders above ₹2,000.
- Cash on delivery with cash or UPI payment at delivery.
- Live order tracking, cancellation, feedback, and reorder functionality.
- Voice input with editable transcription and speech playback.
- Shared group ordering through invitation links.
- Time-based food recommendations.
- Responsive desktop and mobile interface.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Frontend | React, TypeScript, Vite, Tailwind CSS |
| Backend | Python, FastAPI, Pydantic |
| Database | PostgreSQL (Neon), SQLAlchemy, Alembic |
| AI Agent | LangGraph, LangChain |
| Language Model | Google Gemini 3.5 Flash-Lite |
| MCP | Official Python MCP SDK, Streamable HTTP |
| Authentication | JWT, scrypt |
| Real-time communication | Server-Sent Events |
| Testing | pytest, Vitest, React Testing Library |

## System Architecture

Twiggy Genie consists of three main components:

1. Commerce API — manages users, restaurants, dishes, carts, orders, and business rules.
2. MCP Server — exposes authenticated commerce tools through the Model Context Protocol.
3. Genie Web Application — provides a conversational ordering interface powered by LangGraph and Gemini.

The AI agent uses MCP tools to perform commerce operations. Both the REST API and MCP server share backend services, ensuring that pricing, availability, dietary restrictions, and order confirmation are enforced independently of the language model.

For detailed architecture diagrams, database design, and technical trade-offs, refer to [ARCHITECTURE.md](ARCHITECTURE.md).

## Local Setup

### Prerequisites

- Python
- Node.js and npm
- PostgreSQL database
- Google Gemini API key
- Git

Docker is not required.

### 1. Clone and Install Dependencies

```powershell
git clone https://github.com/ganeshb012/twiggy-genie.git
cd twiggy-genie
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
Copy-Item .env.example .env
```

### 2. Configure Environment Variables

Configure the required values using [.env.example](.env.example).

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection string |
| `JWT_SECRET_KEY` | JWT signing secret |
| `CONFIRMATION_ENCRYPTION_KEY` | Confirmation encryption key |
| `LLM_PROVIDER` | gemini |
| `LLM_MODEL` | gemini-3.5-flash-lite |
| `LLM_API_KEY` | Gemini API key |
| `MCP_SERVER_URL` | http://127.0.0.1:8000/mcp |

Generate separate signing and encryption keys:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Keep actual credentials and secrets outside the Git repository.

### 3. Database Setup

Obtain the official dataset and place it in `twiggy_genie_v1/`. The dataset contains 120 restaurants and 3,000 dishes.

For a new development database:

```powershell
cd backend
alembic upgrade head
cd ..
python scripts/seed_db.py
```

Database seeding preserves the original restaurant and dish identifiers and is idempotent. The original dataset is excluded from Git pending redistribution permission.

### 4. Start the Backend

```powershell
uvicorn backend.app.main:app --reload --port 8000
```

Backend API: http://127.0.0.1:8000

API Documentation: http://127.0.0.1:8000/docs

### 5. Start the Frontend

Open a separate terminal:

```powershell
cd frontend
npm install
npm run dev
```

Configure `VITE_API_BASE_URL` using the frontend environment example or use the local development proxy.

Open http://localhost:5173 to access the application.

## Commerce API

| Operation | Endpoint |
| --- | --- |
| Health check | `GET /api/health` |
| Registration | `POST /api/auth/register` |
| Login | `POST /api/auth/login` |
| Evaluation token | `POST /api/eval/token` |
| User profile | `GET /api/profile`, `PATCH /api/profile` |
| Restaurant discovery | `GET /api/restaurants` |
| Restaurant details | `GET /api/restaurants/{restaurant_id}` |
| Restaurant menu | `GET /api/restaurants/{restaurant_id}/menu` |
| View cart | `GET /api/cart` |
| Add item | `POST /api/cart/items` |
| Update or remove item | `PATCH /api/cart/items/{dish_id}`, `DELETE /api/cart/items/{dish_id}` |
| Clear cart | `DELETE /api/cart` |
| Budget approval | `POST /api/cart/budget-approval` |
| Order preview | `POST /api/orders/preview` |
| Place order | `POST /api/orders/place` |
| Order history | `GET /api/orders` |
| Order details | `GET /api/orders/{order_id}` |
| Cancel order | `POST /api/orders/{order_id}/cancel` |
| Streaming conversation | `POST /api/chat/stream` |
| Live order tracking | `GET /api/orders/{order_id}/stream` |

Additional APIs support conversation management, checkout, feedback, voice ordering, and shared group orders.

## MCP Server

The MCP server uses Streamable HTTP at `/mcp` with Bearer JWT authentication.

### Mandatory Tools

| Tool | Purpose |
| --- | --- |
| `search_restaurants` | Discover suitable restaurants |
| `get_menu` | Retrieve filtered restaurant menus |
| `add_to_cart` | Validate and add a dish |
| `view_cart` | Retrieve the current cart |
| `preview_order` | Generate an order preview |
| `place_order` | Place an explicitly confirmed order |
| `track_order` | Retrieve order status |
| `cancel_order` | Cancel an eligible order |

Additional tools: `update_cart_item`, `remove_from_cart`, and `clear_cart`.

### Connecting to MCP Inspector

Generate an isolated evaluation token:

```powershell
$tok = (Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType "application/json" -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}').token
```

Launch MCP Inspector:

```powershell
npx @modelcontextprotocol/inspector
```

Connection settings:

- Transport: Streamable HTTP
- URL: http://127.0.0.1:8000/mcp
- Authorization: Bearer token generated above

## Evaluation Results

| Metric | Result |
| --- | ---: |
| Official intents evaluated | 40/40 |
| Final composite passing results | 40/40 |
| Final composite pass rate | 100% |
| Backend regression tests | 187/187 passed |
| Frontend tests | 68/68 passed |
| Mandatory MCP tools | 8/8 verified |
| Average MCP calls (final composite) | 2.80 |
| Average latency (before final targeted retest) | 22.12 seconds |
| Measured tokens (29 of 40 intents) | 476,194 |
| Estimated API cost (29 of 40 intents) | $0.152675 |

The evaluation was conducted against the actual FastAPI, Gemini, MCP, and PostgreSQL integration.

The final composite result combines successful evaluation runs and targeted retests following reliability fixes. It does not represent a single uninterrupted 40/40 run.

Intent #5 has a documented catalogue limitation. The high-value confirmation requirement is verified separately through regression and integration testing.

Detailed reports and individual results:

- [Evaluation Report](docs/EVALUATION_REPORT.md)
- [JSON Results](evals/results/evaluation_results.json)
- [CSV Results](evals/results/evaluation_results.csv)
- [Evaluation Instructions](evals/README.md)

Resume the evaluation using:

```powershell
.\.venv\Scripts\python.exe evals/run_evaluation.py --resume --delay 12
```

Follow the evaluation instructions before starting a fresh run to avoid overwriting existing results.

## Running Tests

Backend:

```powershell
cd backend
..\.venv\Scripts\pytest.exe
```

Frontend:

```powershell
cd frontend
npm test
npx tsc --noEmit
npm run build
```

The test suite covers authentication, catalogue filtering, dietary and allergen restrictions, cart validation, order confirmation, MCP tools, conversation management, streaming, and frontend functionality.

## Design Notes

Order tracking and payments are simulated. Food photographs are representative, and voice playback depends on available browser voices. AI response times depend on Gemini API availability.

Catalogue-based allergen validation does not guarantee the absence of real-world kitchen cross-contact.

## Documentation

- [System Architecture](ARCHITECTURE.md)
- [AI Usage Log](AI_USAGE_LOG.md)
- [Evaluation Report](docs/EVALUATION_REPORT.md)
- [Frontend API Contract](docs/FRONTEND_API_CONTRACT.md)
- [Dataset Analysis](docs/DATASET_ANALYSIS.md)
- [Image Assets and Provenance](docs/IMAGE_ASSETS.md)

## Developer

Ganesh Ravindra Badgujar

GitHub: [ganeshb012](https://github.com/ganeshb012)