# Phase 3A trust boundaries

- Owner identities come from configured Supabase Auth. Validate bearer tokens through the trusted provider, then verify configured issuer, audience, expiry and subject. Owner management fails closed when authentication is unavailable. Customer session tokens are separate.
- Verify membership on every management operation. RLS combines tenant and owner context. Public reads see only active publications. Bootstrap creation is one transaction and one tightly scoped database routine.
- Preview receives draft settings only through authenticated owner endpoints. The loader and iframe exchange no owner token. Verify source, origin and message type and serve an explicit frame-ancestors policy.
- Treat source text as untrusted content. Use typed facts for catalogue pricing and keep unapproved content outside retrieval. URL extraction requires public IP validation, pinned connections, redirect revalidation, time and byte bounds. File ingestion requires bounded parsing and plain text output.
- Record request and publication metadata without credentials or customer text. Test foreign owner/customer bearer access, public draft leakage, invalid imports and denied capabilities.

## Phase 3B controls

- Each provider connection is opt-in and bound to one tenant. Shopify credentials are server-side and checkout is limited to the configured Shopify hostname. Unknown remote writes are not automatically replayed.
- Stripe accepts test keys and test Checkout Sessions only. Signed events are checked against the raw HTTP bytes and a bounded timestamp, then retrieved under the configured test account. Finalization compares attempt ID, currency, total, mode, provider binding and expiry. No payment card data enters application persistence.
- Stripe uncertain states preserve the hold. Provider-confirmed expired and unpaid sessions release capacity transactionally. Test receipts and simulated orders use different statuses.
- Support enforces consent before persistence. Contact sharing requires an independent opt-in. Captured notifications contain an inbox reminder and omit customer contact and summary.
- Owner inbox and analytics verify membership per request. Reporting keeps unknown outcomes explicit and excludes Shopify checkout from local sales totals.

## Phase 4A trust boundaries

The verified owner bearer and active membership resolve tenant and actor on every request. Private owner history requires both values in RLS and explicit SQL filters. The business graph has a distinct bounded read registry. No owner or customer graph delegation occurs. No write, proposal, approval or automation tool exists in this graph. The hosted planner receives a bounded question with common email and phone patterns redacted, plus the previous structured tool intent. No report rows, support messages, contacts, customer transcripts or credentials are sent to the model. The model cannot choose endpoints, SQL or tenant scope.

## Phase 4B trust boundaries

The business graph may prepare a typed action from an explicit owner request. Proposal review and execution use a separate API path with current owner membership, a locked target, a compared version and expiry. The application writes the terminal outcome and an append-only record in the same transaction.

The separate automation PostgreSQL login can read scoped operational records, maintain its queue and write inbox and local capture records. It has no grant to update stock, payment or fulfillment. Dispatch rechecks the active recipient and delivery rule. Outbox and retry logs contain identifiers and error classes. Notification bodies omit customer contact and transcripts.
