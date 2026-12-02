# Phase 2 commerce design

```mermaid
flowchart LR
  Widget --> API[Session-authenticated API]
  API --> Graph[Existing LangGraph]
  Graph --> Registry[Tenant policy and typed tools]
  Registry --> Services[Inventory, options, cart, pickup, quote and own-order reads]
  API --> Services
  Widget -->|Explicit confirmation| Confirm[Confirm endpoint]
  Confirm --> DB[(PostgreSQL transaction)]
  Services --> DB
```

The application remains one FastAPI service and one shared iframe. The existing Phase 1 endpoints and evidence-based replies remain available. Commerce is opt-in per tenant. Inventory and pickup capacity are consumed only by the confirmation transaction.

## Schema and consistency

Inventory has a tenant-keyed catalogue identity with one foreign key to either a product or a variant. Options refer to that identity. Catalogue ingestion retains existing IDs and marks retired entries inactive so existing carts and snapshots survive a seed refresh. Pickup windows are timestamped in UTC after computing them in the configured business timezone. Reserved units and stock balances survive repeat seeding.

Carts are tenant- and session-scoped. A partial unique index permits one open cart per session. Changes require the expected version and a scoped mutation ID. A checkout quote records an immutable canonical price and line snapshot, the cart version, pickup and expiry. Orders have a unique quote relationship and immutable line snapshots. RLS uses transaction-local tenant and session settings. Every service query includes the same ownership filters explicitly.

Confirmation will validate the scoped idempotency key before new writes. The lock order is session, cart, quote, eligible inventory rows in SKU order, then pickup. Authoritative catalogue configuration and pricing are checked again. A conflict means review a fresh quote. A transaction failure rolls back the order, line items, stock, capacity, cart state and quote consumption together.

## APIs and tools

The new authenticated reads cover inventory, options, cart, pickup and own orders. Versioned cart mutations and quote preparation share service functions with authorized agent tools. The confirmation endpoint accepts an explicit quote ID and an idempotency header. No LangGraph tool maps to confirmation, payments, stock changes, pricing changes or refunds. Responses carry canonical minor-unit totals and opaque identifiers from the database.

## Threat model and verification

| Risk | Control and acceptance check |
| --- | --- |
| Forged ownership | Authenticate the bearer token, set database scope and test cross-tenant/session reads and writes |
| Model invents prices, IDs or authority | Validate typed arguments, construct results in services and test forbidden tools |
| Stale intent or replay | Check versions, quote expiry, snapshots and scoped fingerprints, with duplicate and conflicting-key tests |
| Concurrent last stock or pickup | Lock in a consistent order, use constraints and run simultaneous transactions on real PostgreSQL |
| Partial failure | Force a late database error and verify no state was committed |
| Provider unavailable | Keep direct cart actions and explicit confirmation independent of the provider |
| Privacy leakage | Avoid storing raw tokens and customer text in commerce audit events |
| Phase 1 regression | Rerun existing Pytest and Playwright tests and both storefront journeys |

Milestones follow P2-M0 through P2-M6 in the requirements. A real PostgreSQL concurrency run is required before acceptance. The sandbox can reach the published localhost app but cannot access the Docker engine pipe.

## Implemented API contract

All paths below require the existing bearer token and business selector. The instance flag defaults to off, and the authenticated tenant must opt in separately.

| Route | Input and result |
| --- | --- |
| GET /v1/commerce/products | Active commerce offers with stock and option rules |
| GET /v1/inventory/{sku}, GET /v1/product-options/{sku} | Current availability or configured option rules |
| GET /v1/cart | Current cart, monotonic version, selected pickup and canonical CAD amounts |
| POST /v1/cart/items | SKU, quantity, options, expected version and mutation UUID |
| PATCH or DELETE /v1/cart/items/{id} | Matching version and mutation UUID, with updated quantity and options for PATCH |
| GET /v1/pickup-slots | Future slots with capacity, displayed in the tenant timezone |
| PUT /v1/cart/pickup | Slot UUID, expected version and mutation UUID |
| POST /v1/checkout/prepare | Expected cart version, returning an expiring canonical quote |
| POST /v1/checkout/confirm | Quote UUID and Idempotency-Key UUID, returning one simulated receipt |
| GET /v1/orders, GET /v1/orders/{id} | Current-session simulated receipt history or an owned receipt |

Mutation payloads use integer quantities and minor units. Clients cannot supply prices or ownership fields. The scoped mutation result is saved with its canonical request fingerprint. The widget reuses the confirmation key on retry. Returning the receipt on a duplicate request requires the same key, session and quote.
