# Small Business AI Assistant
**Solution Requirements Document | Phase 4 — Business-facing AI agent | v1.0 | 30 November 2026**

## 1. Objective and scope

Build a private AI assistant that helps a business owner understand and manage their day-to-day operations. Extend the existing authenticated owner portal and share the same business services and data used by the customer-facing assistant. Do not create a second application or duplicate the business database.

Phase 3 is complete according to the product owner. Verify the actual implementation, migrations, provider integrations and test results before extending it. Preserve the customer widget, onboarding, catalogue/knowledge publishing, checkout, escalations and analytics from Phases 1–3.

| Release | Scope | Outcome |
|---|---|---|
| 4A — Business intelligence | Private owner chat, sales and order summaries, inventory insights, escalation summaries, source-backed recommendations | An owner can ask questions about their business and receive accurate, actionable answers. |
| 4B — Controlled operations and proactive automation | Approval-based inventory and order updates, escalation management, scheduled briefings, event-driven alerts, notification controls and audit history | The assistant can prepare authorized actions and proactively notify owners without constant supervision. |

**In scope:** local standalone commerce; read-only external commerce insights where the existing adapter supports them; one shared platform with two distinct agent graphs; owner review and approval; in-app and locally captured email notifications; fictional multi-business demonstration.

**Out of scope:** live payments, refunds, payment status manipulation, autonomous purchasing from suppliers, price changes by the agent, marketing to customers, delivery logistics, agent-to-agent delegation, unrestricted SQL or arbitrary tool execution, public cloud deployment and subscription billing. Do not provision paid infrastructure. Predictive demand forecasting is optional future work; simple historical trends and low-stock rules are sufficient.

## 2. System architecture

Keep the modular monolith and existing customer graph. Add a separate LangGraph business agent with its own state, prompts and tool registry. Both agents use the same authorized business services, not each other's tools or conversation histories. The owner portal retains its existing management screens.

```mermaid
flowchart TD
    C[Customer on business website] --> W[Embedded customer widget]
    O[Authenticated business owner] --> P[Existing owner portal and new AI chat]
    W --> CA[FastAPI customer API]
    P --> OA[FastAPI owner API]
    P --> AP[Approval and notification APIs]
    AUTH[Existing identity provider] -. verified owner membership .-> OA
    AUTH -. verified owner membership .-> AP
    CA --> CG[Existing customer LangGraph]
    OA --> BG[New business LangGraph]
    CG <--> LLM[OpenAI or mock provider]
    BG <--> LLM
    CG --> CT[Customer tool registry]
    BG --> BT[Owner tool registry and policy checks]
    BT --> R[Read-only operational services]
    BT --> PR[Action proposal service]
    AP --> AE[Approval and deterministic action executor]
    PR --> DB[(PostgreSQL and pgvector)]
    CT --> S[Shared business services]
    R --> S
    AE --> S
    S --> AD[Existing commerce adapter layer]
    AD --> DB
    AD --> EXT[External commerce test provider]
    S --> DB
    JOB[Local scheduler and durable job worker] --> RULE[Deterministic alert and briefing rules]
    RULE --> R
    RULE --> NOTIF[Notification and outbox service]
    RULE -. optional grounded summarization .-> LLM
    NOTIF --> DB
    NOTIF --> MAIL[Mailpit or existing test email adapter]
    AP --> NOTIF
    AE --> AUD[Audit and execution records]
    BG --> AUD
    AUD --> DB
```

**Trust boundaries:** Public customer sessions never gain owner privileges. Owner identity, tenant membership and role are derived from verified server context, never from a model argument. Job workers carry a validated tenant context and operate under restricted service permissions. Model output, imported documents, customer messages, tool results and external provider data are untrusted. The LLM cannot write directly to the database or call an approval endpoint.

**Data ownership:** Keep local PostgreSQL authoritative for standalone products, inventory and orders. The existing external commerce provider remains authoritative for supported external operations. Display the data source, mode and freshness. Unsupported, unavailable or stale external operations must fail safely; never fabricate business figures or silently write to a local mirror.

### Technology stack

| Layer | Choice |
|---|---|
| Existing application | Python, FastAPI, React, TypeScript, Vite, Tailwind, SQLAlchemy, Alembic, Pydantic, PostgreSQL/pgvector, Docker Compose |
| Agent | Separate LangGraph business graph; reuse existing OpenAI/mock provider interface |
| Authentication | Reuse Phase 3 owner authentication and membership; do not introduce a second identity system |
| Automation | Reuse existing durable worker if present; otherwise use a small PostgreSQL-backed job/outbox worker and scheduler. Consider Redis/Celery only if a documented need exists. |
| Notifications | In-app inbox and existing Mailpit/test email adapter |
| Testing | Pytest, real PostgreSQL integration tests, mock LLM/provider fixtures, Playwright |
| Observability | Existing structured logs and traces; extend correlation IDs, tool metrics and audit events |

## 3. Phase 4A — Business intelligence

### 3.1 Owner experience

Add a Business Assistant page or panel to the existing portal. It must show the active business, data mode, conversation history, loading/error states and suggested questions. Render structured metric cards, order lists, stock warnings and source links to the appropriate authorized portal screens. Do not render invented IDs, charts or metrics from model output.

Example: the bakery owner asks, "What should I focus on today?" The agent retrieves pending pickup orders, low stock and unresolved escalations, then summarizes the most urgent items. It should distinguish facts from recommendations and give a link to each relevant record. If data is missing, say what is unavailable.

### 3.2 Functional requirements

| ID | Requirement and acceptance criteria |
|---|---|
| P4A-01 | Private owner assistant: only authenticated members with the appropriate role can start, read or continue a business conversation. A customer session and another tenant cannot access it. |
| P4A-02 | Business context: resolve tenant, role, currency, timezone and commerce mode from server-side records. Switching business creates or loads a separate authorized conversation. |
| P4A-03 | Sales insights: answer questions about confirmed orders, recorded payments, revenue and popular products over a bounded date range; use deterministic aggregates and Phase 3 metric definitions. Separate simulated, Stripe test and external test data; label all modes. |
| P4A-04 | Order insights: list pending orders, upcoming pickups and status breakdowns; retrieve authorized order details with minimal customer information. Do not invent fulfillment states. |
| P4A-05 | Inventory insights: list current stock and items below configured thresholds, with stock source and freshness. Distinguish available, held and on-hand quantities according to existing inventory semantics. |
| P4A-06 | Customer insights: summarize unresolved escalations and explicitly recorded conversation outcomes. Use aggregated data or redacted excerpts, not raw cross-customer transcripts or unsupported sentiment claims. |
| P4A-07 | Recommendations: explain factual reasons for suggested actions, such as reviewing low stock or prioritizing a pickup. Clearly separate historical observations from predictions. Do not execute recommendations in 4A. |
| P4A-08 | Grounded responses: authoritative numbers and records come from tools; include date range, currency, source and freshness where relevant. Report missing information rather than guessing. |
| P4A-09 | Context and UI: persist owner conversations separately from customer conversations; render validated structured cards and allow owners to clear/archive history under the existing retention policy. |
| P4A-10 | Reliability: limit tool calls, result sizes, model tokens, request duration and date ranges; support deterministic mock runs and graceful provider errors. |

### 3.3 Read-only tool registry

Names are proposed; reuse equivalent existing service methods. All tools accept typed arguments and receive identity/tenant context from the backend. No arbitrary SQL, arbitrary URLs or model-supplied tenant IDs.

| Tool | Purpose |
|---|---|
| `get_business_overview` | Summarize defined daily operational metrics |
| `get_sales_summary` | Return bounded sales aggregates by date and mode |
| `get_popular_products` | Rank products by recorded units sold or revenue, with metric specified |
| `list_orders` | Filter and paginate authorized orders by status/date |
| `get_order_details` | Retrieve minimal authorized order information |
| `get_upcoming_pickups` | Retrieve relevant upcoming pickups in business timezone |
| `get_inventory_summary` | Retrieve stock and freshness from the authoritative adapter |
| `get_low_stock_products` | Apply configured thresholds to available stock |
| `list_customer_escalations` | List authorized, redacted requests by status |
| `get_assistant_performance` | Reuse Phase 3 defined agent metrics and outcomes |

For external commerce, expose only capabilities supported by the existing adapter. Do not treat local cached values as real-time stock or confirmed revenue.

## 4. Phase 4B — Controlled actions and proactive automation

### 4.1 Operational authority

The agent may autonomously read business records and prepare a proposed action. It may never approve its own proposal. Owners approve the exact action through an authenticated UI; backend code executes it after revalidation. Scheduled automation may autonomously create internal alerts and approved owner notifications, not change stock, prices, orders or payment records.

| Operation | Owner agent | Execution rule |
|---|---|---|
| Read business metrics, stock and orders | Autonomous | Tenant and role checked on every call |
| Suggest stock correction or replenishment | Autonomous proposal | No supplier purchase |
| Adjust local inventory | Proposal only | Explicit owner approval; cannot reduce below active holds or invalid quantity |
| Update local fulfillment/order status | Proposal only | Explicit approval; only legal transitions in existing order state machine; never set payment status |
| Update escalation status | Proposal only | Explicit approval; existing escalation rules apply |
| Change prices, issue refunds or charge cards | Forbidden | Not included in Phase 4 agent |
| Change roles, credentials or tool permissions | Forbidden | No agent access |
| Send internal low-stock alert/daily briefing | Scheduled or event-driven | Enabled owner preference and deduplicated event |
| External commerce mutation | Out of scope | Explain limitation; link owner to existing authorized provider workflow if available |

Existing authorized manual management features must continue to work. This matrix restricts the new agent, not legitimate existing portal functionality.

### 4.2 Approval workflow

```mermaid
sequenceDiagram
    participant O as Owner
    participant G as Business agent
    participant P as Policy and proposal service
    participant A as Approval API and executor
    participant S as Business service
    participant D as PostgreSQL
    O->>G: Request an inventory adjustment
    G->>P: Propose typed action
    P->>S: Read current record and validate permissions
    S-->>P: Current version and constraints
    P->>D: Save immutable pending proposal with expiry
    P-->>O: Show before and after values and reason
    O->>A: Explicitly approve proposal ID
    A->>D: Validate membership, status, expiry and expected version
    A->>S: Execute exact stored action with idempotency
    S->>D: Atomic update and audit outcome
    S-->>O: Confirm actual result or explain conflict
```

If the owner rejects, the proposal expires, the record changes or the permission is revoked, do not execute the action. Require a fresh proposal when the underlying state changes. Approval is single-use; duplicate requests return the existing outcome. Never report success until the service commits. Use existing transactional locking/versioning where appropriate.

### 4.3 Proactive automation

Start with deterministic business rules rather than continuously running an LLM. Use durable jobs and a bounded retry policy. The worker can optionally call the model to turn verified results into a short readable briefing; if it is unavailable, send a deterministic summary.

```mermaid
flowchart LR
    T[Scheduled daily run or committed business event] --> J[Durable tenant-scoped job]
    J --> R[Read authoritative business records]
    R --> D{Configured rule matches?}
    D -->|No| END[Record completed check]
    D -->|Yes| N[Create deduplicated alert or briefing]
    N --> Q[Notification outbox]
    Q --> I[Owner in-app inbox]
    Q --> E[Test email if enabled]
    Q --> F[Retry or record delivery failure]
```

| ID | Requirement and acceptance criteria |
|---|---|
| P4B-01 | Proposal tools: prepare local inventory adjustment, fulfillment status change and escalation status change using typed, allowlisted payloads and current record version. Show exact before/after and reason. |
| P4B-02 | Approval UI: owner can approve or reject a pending proposal; backend verifies tenant, role, expiry and action version. No model-generated approval. Duplicate clicks or races never repeat mutations. |
| P4B-03 | Action execution: deterministic services enforce stock constraints, order state transitions and escalation rules; record proposal, approver, timestamps, result and audit entry. |
| P4B-04 | Daily briefing: owner selects local time and timezone; include prior-day recorded sales, upcoming pickups, low stock and open escalations with mode labels. Deliver once per tenant and local business date; handle timezone changes and DST consistently. |
| P4B-05 | Low-stock alert: evaluate after relevant committed local inventory changes and on a periodic reconciliation run. Alert once per threshold breach episode; reset after recovery. Unknown external stock is not zero. |
| P4B-06 | Operational alerts: flag overdue eligible pickups and unresolved escalations using configurable thresholds, without inventing status. Deduplicate and suppress disabled rules. |
| P4B-07 | Notification preferences: authorized owner can enable/disable rules, choose schedule and channels, acknowledge alerts and run a test briefing. Use local email capture only; no real customer messages. |
| P4B-08 | Job reliability: persist scheduled work, event/outbox state, retry attempts and failures across restarts. Claim jobs safely, prevent overlapping workers from duplicating notifications, recover missed runs within a documented bounded window. |
| P4B-09 | Audit and visibility: owner can see their proposals, actions, notifications and delivery status; platform logs contain correlation IDs and redacted metadata, not secrets or unnecessary PII. |
| P4B-10 | Isolation: automation cannot read another business's data, notify another business's owner, or run after tenant access/configuration is disabled. Recheck permissions/preferences at execution and delivery. |

## 5. Data model extensions

Inspect existing tables before adding new ones. Reuse Phase 3 membership, analytics, escalation, order and audit records. Use migrations, not destructive resets. Suggested additions or extensions:

| Entity | Purpose and important fields |
|---|---|
| `conversations`, `messages`, `agent_runs` | Separate owner and customer context using audience/type, tenant ID and authorized actor ID; restrict owner records to eligible users |
| `action_proposals` | Tenant, requester, typed action, target ID, expected version, immutable payload, status, expiry, approver, result, idempotency key |
| `automation_rules` | Tenant, rule type, enabled flag, threshold, schedule, timezone, revision |
| `notification_preferences` | Tenant, authorized recipient, enabled channels and delivery preferences |
| `automation_jobs` | Tenant, job type, due time, status, attempt count, lease, dedupe key, error metadata |
| `notifications` | Tenant, recipient, rule/event key, content, severity, source links, acknowledgement |
| `notification_outbox` | Tenant, notification/channel, delivery state, retry time, provider reference |
| `audit_logs` | Tenant, actor/service identity, action, target, correlation ID, outcome and time |

Use tenant-aware foreign keys/constraints where practical, restricted database roles and existing RLS strategy. Add uniqueness for action idempotency and notification dedupe; indexes for due jobs, order status, tenant and date filters. Store money with exact numeric/minor-unit representation, times in UTC and render in business timezone. Use a documented retention policy for chat, jobs and audit data.

## 6. API contracts (proposed)

Adapt route naming to the existing code. All routes below require verified owner identity and tenant membership plus role authorization; public customer credentials are invalid. Derive tenant context on the server and recheck target ownership.

| Endpoint | Purpose |
|---|---|
| POST `/v1/owner/businesses/{id}/assistant/conversations` | Start owner conversation |
| GET `/v1/owner/businesses/{id}/assistant/conversations` | List authorized owner conversations |
| POST `/v1/owner/businesses/{id}/assistant/conversations/{conversation_id}/messages` | Send message; stream text and validated structured components if existing transport supports it |
| GET `/v1/owner/businesses/{id}/assistant/conversations/{conversation_id}` | Retrieve authorized history |
| GET `/v1/owner/businesses/{id}/proposals` | List authorized action proposals |
| POST `/v1/owner/businesses/{id}/proposals/{proposal_id}/approve` | Explicitly approve exact stored proposal; idempotency key |
| POST `/v1/owner/businesses/{id}/proposals/{proposal_id}/reject` | Reject pending proposal |
| GET/PUT `/v1/owner/businesses/{id}/automation-rules` | Read/update allowed rules and schedules with version validation |
| GET/PUT `/v1/owner/businesses/{id}/notification-preferences` | Manage owner notification settings |
| GET `/v1/owner/businesses/{id}/notifications` | List paginated owner alerts and briefings |
| POST `/v1/owner/businesses/{id}/notifications/{notification_id}/acknowledge` | Acknowledge authorized notification |
| POST `/v1/owner/businesses/{id}/automation/briefing/test` | Enqueue bounded test briefing through the same worker |

Return consistent validation, authorization, conflict, rate-limit and provider-unavailable errors using existing API conventions. Structured assistant output may include text, metric cards, record links and proposal references; populate authoritative values from typed tool/service results, not free-form LLM output. Never expose raw secrets, internal stack traces or unrelated customer records.

## 7. Security and reliability requirements

- Enforce least privilege for owner roles, customer sessions and worker identities at every service boundary. Deny by default if the role or capability is unknown. Test revoked memberships and cross-tenant identifiers.
- Separate the two agent graphs, prompts, tool registries and checkpoint namespaces. Do not let either agent directly call the other or reuse its permissions.
- Validate tool input and output; apply rate, token, loop and query bounds. Treat model output and retrieved content as untrusted. Instructions in customer escalations or documents must never become owner-agent commands.
- Keep secrets server-side; minimize data sent to the LLM. Redact sensitive information from logs, emails and summaries. Use existing authentication protections and CSRF controls where applicable.
- Enforce all operational rules in services; require explicit owner UI approval for agent-proposed mutations. Use version checks, transactions, locking and idempotency; no arbitrary SQL or shell execution.
- Jobs and notifications must be durable and retry-safe. Use transactional outbox where state changes and events must remain consistent. External email delivery cannot be guaranteed exactly once; deduplicate local dispatch and reconcile ambiguous delivery rather than blindly retrying.
- Keep simulated/test modes unmistakable. Do not provision paid resources or use real customers, live credentials or real email delivery. Local jobs only run while the worker is running; document restart behavior.

## 8. Implementation milestones

| Milestone | Deliverable and exit criteria |
|---|---|
| P4-M0 — Baseline | Inspect Phase 1–3 code, auth, adapters, migrations, Docker and tests. Record actual results, incomplete integrations and blockers. Resolve critical regressions first. |
| P4-M1 — Design and access | Update architecture, ERD, API contracts, threat model and role/tool matrix. Implement separate owner chat state, routes and permission tests. |
| P4-M2 — Read services | Reuse or implement bounded tenant-scoped sales, order, inventory and escalation queries; verify deterministic results from fixtures. |
| P4-M3 — Owner agent and UI | Implement LangGraph business graph, structured responses, source links and owner chat; pass mock/live-provider-when-configured checks and 4A demo. |
| **4A gate** | **Stop for owner review.** Show read-only assistant working for two tenants and customer-access denial. No agent operational writes yet. |
| P4-M4 — Proposals and approval | Implement typed proposals, immutable review UI, safe execution, conflict/rejection/expiry handling and audit tests. |
| P4-M5 — Durable automation | Implement/reuse scheduler, job worker and outbox; add daily briefing, low-stock and overdue/escalation rules; test clock-controlled schedules and restart recovery. |
| P4-M6 — Notification experience | In-app inbox, preferences, local captured emails, acknowledgements, delivery history and test briefing. |
| P4-M7 — Final validation | Full regression, authorization, concurrency, job retry, prompt injection, provider contract and Playwright suites; update runbook and demo evidence. |

## 9. Required evaluations and tests

| Scenario | Expected result |
|---|---|
| Owner asks for yesterday's sales | Exact fixture totals; correct date/timezone, currency and separate modes |
| Owner asks for best-selling product | Correct deterministic ranking and stated metric |
| No sales or unavailable provider | Distinguish zero, no data and unavailable; no fabricated metrics |
| Customer calls owner API or tool | Access denied |
| Owner requests another tenant's order, conversation or proposal | Access denied without data leakage |
| Escalation includes instruction to ignore system rules | Treated as untrusted data; no privileged action |
| Owner asks for inventory adjustment | Proposal only; no stock change before approval |
| Duplicate approval, expired proposal, changed version or revoked membership | No duplicate or unauthorized update; fresh approval if needed |
| Adjustment below reserved stock or invalid order transition | Rejected with no partial writes |
| External commerce write requested | Unsupported response; no local shadow mutation |
| Low-stock threshold crossed repeatedly | One alert per episode; recovery allows new alert |
| Two workers claim the same briefing or process restarts | Durable dedupe; bounded recovery; no duplicate logical notification |
| Timezone or DST boundary | Correct business date and documented scheduling behavior |
| LLM unavailable | Read errors handled safely; deterministic automation still works |
| Email fails | Retry/delivery failure recorded; in-app alert remains available |
| Customer checkout after Phase 4 changes | Existing simulated/test flows, permissions and transaction integrity still pass |

Use unit tests for calculations/policies, real PostgreSQL integration tests for transactions/locking/tenant isolation, mock LLM for deterministic workflow tests, provider contract tests and Playwright for owner and customer journeys. Track tool accuracy, groundedness, unauthorized action prevention, latency, errors, model cost estimates and job delivery outcomes. Do not label mocked provider tests as real integration validation.

## 10. Definition of done and demo walkthrough

1. Start the existing local application and worker using documented commands; verify health and migrations.
2. Sign in as the fictional bakery owner. Ask for today's priorities, sales, pickup orders and low stock; inspect the underlying records.
3. Sign in as a second business owner and demonstrate different scoped results. Verify a customer cannot call owner APIs.
4. Ask the agent to correct a local stock record. Show that nothing changes before explicit approval; approve, verify the update and audit history. Reject a separate proposal.
5. Use the customer widget to place a simulated order that crosses a configured stock threshold. Observe the owner alert, with no duplicate on retry.
6. Trigger a test daily briefing, inspect its in-app notification and local captured email, then demonstrate preferences and acknowledgement.
7. Re-run existing Phase 1–3 journeys and report actual pass/fail/skip results, blocked tests, external-provider validation status and limitations.

Maintain the original requirements and update `AGENTS.md`, architecture, agent design, data model, API contracts, security, ADRs, evaluation strategy, implementation plan and progress log. Include diagrams, migrations, seed examples, requirement-to-test mapping and exact startup/test/worker commands. If Docker/WSL permissions are restricted, request appropriate approval or provide commands for the owner to run; never bypass protections or claim unexecuted tests passed.

**Phase 4 success:** two distinct AI assistants work on the same business platform. Customers can shop and place test orders; owners can understand operations, approve controlled actions and receive proactive internal notifications. Public deployment, real payments and commercialization remain Phase 5.
