# Phase 3B implementation and acceptance

The product owner approved Phase 3B after reporting that Phase 3A works. Preserve both simulated storefronts and the owner onboarding path.

| Milestone | Implementation and test gate |
| --- | --- |
| P3-M5 | Typed local and Shopify adapters, tenant routing, Shopify catalogue, cart and hosted handoff, capability and fake-provider tests |
| P3-M6 | Separate local-only Stripe test coordinator with atomic holds, signed events and reconciliation |
| P3-M7 | Consent-based support request, owner inbox and local captured notification |
| P3-M8 | Documented SQL metrics and tenant-scoped owner dashboard |
| P3-M9 | Preserve all prior flows, verify native concurrency and report actual provider results separately |

## Provider boundaries

```mermaid
flowchart LR
    Session[Verified customer session] --> Commerce[Commerce router]
    Commerce -->|Default| Local[PostgreSQL simulated commerce]
    Commerce -->|Explicit test connection| External[Shopify Storefront]
    External --> Handoff[Shopify hosted checkout]
    Local -. later milestone .-> Test[Stripe hosted test checkout]
```

Shopify Storefront API version 2026-10 exposes catalogue, variant availability, cart creation and a hosted checkout URL. Shopify owns external pricing and checkout. This path does not map Shopify orders to local customer sessions. Local pickup, options and order reads are limited to the local adapter. Configuration selects a single fictional test tenant, with its Storefront credential supplied server-side. All other tenants continue through local commerce. API calls use a fixed shop host, fixed document strings and GraphQL variables. A remote write with an ambiguous result is recorded as pending and never replayed automatically.

References: [Shopify Storefront cart workflow](https://shopify.dev/docs/storefronts/headless/building-with-the-storefront-api/cart/manage), [API versions](https://shopify.dev/docs/api/storefront/unstable/queries/publicApiVersions).
