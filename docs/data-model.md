# Phase 3A data model

```mermaid
erDiagram
  OWNER_IDENTITIES ||--o{ BUSINESS_MEMBERSHIPS : participates
  BUSINESSES ||--o{ BUSINESS_MEMBERSHIPS : authorizes
  BUSINESSES ||--o{ BUSINESS_DRAFTS : saves
  BUSINESSES ||--o{ BUSINESS_PUBLICATIONS : versions
  BUSINESSES ||--o{ BUSINESS_IMPORTS : stages
  BUSINESSES ||--o{ PRODUCTS : publishes
  BUSINESSES ||--o{ KNOWLEDGE_DOCUMENTS : publishes
  KNOWLEDGE_DOCUMENTS ||--o{ KNOWLEDGE_CHUNKS : indexes
  BUSINESSES ||--o{ CONVERSATIONS : scopes
```

The provider subject is the owner identity. No application password fields. Tenant membership is verified before selecting owner objects. Published settings occupy the existing customer business record and include registered origins. New owner businesses begin private. Drafts and revision history are tenant scoped. Staged imports are private and have bounded checksummed payloads. Product and knowledge publication uses the existing catalogue and document/chunk models.

## Revision and import behavior

Migration 0004 adds identity and membership and defaults existing business rows to published. Migration 0005 adds current drafts and immutable publication history. Migration 0006 adds durable owner import rows and owner-only catalogue and knowledge write policies. The runtime applies tenant and owner identity settings for each protected transaction. Customers use the existing published business projection.

The owner draft preview can read approved catalogue and knowledge through existing tools. It creates no customer session and has no commerce context. Configuration revert publishes a new copy of the selected historical revision. Imports are independently approved and are not reverted by configuration rollback.

## Phase 3B tables

Migrations 0007 to 0010 add session-scoped Shopify cart operation records, Stripe test attempts and signed-event deduplication, support requests and captured mail, explicit outcomes, and simulated checkout starts. Stripe attempt snapshots hold the exact quote and provider creation parameters. Inventory and pickup counters include active holds. Confirmed test receipts also use the existing order and immutable line tables. Simulated and Stripe test status are separate projections. Signed-event recovery maps an opaque attempt UUID to its scope through a restricted database routine. Reporting tables expose only scoped aggregate routes to owners.

## Phase 4A owner history

```mermaid
erDiagram
  BUSINESS_MEMBERSHIPS ||--o{ OWNER_CONVERSATIONS : authorizes
  OWNER_CONVERSATIONS ||--o{ OWNER_MESSAGES : contains
  BUSINESSES ||--o{ ORDERS : records
  BUSINESSES ||--o{ CONVERSATIONS : scopes_customer
```

Migration 0011 adds actor-bound owner conversations and messages. The existing customer session tables retain their schema. The migration adds a tenant- and membership-scoped read policy for order items used by product ranking. Archive preserves data, hides the thread and rejects subsequent reads and writes. Local history is retained until the database operator removes it according to local retention needs.

## Phase 4B records

Migration 0012 adds actor-private immutable proposals and append-only terminal decision audit records. Inventory reuses its row version. Fulfillment is separate from the payment snapshot with its own version. Support status changes increment a version even when initiated through the existing management API.

Migration 0013 adds one revisioned automation rule binding per tenant, durable scheduled and inventory event jobs, inventory breach episodes, actor-private notifications, and local delivery capture records. The notification event key deduplicates delivery. The worker commits job results and inbox updates in one transaction. A process exit releases the transaction advisory lock and rolls back uncommitted work.
