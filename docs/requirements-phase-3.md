# Small Business AI Assistant
**Solution Requirements Document | Phase 3 — Business integration and productization | v1.0 | 30 November 2026**

## 1. Goal and scope

Turn the existing customer-facing agent into a product that a small business owner can configure and embed without changing the core application code. Keep the demo bakery and second reference business as regression examples. A third, newly onboarded fictional business must work through the setup portal.

Phase 2 is complete according to the product owner. Start from the existing repository, not a new application. Verify its tests, migrations, current APIs and runtime before changing them. Keep Phase 1 and 2 requirements and existing simulated checkout available.

| Release | Scope | Outcome |
|---|---|---|
| 3A — Onboarding and embedding | Owner authentication, business configuration, knowledge/catalogue import, preview, publish and website integration | A new business can install its configured assistant without code changes. |
| 3B — Commerce and operations | Commerce adapter, one external commerce test integration, Stripe test checkout for standalone businesses, escalation inbox and analytics | The assistant can support a realistic test purchase and the owner can review outcomes. |

**Out of scope:** Business-facing conversational agent, autonomous inventory purchasing, live payments, real fulfillment, refunds, shipping/delivery, public production deployment, subscription billing, a visual workflow builder and additional commerce providers. Do not provision paid cloud infrastructure.

**Assumptions:** local-first Windows/WSL/Docker development; English and CAD for demo data; fictional customer data; pickup-based standalone commerce. Existing tenant/session isolation and deterministic transaction rules remain mandatory. Shopify is the proposed first external commerce provider; validate the supported APIs and test-account availability before implementation. Use a contract-tested fake adapter when credentials are unavailable, but report the real integration as pending, not passed.

## 2. System architecture

Extend the existing modular monolith. New management APIs serve the owner portal, while the existing customer API serves the embeddable widget. The owner portal is an ordinary authenticated web application, not the future business-facing AI agent.

```mermaid
flowchart TD
    S1[Demo bakery and second demo] --> W[Reusable iframe widget and JS loader]
    S2[Independent business website] --> W
    O[Business owner] --> UI[Setup portal and analytics]
    UI --> AUTH[Owner authentication provider]
    UI --> M[FastAPI management API]
    AUTH -. verified identity .-> M
    W --> C[FastAPI customer API]
    C --> G[LangGraph customer agent]
    G <--> LLM[OpenAI or mock provider]
    G --> T[Authorized tool registry]
    T --> K[Knowledge retrieval and catalogue]
    T --> A[Commerce routing and services]
    T --> E[Escalation service]
    C -->|Explicit customer confirmation| Q[Checkout coordinator]
    Q --> A
    M --> B[Business configuration and publishing]
    M --> I[Knowledge ingestion and review]
    M --> E
    M --> N[Analytics service]
    I -->|Approved facts and embeddings| K
    A --> L[Local PostgreSQL commerce adapter]
    A --> X[Shopify test adapter]
    Q -->|Local commerce only| P[Stripe Checkout test mode]
    P -->|Signed webhook| H[Payment event handler]
    H --> Q
    X -->|Supported checkout handoff| EX[External commerce checkout]
    K --> DB[(PostgreSQL and pgvector)]
    B --> DB
    I --> DB
    E --> DB
    N --> DB
    L --> DB
    Q --> DB
    E --> MAIL[Mailpit or test email adapter]
```

**Trust boundaries:** Customer access uses a server-issued, tenant-scoped session. Owner access uses an authenticated identity and verified membership in the selected business. The backend authorizes every action; the public widget ID, browser origin, LLM output and imported content are not credentials. The browser never receives LLM, commerce or payment secrets.

**Data ownership:** PostgreSQL is the source of truth for standalone business products, stock, pickup and orders. For an externally connected business, the commerce provider is the authority for its catalogue, prices, stock and checkout. Local caches may support search but must be identified as cached and revalidated before checkout. Never create two independent authoritative orders for the same purchase.

### Technology stack

| Layer | Choice |
|---|---|
| Existing stack | Python, FastAPI, LangGraph, OpenAI/mock provider, React, TypeScript, Vite, Tailwind, PostgreSQL/pgvector, SQLAlchemy, Alembic, Pydantic, Docker Compose, Pytest, Playwright |
| Owner authentication | Supabase Auth (local development if feasible); reuse an existing secure identity provider if already implemented, with an ADR explaining the choice. |
| Owner portal | React/TypeScript; reuse widget preview and shared UI components. |
| Ingestion | Beautiful Soup for HTML; safe PDF text parser (e.g. PyMuPDF, subject to licensing review); CSV and TXT parsing. |
| Payments | Stripe hosted Checkout in test mode; Stripe CLI or signed fixtures for local webhook tests. |
| Commerce | Adapter interface with existing local implementation and one Shopify test integration. |
| Notifications | Mailpit/local capture; no real email delivery by default. |
| Analytics | SQL aggregates and existing tracing; Recharts for charts if needed; OpenTelemetry optional. |
| Jobs | Durable PostgreSQL-backed ingestion/outbox jobs initially. Introduce Redis/Celery only if necessary, with an ADR and approval for added infrastructure. |

Pin compatible versions based on the repository and current official vendor documentation. Do not upgrade unrelated dependencies just to match this proposal.

## 3. Phase 3A — Onboarding and website integration

### 3.1 Owner experience

1. Register/sign in as a business owner using the configured identity provider.
2. Create a business with a name, website, contact information, timezone and supported capabilities.
3. Import a product catalogue, FAQs and policies. Review the proposed content and correct critical facts.
4. Configure the widget name, welcome message, brand colour, position, tone, suggested actions and enabled capabilities.
5. Preview the draft assistant, publish the approved configuration, register an allowed website origin and copy the embed snippet.
6. Open an independent website and verify that the same widget uses the new business configuration.

### 3.2 Functional requirements

| ID | Requirement / acceptance condition |
|---|---|
| P3A-01 | Owner authentication: sign up/sign in/sign out, session expiry and verified identity. No custom password storage. Unauthorized requests fail. |
| P3A-02 | Tenant membership: create business and owner membership atomically. Owners can access only their businesses; customer tokens cannot call management APIs. |
| P3A-03 | Configuration: edit business identity, contact, timezone, branding, assistant tone and suggested actions. Validate against typed schemas and allowlisted capabilities. |
| P3A-04 | Publish workflow: store draft and published revisions; preview uses authorized draft context, while public widget uses only the active published revision. Support reverting to a previous valid revision. |
| P3A-05 | Catalogue import: upload CSV or enter records manually. Validate prices/currency, variants, stock and supported attributes; preview errors before approval; import idempotently using stable identifiers. |
| P3A-06 | Knowledge import: accept PDF, TXT and approved public HTML URLs; extract source-labelled text, chunk and embed it. Store ingestion status and errors. No private-site crawling, credentials or broad autonomous crawling. |
| P3A-07 | Review and refresh: owner approves extracted documents and structured facts; only approved active data is visible to customers. Refresh/update/delete content without leaving stale active embeddings. Failed jobs preserve prior published data. |
| P3A-08 | External embedding: generate a snippet with a public business identifier and registered origin. Use the same versioned loader/iframe for the bakery, second demo and newly onboarded business. |
| P3A-09 | Widget quality: responsive desktop/mobile layout, keyboard operation, accessible labels/focus, loading/retry states, host CSS isolation and safe messaging between host and iframe. |
| P3A-10 | Feature controls: disabled capabilities are blocked by backend authorization, not just hidden in the UI. Validate dependencies (e.g. checkout requires cart and configured commerce provider). |
| P3A-11 | Local demonstration: owner can complete onboarding, preview, publish and embed on a separate plain HTML or React test site without editing agent or widget source. |

### 3.3 Ingestion and publishing flow

```mermaid
flowchart LR
    U[Owner supplies URL or file] --> V[Validate source, size and type]
    V --> J[Durable ingestion job]
    J --> E[Extract and normalize content]
    E --> R[Draft review and validation]
    R -->|Owner approves| P[Prepare revision and embeddings]
    P -->|Atomic activation after successful indexing| A[Published knowledge and catalogue]
    A --> G[Customer agent retrieval]
    R -->|Reject or edit| E
    J -->|Failure| F[Status and safe retry]
```

Treat website text and uploaded documents as untrusted data, not agent instructions. No automatic activation of extracted prices, ingredients, allergy claims, inventory or policies. Use structured records for critical facts and source labels for knowledge. Missing or conflicting information triggers a safe fallback or escalation.

For URL imports: restrict to approved public HTTP(S) origins; verify URL, resolved addresses and every redirect; block loopback, private/link-local networks, cloud metadata endpoints and DNS-rebinding paths. Use bounded timeouts, response sizes, page limits and restricted outbound access. No execution of page scripts or downloaded content. For file uploads: validate type, size and content, isolate parsers and reject unsupported/encrypted files with actionable errors. Set documented job limits and retry rules.

### 3.4 Widget integration contract

Example only, using the local widget host:

```html
<script src="http://localhost:5175/widget.js"
        data-business-id="public-business-id"
        async></script>
```

Use actual existing ports/configuration if different. Public production embedding will need an HTTPS widget host, secure cookies/tokens and compatible CSP; it is not part of this local release. Use iframe `frame-ancestors` policy for allowed origins, validate `postMessage` origin and source, and use explicit CORS allowlists where relevant. Do not rely on origin checks alone for authorization. Keep tokens out of URLs and logs; design for browsers blocking third-party cookies. Existing widgets remain compatible or receive a documented versioned migration.

## 4. Phase 3B — Commerce, payments, escalation and analytics

### 4.1 Commerce adapter design

```mermaid
flowchart LR
    G[Customer agent tools] --> F[Commerce service interface]
    W[Widget checkout API] --> F
    F --> R[Server-side tenant routing]
    R --> L[Local commerce adapter]
    R --> X[Shopify adapter]
    L --> DB[(Local catalogue, stock and orders)]
    L --> P[Stripe test checkout or simulated checkout]
    X --> S[Shopify catalogue, cart and hosted checkout]
```

Define typed adapter methods for search, product details, availability, cart mutations, cart summary, checkout preparation and supported order reads. Preserve existing tool names/contracts where practical. Advertise capabilities per adapter; do not pretend external providers support local pickup, product customizations or order tracking when they do not. The local adapter retains Phase 2 behavior. The external adapter uses supported API versions, least-privilege credentials, timeouts and documented rate-limit handling. Do not replay non-idempotent remote writes blindly. Store secrets server-side, scoped per tenant; encrypt stored connector credentials with a key outside the database or use a suitable secret store.

For Shopify, implement one test path: product search/details, availability, cart and provider checkout URL. Use a developer/test store only. Order tracking may be enabled only when a verified customer identity or trusted provider mapping supports it; otherwise disable and disclose it. Do not create a second Stripe checkout or decrement local stock for external-provider purchases.

### 4.2 Standalone payment flow

Preserve simulated checkout as an explicit mode. Add an opt-in `stripe_test` mode for the local adapter. Never accept live payment keys in this phase. The LLM cannot collect card data, create payments, confirm payment or finalize orders.

```mermaid
sequenceDiagram
    participant C as Customer widget
    participant B as FastAPI checkout service
    participant D as PostgreSQL
    participant S as Stripe test Checkout
    C->>B: Review quote and click checkout
    B->>D: Validate quote and reserve stock/slot atomically
    B->>S: Create test session with idempotency key
    S-->>B: Hosted checkout URL
    B-->>C: Redirect URL and pending checkout ID
    C->>S: Complete test payment
    S->>B: Signed payment event
    B->>D: Deduplicate, reconcile and finalize atomically
    C->>B: Poll authorized order status
    B-->>C: Confirmed test receipt or pending status
```

**Payment state model:** `QUOTE_READY → RESERVED → PAYMENT_PENDING → PAID_TEST → CONFIRMED_TEST`. Additional states: `EXPIRED`, `FAILED`, `RECONCILIATION_REQUIRED`. A successful browser redirect does not prove payment.

Unlike Phase 2 simulated checkout, asynchronous payment needs a time-limited stock and pickup-capacity hold before opening the payment page. Design the hold duration to match the provider checkout expiry constraints, and store provider expiry and local reservation state. Reserve availability without double-decrementing stock. Finalization consumes the existing hold exactly once. Release holds only after provider-confirmed terminal unpaid status/expiry; reconcile uncertain states before releasing. An outbox/reconciliation job must recover crashes between local reservation and remote session creation using stable idempotency keys. Do not hold database locks while making external network requests.

Verify webhook signature using the raw body and correct endpoint secret. Validate provider account/mode, event type, session/order mapping, payment status, amount and currency against server records. Deduplicate event IDs and enforce one final order per checkout. Handle duplicate and out-of-order events, missing callbacks, cancellation and provider outage. If payment succeeds after an invalid or missing hold, flag for manual reconciliation; never fabricate fulfillment or silently oversell. Refunds and manual payment recovery are outside this phase. Store no card details.

### 4.3 Functional requirements

| ID | Requirement / acceptance condition |
|---|---|
| P3B-01 | Commerce adapter: existing simulated checkout passes through local adapter; agent works without provider-specific logic; unsupported operations fail safely. |
| P3B-02 | External integration: configured test business retrieves correct products/stock, builds a provider cart and hands off to provider checkout. Missing credentials disable this capability with clear status; fake adapter tests are not live integration evidence. |
| P3B-03 | Stripe test checkout: explicit UI confirmation creates a test session from server-owned quote, with atomic hold and idempotent retries. No real money is moved. |
| P3B-04 | Payment reconciliation: valid signed payment event confirms one test order; invalid/duplicate/out-of-order events and abandoned or expired sessions cannot cause duplicate orders or incorrect stock. |
| P3B-05 | Human escalation: agent offers assistance for unknown facts, custom requests, complaints, refund enquiries or unresolved tasks. Obtain customer confirmation and optional contact consent before creating a support request; avoid sensitive details. |
| P3B-06 | Escalation inbox: owner views only their requests, updates status, and can receive a test email notification. Deduplicate notifications; provide configured contact fallback when notification fails. |
| P3B-07 | Analytics: owner sees tenant-scoped conversation count, explicitly resolved/escalated/unresolved outcomes, checkout starts, confirmed test orders and test revenue, latency, errors and model usage/cost estimates when available. |
| P3B-08 | Audit and observability: record request/run IDs, provider calls, tool outcomes, payment events, publication events and configuration changes, with redaction. Owner never sees platform secrets or other tenant data. |

### 4.4 Agent authority and analytics definitions

Retain Phase 1/2 customer tools. Add a `prepare_escalation` tool that proposes a support request and `get_support_options` for verified contact routes. A dedicated confirmation endpoint creates the escalation after customer approval. The customer model may not change business configuration, publish content, connect providers, issue refunds, access aggregate revenue or execute payment finalization. Owner APIs are not customer-agent tools.

| Metric | Definition |
|---|---|
| Conversations | Distinct customer conversation IDs within selected period. |
| Resolved / escalated / unresolved | Explicit recorded outcome or defined rule; unknown outcome stays unknown. Do not equate lack of escalation with resolution. |
| Checkout conversion | Distinct confirmed checkouts divided by distinct checkout starts for the same checkout-start cohort, with mode and period identified. |
| Attributed test revenue | Sum of confirmed assistant-attributed test orders, grouped by currency; never present demo orders as actual sales. |
| Latency and tool reliability | Measured request duration (p50/p95), tool successes/failures and model failures. |
| AI cost | Token usage multiplied by configured model rate; label as estimated and unavailable when usage/rate is missing. |

## 5. Data model extensions

Use Alembic migrations and extend existing models rather than duplicating them. Every tenant-owned row carries `business_id`; add scoped foreign keys, unique constraints, indexes, explicit service filters and RLS with a restricted runtime role. Customer-owned records remain session scoped. Owner identity is linked to an authenticated provider subject, never accepted as a client-selected role.

| Entity | Purpose and minimum fields |
|---|---|
| users / business_memberships | Provider subject, business, role, status; unique membership. |
| business_config_revisions / allowed_origins | Draft/published settings, version, active pointer, verified/approved origins and timestamps. |
| ingestion_jobs / knowledge_revisions | Source, status, checksum, errors, retry count, approved revision, creator; reuse existing knowledge documents/chunks. |
| catalogue_imports | Import checksum, validation result, staged rows, approval and commit status. |
| commerce_connections | Provider type, shop/account reference, enabled capabilities, connection state and secret reference. |
| checkout_attempts / reservations | Tenant/session/quote, provider, idempotency key, amount/currency, hold status and expiry, provider session reference. |
| payment_events | Provider event identity, mode, attempt reference, processing status and redacted metadata; unique provider/account/event key. |
| escalations / notification_outbox | Session reference, consent, minimal contact, reason, summary, status, retry and deduplication key. |
| analytics_events / audit_logs | Typed event, timestamp, tenant, correlation IDs, mode, redacted metadata. Prefer reuse of existing run/tool logs. |

Payment and inventory changes require database transactions and locking consistent with Phase 2. Use migration tests against existing Phase 2 data and a documented backup/rollback or forward-repair strategy. Keep seed data and both mock providers usable.

## 6. API contracts (proposed)

Preserve existing customer routes. Codex should map the following to current naming/version conventions, document changes in OpenAPI and avoid breaking existing clients.

| Endpoint | Access / purpose |
|---|---|
| POST /v1/owner/businesses | Owner: create business and membership. |
| GET /v1/owner/businesses | Owner: list authorized memberships. |
| GET/PATCH /v1/owner/businesses/{id}/config | Owner: read/update draft with version check. |
| POST /v1/owner/businesses/{id}/publish | Owner: validate and activate draft revision. |
| GET/PUT /v1/owner/businesses/{id}/origins | Owner: manage approved embed origins. |
| POST /v1/owner/businesses/{id}/imports | Owner: start validated knowledge or catalogue import. |
| GET /v1/owner/businesses/{id}/imports/{job_id} | Owner: inspect status, errors and review preview. |
| POST /v1/owner/businesses/{id}/imports/{job_id}/approve | Owner: approve and activate eligible import revision. |
| GET /v1/owner/businesses/{id}/embed | Owner: snippet and preview information. |
| GET/PUT /v1/owner/businesses/{id}/commerce | Owner: connection and capability configuration; never return secrets. |
| POST /v1/checkout/start | Customer: explicit click, quote ID and idempotency key; returns mode-appropriate checkout result. |
| POST /v1/webhooks/stripe | Provider: signed test event, no customer or owner token. |
| GET /v1/checkout/{id} | Customer: own authorized pending/confirmed checkout status. |
| POST /v1/escalations | Customer: approve proposed support request. |
| GET/PATCH /v1/owner/businesses/{id}/escalations | Owner: list requests or update valid status using a request ID. |
| GET /v1/owner/businesses/{id}/analytics | Owner: bounded date range, timezone, mode and metric definitions. |

Use structured errors, correlation IDs, schema validation and appropriate HTTP codes. Return conflicts for stale revisions/quotes and exhausted capacity; do not expose internal stack traces. Rate-limit public, authentication and expensive ingestion endpoints separately.

## 7. Security, reliability and quality requirements

- Authentication: verify token signature, issuer, audience and expiry; derive owner membership server-side. Protect cookie-based actions against CSRF if applicable. Keep draft preview owner-only. Validate every tenant/session/object relationship, including vector retrieval, job results and analytics.
- Widget: protect against XSS, unsafe HTML/markdown, untrusted URLs and cross-origin messaging. Never expose management tokens or credentials to the customer widget.
- AI: preserve bounded tool calls, rate limits, prompt-injection defenses and deterministic pricing. Do not let a retrieved instruction change permissions, access arbitrary URLs or request a payment.
- Privacy: use fictional data only; minimize PII, redact logs, document retention/deletion and protect optional contact details. No real email by default.
- Reliability: idempotent jobs/imports/checkout/escalations, durable retries with backoff, visible failed states, reconciliation, bounded payloads and timeouts. Avoid unbounded work and duplicated notifications.
- Accessibility: keyboard-operable portal and widget, labelled controls, focus management, readable mobile layout and useful error text. Target WCAG 2.2 AA; do not claim formal conformance without audit.
- Local developer experience: one documented startup workflow, `.env.example` without secrets, migrations, seed/reset commands, test commands and provider mock/test modes. Do not require a paid cloud account for the default test suite.

## 8. Implementation milestones and gates

| Milestone | Deliverable / exit condition |
|---|---|
| P3-M0 Baseline | Inspect current implementation and run Phase 1/2 regression checks. Record actual results and blockers; preserve working behavior. |
| P3-M1 Owner foundation (3A) | Authentication, tenant membership, owner routes, migrations and management authorization tests. |
| P3-M2 Configuration (3A) | Setup portal, draft/publish/revert, feature controls, preview and safe origin management. |
| P3-M3 Ingestion (3A) | Staged catalogue, URL/file import, review, publish and retry; security and isolation tests. |
| P3-M4 Embedding (3A) | Versioned widget loader, independent site integration, newly onboarded business and 3A acceptance demonstration. |
| P3-M5 Commerce (3B) | Adapter interface, local regression, Shopify test adapter and capability/error handling. |
| P3-M6 Payments (3B) | Stripe test checkout, holds, signed events, idempotency, reconciliation and concurrency tests. |
| P3-M7 Escalation (3B) | Consent-based customer handoff, owner inbox and captured test notifications. |
| P3-M8 Analytics (3B) | Defined metric calculations, tenant-scoped dashboard, audit events and fixture-based accuracy tests. |
| P3-M9 Final validation (3B) | Full regression/security/transaction/browser suite, local runbook, demonstration and limitations report. |

Complete 3A and show its acceptance evidence before starting 3B. Pause at this gate for product owner review. After approval, complete 3B in order. Any real-provider credentials or paid resources require separate owner action/approval. Continue mock-based work when possible, but record external test evidence separately.

## 9. Required test scenarios

| Test | Expected result |
|---|---|
| Owner onboarding (P3A-01–04) | New owner creates business, configures draft, previews and publishes. Public widget sees only published revision. |
| Tenant attack (P3A-02, P3B-06–08) | Owner A and customer A cannot access Business B configuration, imports, support or metrics; customer cannot call owner APIs. |
| Import safety (P3A-05–07) | Reject malformed CSV, oversized/unsupported documents, internal URL, redirect to private IP and injected instructions. No unsafe execution or unauthorized publication. |
| Import retry (P3A-05–07) | Duplicate import/retry does not create duplicate products/chunks; failed refresh preserves last published revision; deleted content is not retrieved. |
| Embedding (P3A-08–11) | Three businesses work with the same loader; unapproved origin blocked by framing policy; forged messages ignored; mobile/keyboard flows work. |
| Capability control (P3A-10, P3B-01) | Disabled checkout or unsupported external pickup cannot execute even through a direct API or prompt injection. |
| Local commerce regression (P3B-01) | Phase 2 simulated order flow still works, including duplicate confirmations and concurrent last-item tests. |
| External commerce (P3B-02) | Correct tenant connection, price/availability refresh, cart and hosted checkout handoff; provider failure does not fabricate success. Contract tests use fake; test-store run recorded separately. |
| Stripe event handling (P3B-03–04) | Reject invalid signature/mode/amount; duplicate events create one order; redirect alone cannot finalize; out-of-order delivery reconciled. |
| Holds and concurrency (P3B-03–04) | Two customers cannot consume same last unit or pickup slot; failed/expired unpaid attempts release hold once; late/uncertain payment flagged for review. |
| Crash/retry (P3B-03–04) | Recover after remote session creation or DB failure without duplicate charge session or order; no negative stock or lost capacity. |
| Escalation (P3B-05–06) | No support request/contact transfer before consent; authorized owner sees request; retries send one captured notification. |
| Analytics (P3B-07–08) | Known fixture totals match dashboard; test and simulated modes are labelled; no unsupported resolution or revenue claims; no cross-tenant data. |
| Failure handling | Missing OpenAI/Stripe/Shopify credentials and provider timeout give clear status; mock and simulated local paths still work. |

Run service unit tests, real PostgreSQL integration/concurrency tests, mock-agent evaluations, provider contract tests and Playwright end-to-end tests. Report actual pass/fail/skip counts and commands. Hosted-model, Stripe test and Shopify test-store runs are separate from mock results. Do not mark an unexecuted test as passing.

## 10. Definition of done and demo walkthrough

**Phase 3A done:** From a clean local startup, a new owner signs in, creates a third fictional business, imports and approves its information, changes branding, previews and publishes, copies the snippet and embeds it into an independent site. A customer receives correct business-specific answers and product cards. Existing bakery and second demo still work. Isolation, import security and embedding tests pass.

**Phase 3B done:** The local business completes a Stripe test purchase with verified payment event and exactly-once order finalization; the external test business uses the supported provider checkout flow; a customer can escalate and the owner sees the request; analytics match test records. Critical security and transaction tests pass. A real-provider test blocked by missing credentials remains explicitly incomplete, even if contract tests pass. No live charges, real email or production deployment.

Deliver architecture and sequence diagrams, updated ERD and API contracts, migration instructions, threat model, ADRs, requirement-to-test traceability, README, progress log, screenshots or demo walkthrough, test evidence and known limitations. Document which features are mocked, simulated or exercised against a provider test environment.

Phase 4 (business-facing AI agent) may reuse owner identity, business services, analytics and escalation data, but must not be implemented in this phase.
