# Phase 4A owner agent

```mermaid
flowchart LR
    OwnerPortal --> OwnerAPI[Owner identity and membership]
    OwnerAPI --> BusinessGraph[Private business LangGraph]
    BusinessGraph --> Plan[Bounded read plan]
    Plan --> Reports[Deterministic operational reads]
    Reports --> Records[(Shared PostgreSQL)]
    BusinessGraph --> OwnerHistory[(Private owner history)]
    CustomerWidget --> CustomerGraph[Existing customer LangGraph]
    CustomerGraph --> Records
```

```mermaid
sequenceDiagram
    Owner->>API: Ask within an owned conversation
    API->>Database: Verify membership, actor and conversation scope
    API->>Graph: Pass question and prior structured intent
    Graph->>Provider: Select approved read tools
    Graph->>Database: Run tenant-filtered operational queries
    Graph-->>API: Return validated cards and deterministic guidance
    API->>Database: Store the owner turn and tool names atomically
```

| Capability | Customer graph | Business graph | Owner API |
| --- | --- | --- | --- |
| Customer commerce and knowledge | Existing behavior | No delegation | Existing portal controls |
| Read operations and aggregate metrics | Denied | Approved tools for active owner membership | Owner-only |
| Store private owner history | Denied | Structured answer only | Own actor and tenant |
| Mutations, approvals, jobs and notifications | Existing customer scope only | Denied | Phase 4B pending |

Hosted OpenAI selects from a typed read plan. It receives the owner question and sanitized prior tool intent. The database results, customer records, contacts and support summaries stay out of the prompt. Local templates and typed cards render measurements, links and unavailable states. The deterministic planner is also the fallback if the hosted provider fails.

## ADR 005 Owner history and unsupported data

Separate owner tables avoid changing customer session keys or granting cross-audience access. RLS requires the selected tenant, the verified actor and active membership. Archive hides the thread and prevents further writes. Owner history shares the existing local database retention environment.

Existing confirmed orders prove recorded order/payment mode and scheduled pickup. They carry no fulfillment lifecycle. Upcoming pickups are scheduled records and pending payment attempts are separate. Shopify exposes sellability but lacks a verified owner order, sales, pickup or exact stock read. These capabilities report unavailable. Available local inventory already excludes holds. Only provable active holds are shown, and physical on-hand count is unavailable. Low stock defaults to 3 units or the saved owner threshold.

## Phase 4B proposal tool

The planning node recognizes explicit stock, fulfillment and escalation requests using typed commands. The hosted model still selects only read reports. It receives no execution, approval or scheduling capability. The graph can save a pending proposal for its current owner and tenant. Only the separate approval handler can execute it. Approval stores the terminal outcome and audit atomically.

Legacy orders enter the supported lifecycle as untracked. An owner may record ready and then collected for a confirmed local pickup. The earlier payment state stays authoritative for payment-specific questions.
