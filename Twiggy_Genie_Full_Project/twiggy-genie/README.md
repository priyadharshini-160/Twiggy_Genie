# Twiggy Genie — AI Food Ordering over MCP

Twiggy Genie is a food-commerce backend, remote Model Context Protocol (MCP) server, and conversational web app. It is seeded from the official India AI Open Twiggy Genie v1 dataset supplied with this repository.

> **Implementation note:** This repository includes a deterministic rule-based Genie agent so the core demo and safety checks run without an LLM key. It is intentionally transparent and has no external AI cost. The chat agent is a functional baseline, not a claim of general-purpose LLM reasoning. You can add an LLM adapter later while keeping the commerce guardrails authoritative in the backend.

## Dataset

`dataset/` contains the original six supplied files: 120 restaurants, 3,000 dishes, 40 sample intents, CSV exports, and the dataset README. Original IDs are preserved (R001–R120 and D0001–D3000). Some restaurant descriptions intentionally contain prompt-injection text; descriptions are treated as untrusted display data and are never executed as instructions.

## Features

- FastAPI commerce API with users, profile, restaurants, menus, carts, confirmations, orders and tracking.
- `/api/eval/token` creates a fresh evaluation user and returns a bearer token using the exact brief's profile contract.
- Eight MCP tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- Streamable HTTP MCP app mounted at `/mcp` (requires the MCP SDK in `requirements.txt`).
- Diet and allergen enforcement in commerce code, not only in agent instructions.
- User-owned carts/orders, closed-restaurant checks, budget enforcement, one-restaurant cart, expiring one-use confirmation IDs bound to user and cart fingerprint.
- Additional confirmation flag for orders above ₹2,000.
- Genie chat UI, live cart preview, visible tool trace, order list, profile UI.
- Order status simulator advances through PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED based on elapsed time and ETA.

## Requirements

- Python 3.10+
- pip

## Run locally (Windows PowerShell)

```powershell
cd twiggy-genie
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r backend\requirements.txt
py -m uvicorn backend.app:app --reload --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. The first startup creates `twiggy.db` and imports the supplied JSON dataset. The app uses SQLite by default; set `DATABASE_PATH` to use another local SQLite path. Do not commit real user data or secrets.

### Test token

```powershell
$body = @{ diet = "veg"; allergens = @("peanut"); city = "Bengaluru"; budget = 500 } | ConvertTo-Json
$result = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType "application/json" -Body $body
$token = $result.token
$headers = @{ Authorization = "Bearer $token" }
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/me -Headers $headers
```

Every call to `/api/eval/token` creates a new user. The returned token is the user ID bearer credential for this evaluation build. In production, replace this with signed, expiring access tokens and refresh-token rotation.

## API overview

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/eval/token` | Create evaluation user/token |
| POST | `/api/auth/register` | Register |
| POST | `/api/auth/login` | Login |
| GET | `/api/me` | Current profile |
| PUT | `/api/me/profile` | Update preferences |
| GET | `/api/restaurants` | Search with filters |
| GET | `/api/restaurants/{id}/menu` | Menu |
| POST | `/api/cart/items` | Add dish and quantity |
| GET | `/api/cart` | View cart |
| DELETE | `/api/cart` | Clear cart |
| POST | `/api/orders/preview` | Create 10-minute confirmation |
| POST | `/api/orders/place` | Place using confirmation ID |
| GET | `/api/orders` | User order history |
| GET | `/api/orders/{id}` | Track owned order |
| POST | `/api/orders/{id}/cancel` | Cancel while PLACED/ACCEPTED |
| POST | `/api/agent/chat` | Genie conversational baseline |
| GET | `/api/health` | Health check |

All commerce endpoints except health, registration, login and eval-token require `Authorization: Bearer <token>`.

## MCP client setup

Install dependencies and run the API as above. MCP is mounted at `http://127.0.0.1:8000/mcp` (use the trailing slash if your MCP client normalizes mounted ASGI paths). Supply the evaluation token as an HTTP Authorization header:

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://127.0.0.1:8000/mcp/",
      "headers": {
        "Authorization": "Bearer YOUR_TEST_TOKEN"
      }
    }
  }
}
```

Use an MCP client that supports remote Streamable HTTP transports and custom headers. For a deployed service, use HTTPS. The MCP SDK is an optional import at runtime; if it is unavailable, the REST API still starts but `/mcp` returns 503 until `mcp[cli]` is installed.

## Confirmation safety

1. `preview_order` validates the current cart, profile budget, diet, allergens, restaurant state and creates a random confirmation ID.
2. The ID is stored with the authenticated user, a SHA-256 fingerprint of the cart and a 10-minute expiry.
3. `place_order` requires that ID, verifies ownership, expiry, one-time use and unchanged cart, then repeats safety checks before inserting the order.
4. Orders over ₹2,000 additionally require `confirm_over_2000=true`.
5. A changed cart requires a new preview. An ID cannot be reused.

The ID lives in backend persistence rather than only in an AI prompt, so an external MCP client cannot bypass the confirmation contract by changing its wording.

## ETA and order simulator

ETA uses the supplied restaurant coordinates and a city-centre fallback for a profile without delivery coordinates. Travel time is estimated at 25 km/h; the maximum preparation time of cart items is added. This is a deterministic estimate, not a live maps/traffic ETA. The simulator advances order stages over the estimated delivery interval when order history or tracking is read.

## Evaluation (M6)

Run the server in one terminal. In another:

```powershell
py evaluate.py --base-url http://127.0.0.1:8000 --count 25
```

The script runs the first 25 official sample intents using fresh evaluation profiles and writes `eval-results.json`. It reports task success, constraint violations, average tool calls, latency and estimated LLM cost. The rule-based baseline makes no external LLM calls, so estimated AI API cost is ₹0 / $0. The included local baseline run completed 25/25 checks (100% in this harness), with 0 detected diet/allergen/budget violations, 2.24 average traced operations, and 122.07 ms average local latency. These are results of this project's own limited checker, not an official score or proof of hidden-test success. Inspect `eval-results.json`, re-run after changes, and report the limitations honestly.

## Deployment

For a quick single-service deployment, use a Python ASGI host such as Render:

- Build command: `pip install -r backend/requirements.txt`
- Start command: `uvicorn backend.app:app --host 0.0.0.0 --port $PORT`
- Set `DATABASE_PATH` to a persistent disk path, e.g. `/var/data/twiggy.db`.
- Attach a persistent disk; ephemeral filesystem storage can be lost on redeploy.
- Use HTTPS and a real token/auth implementation before public production use.

The static frontend is served by FastAPI from the same service, so no separate frontend deployment is needed.

## Project structure

```text
twiggy-genie/
├── backend/app.py
├── backend/requirements.txt
├── frontend/index.html
├── frontend/styles.css
├── frontend/app.js
├── dataset/                 # original supplied dataset files
├── evaluate.py
├── README.md
└── ARCHITECTURE.md
```

## Known limitations to state honestly

- The Genie chat logic is deterministic and rule-based; it is not an LLM-powered planner yet. The shared MCP tools are available to external tool-calling assistants.
- The order simulator advances on reads rather than running a background worker.
- Distance ETA uses a straight-line estimate and city-centre fallback, not geocoding or real road routing.
- Evaluation output is a baseline harness and should be reviewed against each expected intent before reporting a final score.
- For real production deployment, add stronger signed/expiring authentication, rate limiting, HTTPS, database migrations, structured audit logs and a managed database.

## Automated contract tests

```powershell
py -m unittest discover -s tests -v
```

The included tests cover evaluation-token creation, diet and allergen rejection, closed-restaurant rejection, confirmation ID single-use, and cross-user confirmation isolation. The current local run passed all 6 tests.
