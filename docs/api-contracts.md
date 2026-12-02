# Phase 3A API contracts

Customer API paths and bearer sessions remain compatible. Owner endpoints accept provider-issued owner bearer tokens. Public IDs select tenant scope after authentication.

| Method and path | Contract |
| --- | --- |
| GET, POST /v1/owner/businesses | List active memberships or create private business and membership |
| GET, PATCH /v1/owner/businesses/{id}/config | Read or revise draft with optimistic version check |
| POST /v1/owner/businesses/{id}/config/preview | Try the saved draft with read-only agent tools |
| POST /v1/owner/businesses/{id}/publish | Activate one validated draft |
| POST /v1/owner/businesses/{id}/revert | Activate a new publication copied from a previously valid revision |
| GET /v1/owner/businesses/{id}/embed | Return published loader snippet |
| POST /v1/owner/businesses/{id}/imports | Stage typed CSV or source and return private review data |
| POST /v1/owner/businesses/{id}/imports/{job}/approve | Commit approved snapshot and replace prior active data atomically |

Responses use request correlation IDs. Authorization failures avoid revealing foreign objects.

## Phase 3B

| Path | Meaning |
| --- | --- |
| GET /v1/shopify-test/products | Session-scoped test-store discovery and provider availability |
| POST /v1/shopify-test/carts | Build one provider cart for a stable operation UUID |
| POST /v1/shopify-test/carts/{id}/checkout | Re-read the owned provider cart and return the approved hosted link |
| POST /v1/checkout/start | Explicit standalone Stripe test action with quote and Idempotency-Key |
| GET /v1/checkout/test-attempts and GET /v1/checkout/{id} | Own attempt status and verified test receipt |
| POST /v1/checkout/{id}/reconcile | Explicit authorized provider state check |
| POST /v1/webhooks/stripe | Raw-body signed test event intake |
| POST /v1/escalations | Consented support summary, separately consented optional contact and Idempotency-Key |
| POST /v1/outcomes | Explicit customer resolved/unresolved feedback |
| GET /v1/owner/businesses/{id}/escalations | Owner-only inbox with captured notification status |
| PATCH /v1/owner/businesses/{id}/escalations/{request} | Owner-only support status update |
| GET /v1/owner/businesses/{id}/analytics?days=30 | Bounded tenant aggregates with checkout mode and reporting timezone |

Provider credentials remain in server environment configuration. Provider checkout URLs are returned only to the session authorized for the corresponding cart or attempt.

## Phase 4A business assistant

| Request | Result |
| --- | --- |
| GET /v1/owner/businesses/{id}/assistant/conversations | Business name, mode, timezone and active conversation list |
| POST /v1/owner/businesses/{id}/assistant/conversations | Create a private owner conversation |
| GET /v1/owner/businesses/{id}/assistant/conversations/{conversation} | Read current owner's thread |
| POST /v1/owner/businesses/{id}/assistant/conversations/{conversation}/messages | Question, returning bounded typed report cards |
| POST /v1/owner/businesses/{id}/assistant/conversations/{conversation}/archive | Archive the verified owner's thread |

Unknown or foreign threads return 404. Public customer bearer tokens return 401. A same-thread operation already in progress returns 409. Report cards carry the checked time, business timezone, mode, source, optional date window and data availability.

## Phase 4B routes

All routes use the verified owner bearer and business membership under the existing owner prefix. Proposal list returns the exact payload, before value, version, reason, expiry and decision. POST /proposals/{id}/approve and /reject accept the proposal ID and return the terminal outcome. The immutable proposal ID is the idempotency key.

GET and PUT /automation-rules and /notification-preferences share a revisioned settings document. A stale revision returns 409. GET /notifications accepts limit and offset. POST /notifications/{id}/acknowledge acknowledges an actor-private item. POST /automation/briefing/test schedules a minute-deduplicated test through the worker and returns 202.
