# Engineering instructions

Use the current phase requirements and preserve Phase 1 behavior and record conflicts in docs/progress.md. Keep the FastAPI modular monolith, shared iframe widget, and independent demos. Scope all persistence queries by server-resolved tenant and session. Keep tools typed and tenant-authorized. Phase 2 tools may mutate only the authenticated session cart or prepare a quote. Final confirmation belongs to the explicit customer API action and is never a model tool. Render product facts from verified records. Keep secrets server-side and avoid customer content in logs. Pair each feature with tests and record actual verification in the progress log. Use fictional data and local infrastructure.

## Phase 3A boundaries

Reuse the owner provider and middleware for management. Keep owner credentials separate from customer sessions. Verify membership before reads or writes and keep staged content private. Treat imported data as untrusted and use the bounded extraction worker. Keep payments, external commerce, escalation and analytics outside the 3A gate until the product owner approves 3B.

## Phase 3B boundaries

Keep Shopify development-store handoff and Stripe standalone test checkout mutually exclusive per tenant. Preserve simulated orders and use only provider-verified events or reconciliation for test order finalization. Never retry a Shopify write with an ambiguous outcome automatically. Keep contact sharing explicitly consented and notifications local. Keep test and simulated reporting separate from actual revenue.

## Phase 4A gate

The business LangGraph is read-only. Keep its state and tools separate from customer state and tools. Do not add proposals, approvals, workers, alerts or notifications until the product owner approves Phase 4B.

## Phase 4B gate

Owner approved Phase 4B. Keep operational mutations behind explicit owner approval of an immutable proposal. Keep payment and fulfillment states separate. Use deterministic scheduling, authorized recipients and local capture only.
