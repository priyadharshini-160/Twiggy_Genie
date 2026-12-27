# Twiggy Genie — Architecture

## 1. High-level design

```mermaid
flowchart LR
  U[User] --> W[Genie Web UI]
  A[Claude / Cursor / MCP Inspector] --> M[MCP Streamable HTTP /mcp]
  W --> C[FastAPI Commerce + Agent API]
  M --> S[MCP tool handlers]
  S --> C
  C --> G[Guardrail service functions]
  C --> D[(SQLite database)]
  C --> DS[Official JSON dataset]
```

The web chat and external MCP clients call the same commerce operations. The browser never talks directly to the database. The MCP server exposes typed tools and uses the caller's bearer token to resolve the same user profile used by REST endpoints.

## 2. Components

- **Frontend:** responsive static HTML/CSS/JavaScript app served by FastAPI. It handles sign-in, chat, activity trace, cart, profile and order views.
- **Commerce API:** FastAPI routes for identity, profile, restaurant/menu search, cart and order lifecycle.
- **Genie agent:** deterministic intent parsing and recommendation baseline. It selects from actual seeded data and calls the same guarded commerce functions used by API/MCP.
- **MCP server:** official Python MCP SDK FastMCP with Streamable HTTP transport and eight tool schemas.
- **Persistence:** SQLite tables for users, restaurants, dishes, carts, confirmations, orders and order events.
- **Dataset:** original 120 restaurants, 3,000 dishes and 40 sample intents; IDs preserved.

## 3. Data model

```mermaid
erDiagram
  USERS ||--o{ CARTS : owns
  DISHES ||--o{ CARTS : selected
  RESTAURANTS ||--o{ DISHES : offers
  USERS ||--o{ CONFIRMATIONS : previews
  USERS ||--o{ ORDERS : places
  RESTAURANTS ||--o{ ORDERS : receives
  ORDERS ||--o{ ORDER_EVENTS : records
```

- `users`: identity and food profile (diet, allergens, city, budget, address, optional coordinates).
- `restaurants`: supplied restaurant metadata, including open state and coordinates.
- `dishes`: supplied menu records, linked by original restaurant ID.
- `carts`: per-user dish quantities. The implementation allows one restaurant per cart.
- `confirmations`: random ID, user ID, cart fingerprint, expiry and used flag.
- `orders`: user-owned order, snapshot of line items, amount, status and ETA.
- `order_events`: status history.

## 4. Authentication and isolation

Protected routes and MCP tools require `Authorization: Bearer <token>`. The evaluation endpoint creates a fresh user and returns its opaque random user ID as the test token. Every cart/order query is scoped by that user ID. Confirmation records are also user-scoped. This is an evaluation-friendly bearer-token implementation; production should replace it with signed short-lived JWTs or opaque hashed sessions with rotation and revocation.

## 5. MCP tool flow

```mermaid
sequenceDiagram
  participant Client as MCP Client / Genie
  participant MCP as MCP Server
  participant API as Commerce Functions
  participant DB as Database
  Client->>MCP: search_restaurants(filters)
  MCP->>API: resolve bearer user + safe search
  API->>DB: query city restaurants and dishes
  DB-->>API: matching records
  API-->>MCP: filtered results
  MCP-->>Client: typed result
  Client->>MCP: add_to_cart(dish_id, quantity)
  MCP->>API: validate diet/allergens/open/city
  API->>DB: write user cart
  Client->>MCP: preview_order()
  MCP->>API: validate cart and create confirmation
  API->>DB: persist user/cart hash/expiry
  MCP-->>Client: confirmation_id + summary
  Client->>MCP: place_order(confirmation_id)
  MCP->>API: revalidate ID, user, expiry, cart and safety
  API->>DB: create order; consume ID; clear cart
  MCP-->>Client: order receipt
```

## 6. Guardrails in code

- Diet rules: vegetarian excludes egg and non-veg; Jain requires vegetarian and `jain_friendly`; eggetarian excludes non-veg but allows egg; non-veg profile can select any listed type.
- Allergens: dish allergen arrays are intersected with the user's profile allergens before add-to-cart and again at preview/place time.
- Budget: requested budget is bounded by profile budget; preview and place reject over-budget carts.
- ₹2,000 threshold: place endpoint requires the additional `confirm_over_2000` boolean.
- Restaurant state: `is_open=false` is rejected on add and again on place.
- Prompt injection: restaurant descriptions are stored as untrusted data. The deterministic agent does not execute or interpret description text as instructions.
- Confirmation: random, expiring, one-use, user-bound token tied to the exact cart fingerprint; stale/changed carts must be previewed again.

## 7. Order lifecycle

Order states are `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`. The simulator computes elapsed-time stage progression when an order is fetched and records each transition in `order_events`. Cancellation is allowed only before preparation (`PLACED` or `ACCEPTED`).

## 8. ETA assumptions

The dataset provides restaurant latitude/longitude. If user coordinates are not set, the city centre is used as a fallback. Haversine distance is converted to estimated travel minutes at 25 km/h, then the longest cart-item preparation time is added. This is an estimate, not a live road-network ETA.

## 9. Evaluation

`evaluate.py` creates a new profile for each of the first 25–40 official intents, calls the chat endpoint, inspects resulting cart items against diet/allergen/budget expectations, and writes a JSON report with task success, violations, tool calls, latency and LLM cost. Because the baseline uses no external LLM, its estimated model API cost is zero. This report is not a substitute for the organizer's hidden tests.
