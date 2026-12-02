# Phase 1 architecture

```mermaid
flowchart LR
  Storefronts --> Loader --> Iframe --> FastAPI
  FastAPI --> Session
  FastAPI --> LangGraph
  LangGraph --> Provider[Mock or OpenAI]
  LangGraph --> Tools[Validated read-only tools]
  Tools --> Repositories
  Session --> Repositories
  Repositories --> Database[(PostgreSQL and pgvector)]
```

The two storefronts use one iframe build. Tenant resolution happens before chat execution. A bearer token maps to one tenant and conversation. The database stores only its digest. Internal tenant IDs enter tool execution through server context. Public identifiers select configuration but confer no access to existing sessions.

## Database design

| Relation | Design |
| --- | --- |
| Businesses | Public ID, typed configuration, permitted origins and tools |
| Products and variants | Tenant-keyed records with category, attributes, price in minor units and ingredient status |
| Knowledge documents and chunks | Tenant-keyed sources and embeddings scoped by model |
| Conversations and messages | Tenant and conversation composite relationships with scoped access |
| Agent runs and tool executions | Tenant-keyed timing, status and usage metadata |

Use a restricted runtime role, transaction-local tenant context and PostgreSQL RLS for tenant-owned data. Migration and ingestion use a separate owner account. Serialize concurrent turns within a conversation.

## API

| Route | Request and response |
| --- | --- |
| GET /health | Service and database readiness |
| GET /v1/businesses/{public_id}/widget-config | Public display configuration |
| POST /v1/sessions | Public ID and verified embed origin yield an opaque token |
| GET /v1/products | Bearer token yields active catalogue records |
| POST /v1/chat | Bearer token and message yield reply, product cards, sources, suggestions and run ID |
| GET /v1/chat/history | Bearer token yields session messages |

Errors carry code, message and request ID. The iframe validates parent source and origin and serves tenant-specific frame restrictions. Tokens travel in authorization headers.

## Agent design

The graph selects tools from a tenant allowlist. The server validates tool arguments, caps each turn at five calls and applies provider timeouts. Product filters run against structured facts. Knowledge retrieval ranks tenant-scoped chunks with pgvector. Responses use server-built product cards and fact rendering from validated evidence to constrain generated claims.

## Request and trust boundaries

```mermaid
sequenceDiagram
  participant P as Storefront page
  participant W as Widget iframe
  participant A as FastAPI
  participant G as LangGraph
  participant D as PostgreSQL
  W->>A: GET widget config
  W->>P: Ready to allowed origin
  P->>W: Initialize from parent window
  W->>A: Create tenant session
  A->>D: Store token digest
  W->>A: Chat with bearer token and business selector
  A->>D: Set tenant and resolve session
  A->>G: Invoke with authorized tools and recent context
  G->>D: Query scoped records through validated tools
  G-->>A: Evidence-based reply
  A->>D: Save messages and execution metadata
  A-->>W: Reply, cards, labels, suggestions and run ID
```

The authorized API routes require `Authorization: Bearer <token>` and `X-Business: <public-id>`. The business selector scopes the token lookup. The digest must exist in that scope and the originating storefront must still be allowed. New tokens expire after 24 hours. Recent history is read from the authorized conversation and persisted in sequence order. The advisory transaction lock prevents overlapping writes to one conversation.

```mermaid
erDiagram
  BUSINESSES ||--o{ PRODUCTS : owns
  PRODUCTS ||--o{ PRODUCT_VARIANTS : has
  BUSINESSES ||--o{ KNOWLEDGE_DOCUMENTS : owns
  KNOWLEDGE_DOCUMENTS ||--o{ KNOWLEDGE_CHUNKS : contains
  BUSINESSES ||--o{ CONVERSATIONS : owns
  CONVERSATIONS ||--o{ MESSAGES : contains
  CONVERSATIONS ||--o{ AGENT_RUNS : records
  AGENT_RUNS ||--o{ TOOL_EXECUTIONS : records
```

Document sources use exact cosine search within the tenant and embedding model. The small demo corpus uses composite primary keys for tenant-prefix filtering. The API uses one process for local rate limiting. The non-AI latency target applies to the measured endpoint and workload. Review deployment controls separately before offering a public service.

## Phase 2

The commerce extension and trust boundaries are documented in [Phase 2 commerce design](phase-2-design.md).

## Phase 3A

```mermaid
flowchart LR
  Portal --> Auth[Local Supabase Auth]
  Portal --> Management[Authenticated FastAPI management routes]
  Management --> DB[(Existing PostgreSQL and pgvector)]
  Storefront --> Widget[Shared loader and iframe]
  Widget --> Customer[Existing FastAPI customer routes and LangGraph]
  Customer --> DB
```

```mermaid
sequenceDiagram
  Owner->>Auth: Sign in
  Owner->>API: Edit draft or stage content with owner bearer
  API->>Auth: Verify provider identity
  API->>Database: Verify membership and write private revision
  Owner->>API: Approve and publish
  API->>Database: Atomically activate validated public content
  Widget->>API: Fetch published settings
```

See [data model](data-model.md), [API contracts](api-contracts.md), [security](security.md), [ADR](adr-003-owner-auth.md) and [test plan](phase-3a-plan.md).

## Phase 3B authority and recovery

```mermaid
sequenceDiagram
    participant Widget
    participant API
    participant DB as PostgreSQL
    participant Stripe
    Widget->>API: Deliberate test checkout action
    API->>DB: Verify quote and hold inventory and pickup
    API->>Stripe: Create test session with stored idempotency key
    Stripe-->>Widget: Hosted test payment
    Stripe->>API: Signed event
    API->>Stripe: Retrieve state through configured test account
    API->>DB: Deduplicate and finalize or release
    Widget->>API: Read authorized status
```

Shopify Storefront routing is bound to one explicitly configured test tenant. Stripe similarly targets one standalone tenant and is disabled on the Shopify-bound tenant. No checkout provider is a model tool. Provider creation calls happen after database transactions commit. The Stripe recovery command handles durable reserved and pending attempts. An ambiguous Shopify write does not retry automatically. Support creates a captured local notification and an inbox entry in one transaction. Owner analytics use tenant-filtered aggregates over recorded events.

## Phase 4A

The [business agent design](agent-design.md) documents the separate read-only graph, tooling and trust boundaries. The original customer graph, tools and sessions remain in place. The business graph shares verified business records through bounded read services. The [Phase 4A plan](phase-4a-plan.md) defines the acceptance gate.

## Phase 4B execution and notifications

```mermaid
sequenceDiagram
    Owner->>Graph: Request a supported correction
    Graph->>Database: Save immutable proposal
    Owner->>Approval API: Approve exact proposal ID
    Approval API->>Database: Lock proposal, active membership and target version
    Database->>Database: Apply exact change and append audit
    Database->>Job queue: Enqueue committed inventory event
    Worker->>Job queue: Claim due work
    Worker->>Database: Verify recipient and preferences
    Worker->>Inbox: Commit deduplicated notice
    Worker->>Local outbox: Capture optional authorized copy
```
