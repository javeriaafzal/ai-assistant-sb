# Small Business AI Assistant
**Solution Requirements Document | Phase 2 — Transactional customer agent | v1.0**

## 1. Objective and scope

Extend the existing Phase 1 platform, rather than create a new application. A customer should be able to discover a product, check stock, customize it, build a cart, select pickup, review an exact total, explicitly confirm a simulated purchase and view the resulting order. The same widget and agent must serve both reference businesses.

**Precondition:** Inspect the repository, review Phase 1 requirements and acceptance evidence, and run regression tests. Resolve critical failures before enabling transactions. If Docker access is blocked by Codex permissions, request appropriate approval or provide the developer with exact manual commands. Do not claim blocked tests passed.

**In scope:** stock counts, configured product options, session-scoped carts, deterministic pricing, pickup capacity, checkout quotes, explicit confirmation, simulated orders, current-session order history/status, audit trails, configuration and automated tests.

**Out of scope:** real payments/Stripe, payment card collection, delivery, refunds, account recovery, cross-device order access, owner portal, business-facing agent, scheduled workers, external commerce integrations, public deployment and subscription billing.

**Design assumptions:** fictional data only; CAD; pickup only; one cart per tenant/session; no stock or pickup reservation before confirmation; a 10-minute checkout quote validity period; demo tax/fee amounts explicitly configured (zero by default, not a real tax calculation); orders are labelled simulated. Stock and pickup capacity are consumed at confirmation. No real fulfillment or customer contact. These choices may be revised with owner approval.

Retain Phase 1 stack: Python, FastAPI, LangGraph, OpenAI/mock provider, React, TypeScript, Vite, Tailwind, PostgreSQL/pgvector, SQLAlchemy, Alembic, Pydantic, Docker Compose, Pytest and Playwright. No new infrastructure is required.

<!-- PAGE -->
## 2. System architecture

Reuse the modular monolith. Add commerce services behind the existing tool authorization boundary. The final confirmation is a direct API action from the widget, not an LLM tool. Both demo websites use the same widget.

```mermaid
flowchart TD
    A[Demo bakery] --> W[Reusable iframe widget]
    B[Second demo business] --> W
    W --> API[FastAPI: tenant and session validation]
    API --> G[LangGraph customer agent]
    G <--> LLM[OpenAI or mock provider]
    G --> P[Tool authorization and validation]
    P --> R[Existing catalogue and RAG services]
    P --> C[New inventory, cart, pricing and pickup services]
    P --> Q[Prepare checkout and read own orders]
    API -->|Explicit confirmation from widget| O[Order confirmation service]
    O --> C
    O --> Q
    R --> DB[(PostgreSQL + pgvector)]
    C --> DB
    Q --> DB
    O -->|Atomic transaction| DB
```

**Authority boundaries:** The agent may read stock, modify the current cart in response to a customer request, suggest pickup and prepare a quote. The customer clicks a clearly labelled confirmation button. The backend verifies the quote, session, cart version, stock, capacity and prices before committing the order. The LLM cannot directly place an order or change inventory, prices or pickup capacity.

**Request flow:** Widget → FastAPI → agent → allowed tool → business service → database. For final confirmation: widget → FastAPI → order service → database, with no model call. Both routes share the same validation and authorization services.

<!-- PAGE -->
## 3. Functional requirements

| ID | Requirement / acceptance condition |
|---|---|
| P2-01 | Availability: read current stock by tenant and variant. Do not promise stock when it is unknown or unavailable. |
| P2-02 | Customization: support configured options (e.g. flavour, size, inscription). Validate allowed values, text length and any configured surcharge. No bakery-only logic in the core. |
| P2-03 | Cart: add, remove, update quantity and view items for the current session. Reject invalid quantities, inactive products and unsupported options. No stock is reserved. |
| P2-04 | Pricing: backend computes all amounts in integer minor units, with currency, subtotal, configured demo taxes/fees and total. No LLM arithmetic is authoritative. |
| P2-05 | Pickup: list future available slots using the business timezone and configured capacity. Customer selects a slot; selection is not a reservation. |
| P2-06 | Quote: prepare a server-generated checkout summary with item/option snapshots, total, pickup time, cart version, quote ID and expiry. Cart changes invalidate prior quotes. |
| P2-07 | Confirmation: require a deliberate UI action with an unexpired quote and idempotency key. Revalidate all facts; if changed, return a conflict and require a new review. |
| P2-08 | Simulated order: atomically create one order, write immutable line snapshots, consume stock/capacity, mark quote used and close cart. No actual payment or fulfillment. |
| P2-09 | Order status: return order reference, items, pickup and simulated confirmation status only for orders owned by the current tenant/session. No lookup by order number alone. |
| P2-10 | Widget: render product options, cart controls, pickup selector, quote review, confirm button, receipt and error recovery. All amounts/IDs come from validated backend records. |
| P2-11 | Configuration: enable commerce tools per tenant. Demonstrate two fictional businesses using the same core with different products, options and branding. |
| P2-12 | Traceability and resilience: audit tool mutations and confirmation outcomes, handle retries and unavailable models, prevent unauthorized writes and preserve Phase 1 behavior. |

**Example:** A customer asks for a cake under $80 for 15 people. The agent finds a $65 cake, checks stock, adds a configured inscription and quantity, retrieves pickup options and prepares a quote after the customer selects a slot. The widget displays the exact total and a “Confirm demo order” button. Only after the customer clicks does the backend create the simulated order and return a reference.

<!-- PAGE -->
## 4. Agent and interface design

### Agent tool registry

| Tool | Authority and behavior |
|---|---|
| Existing Phase 1 tools | Retain catalogue, knowledge and business information tools. |
| check_inventory | Read available quantity/status for valid product variants; expose public availability only. |
| get_product_options | Read allowed customizations and configured surcharges. |
| add_to_cart / update_cart_item / remove_from_cart | Mutate only the current session cart on customer request; validate options and expected cart version; deduplicate retried mutations. |
| get_cart_summary | Return canonical cart and deterministic price breakdown. |
| get_pickup_slots / select_pickup_slot | Read future slots and save the customer's selected slot in the cart. |
| prepare_checkout | Create a quote for the current cart; no stock or capacity consumption. |
| get_order_status | Read order owned by the current session; no arbitrary customer lookup. |

**Never expose a confirm_order, update_inventory, change_price, refund or payment tool to the model.** All tool calls use server-injected tenant and session context, validated arguments and feature flags. Use a bounded graph; retain Phase 1 timeout, rate and tool-call limits unless measured evidence supports a documented change. Validate structured outputs and build UI components from service results, not model-generated amounts or action IDs.

### Checkout lifecycle

`OPEN CART → QUOTE READY → CUSTOMER CONFIRMS → CONFIRMED_SIMULATED ORDER`

An expired, modified or stale quote returns to cart review. Cancellation before confirmation simply discards the quote. There is no post-order cancellation workflow in this phase. A duplicate confirmation returns the original receipt; a changed payload using the same idempotency key is rejected.

### Proposed API additions

| Endpoint | Purpose |
|---|---|
| GET /v1/cart | Current cart, items, price breakdown and version. |
| POST /v1/cart/items | Add item with validated variant/options/quantity and mutation ID. |
| PATCH /v1/cart/items/{id} | Update item with expected cart version. |
| DELETE /v1/cart/items/{id} | Remove current cart item with version check. |
| GET /v1/pickup-slots | List future eligible slots. |
| PUT /v1/cart/pickup | Select slot for current cart. |
| POST /v1/checkout/prepare | Generate server quote and expiry. |
| POST /v1/checkout/confirm | Explicit UI action; quote ID and Idempotency-Key header. |
| GET /v1/orders / GET /v1/orders/{id} | Current-session order list and receipt/status. |

Preserve existing APIs. Use the Phase 1 opaque session token in Authorization headers; never accept a tenant/session override from request bodies or tools. Return structured errors and request IDs; use 409 for stale quotes, version conflicts and changed availability, 401/403 for invalid access and 429 for rate limits.

<!-- PAGE -->
## 5. Data model and transaction integrity

Extend existing schema with Alembic migrations. All tenant-owned entities include business_id; session-owned resources also include session scope. Use tenant-scoped foreign keys, constraints, indexes, explicit repository scoping and RLS with the existing restricted runtime role.

| Entity | Key fields and purpose |
|---|---|
| inventory | business_id, variant_id, available_quantity, version; non-negative stock, unique per variant. |
| product_options | variant/product reference, option key, allowed values or bounded text, surcharge_minor, active. Existing variant attributes may be reused if suitable. |
| carts / cart_items | tenant/session, status, version, pickup_slot_id; variant, quantity, validated customization values; one open cart per session. |
| pickup_slots | business_id, start/end timestamps, capacity, used_capacity, version. Store UTC; display in business timezone. |
| checkout_quotes | tenant/session/cart, cart version, canonical line and price snapshot, slot, expiry, status. |
| orders / order_items | tenant/session, unique order reference, quote reference, simulated status, totals, currency, pickup and immutable line snapshots. |
| idempotency_records | tenant/session, operation, key, request fingerprint and result reference; unique scope/key. May be integrated into existing audit design. |

### Atomic confirmation
1. Begin database transaction. Validate session and quote ownership; resolve an existing idempotent result before attempting a new commit.
2. Lock cart, quote, inventory rows and pickup slot in consistent order. Check quote is unused, current and unexpired.
3. Recalculate authoritative pricing and validate active products, options, stock and capacity. Reject changed values; require a new quote.
4. Create order and line snapshots; decrement stock and increment used capacity; mark quote consumed and cart closed; write idempotency and audit records.
5. Commit together, then return receipt. Roll back all changes on error. Enforce one order per quote with a database uniqueness constraint.

Do not use in-memory locks for correctness. Test using real PostgreSQL connections, including simultaneous checkout attempts. Store no card data, passwords, real customer PII or raw session tokens in logs. Keep the mock provider and test fixtures available.

<!-- PAGE -->
## 6. Implementation milestones and acceptance

| Milestone | Deliverable / exit condition |
|---|---|
| P2-M0 Baseline | Inspect Phase 1 code, migrations, tests and environment; fix critical blockers; document baseline. |
| P2-M1 Design | Extend architecture, schema, API contracts, tool permissions, threat model and traceable test plan. |
| P2-M2 Services | Add migrations, stock/options/cart/pricing/pickup services and fixtures for both tenants; service tests pass. |
| P2-M3 Checkout | Implement quote and atomic simulated order confirmation, idempotency and order reads; concurrency tests pass. |
| P2-M4 Agent | Add authorized tools, state handling, safe fallbacks and structured responses; mock-agent tests pass. |
| P2-M5 Widget | Add cart, options, pickup selector, quote and explicit confirmation UI; both demo businesses work. |
| P2-M6 Validate | Run regression, security, integration, Playwright and hosted-model checks when available; document test evidence and limitations. |

### Required tests

| Scenario | Expected result |
|---|---|
| Valid journey | Recommendation → options → cart → pickup → quote → explicit confirmation → receipt, correct total and one stock/capacity decrement. |
| Invalid inputs | Reject negative quantities, unavailable items, invalid options and past/full pickup slots. |
| Stale quote | Cart, prices, stock or pickup change; confirmation fails safely and requires fresh review. |
| Duplicate confirmation | Repeated and concurrent requests produce one order; conflicting idempotency payload rejected. |
| Last item / slot | Two simultaneous customers compete for last stock/capacity; only eligible transaction succeeds, no negative stock/overbooking. |
| Partial database failure | Inject failure during confirmation; order, stock, slot and cart changes roll back. |
| Authorization | Cross-tenant/session cart, quote, order and tool attacks fail; prompt injection cannot confirm an order or enable prohibited tools. |
| Provider failure | No fabricated receipt; ordinary cart and confirmation endpoints continue without LLM. |
| Regression / reuse | Phase 1 tests pass; both demo businesses work; tenant with transactions disabled cannot execute them. |

**Definition of done:** Local startup and migrations are documented; both demo sites function; test results are reported with pass/fail/skip counts; critical security, transaction and concurrency tests pass on PostgreSQL; hosted-model checks are reported separately; no live payment or deployment. Document actual commands, environment blockers and unresolved defects. Stop for owner review before Phase 3.
