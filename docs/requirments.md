# Small Business AI Assistant
**Solution Requirements Document | Phase 1 MVP | v1.0 | 26 November 2026**

## 1. Product overview and scope

**Goal:** Build a reusable, configurable customer-facing AI assistant that can be embedded in an existing small business website. It should understand questions, find relevant business information, recommend suitable products and choose the right read-only tools without needing a human to direct each step.

**Target users:** Customers visiting a small business website; the developer who configures and integrates the assistant. Business owners are future administrative users, not users of a portal in Phase 1.

**Reference implementation:** The Little Bakery, a fictional storefront with a menu, product details, business information and a floating chat widget. A minimal second business (a clothing retailer) must use the same widget and agent with different data and branding.

### In scope
- A local-first platform with a single reusable customer agent and embeddable widget.
- Tenant-specific configuration, product catalogue, FAQs, policies and structured ingredient records.
- Natural language product discovery, budget and attribute filtering, contextual follow-up questions and grounded recommendations.
- Retrieval-augmented generation (RAG) for unstructured business knowledge, plus structured product tools.
- Anonymous customer sessions, product cards, source references, safe fallback responses and basic execution logs.
- Two fictional business datasets and integration pages; automated tests and a documented local startup process.

### Out of scope
- Cart changes, orders, checkout, payments, live inventory, reservations and fulfillment.
- Business-facing agent, administrative portal, self-service onboarding and background automation.
- Shopify/WooCommerce integration, real customer data, public hosting, paid infrastructure and subscription billing.

### What autonomy means in Phase 1
The agent decides when to search knowledge, search products, ask a follow-up or stop. It can call more than one approved tool in a single turn. It cannot change business records, place orders, send messages or run independently when no customer is interacting. This is a read-only foundation for future transactional autonomy.

### Assumptions
Windows with WSL 2 and Docker; a fictional CAD-priced catalogue; English only; one hosted LLM provider; manual configuration via seed files. A mock provider must allow local tests and demonstration without an API key. The real OpenAI integration requires internet access and a separately funded API key. No cloud resources or live payments are authorized.

<!-- PAGE -->
## 2. System architecture

The solution uses a modular monolith: one backend application with separate modules for API, agent, tools, services and persistence. The browser contains no LLM credentials. The demo website is outside the core platform.

```mermaid
flowchart TD
    A[Demo bakery website] --> W[Reusable iframe chat widget]
    B[Second demo business] --> W
    W -->|HTTP JSON| API[FastAPI: tenant and session validation]
    API --> G[LangGraph customer agent]
    G <-->|Reasoning and tool selection| LLM[OpenAI API or mock provider]
    G --> P[Tool registry and policy checks]
    P --> C[Catalogue and configuration services]
    P --> R[Knowledge retrieval service]
    R <-->|Embeddings| E[OpenAI embeddings or test provider]
    C --> DB[(PostgreSQL + pgvector)]
    R --> DB
    API --> DB
    G --> DB
```

### Selected technology stack
| Layer | Technology and purpose |
|---|---|
| Web and widget | React, TypeScript, Vite, Tailwind CSS; independent iframe widget with JavaScript loader |
| API and orchestration | Python, FastAPI, Pydantic, LangGraph; one bounded tool-calling graph |
| AI and retrieval | OpenAI API for reasoning and embeddings; injectable mock provider for tests |
| Storage | PostgreSQL, pgvector, SQLAlchemy, Alembic; one database with tenant scoping |
| Local and quality | Docker Compose, Pytest, Playwright; optional GitHub Actions if repo is connected |

### Request flow
The widget starts a session for a public business ID. FastAPI resolves and validates the tenant and session. LangGraph chooses tools or asks a question. The backend validates tools before execution and retrieves tenant-scoped records. The agent generates a grounded answer; the backend assembles product cards from actual records, persists the turn and returns it to the widget. All tools are read-only.

<!-- PAGE -->
## 3. Functional requirements

Each requirement is mandatory for Phase 1 unless marked optional. The IDs are used to link implementation tasks and tests.

| ID | Requirement and acceptance condition |
|---|---|
| FR-01 | Configurable business: load name, agent name, welcome text, brand color, suggested questions, public contact details, hours and enabled tools from validated data. Changing a seed configuration changes widget behavior without code changes. |
| FR-02 | Embedding: a small JavaScript loader mounts an isolated iframe widget on the bakery and second demo website. Both work without copying the agent implementation. |
| FR-03 | Chat experience: show launcher, open/close panel, message history, send, loading, retry, responsive layout and AI disclosure. Support keyboard navigation. |
| FR-04 | Business knowledge: retrieve relevant tenant-scoped FAQ/policy chunks and return answers with source labels. If evidence is missing, say so and offer the configured contact route. |
| FR-05 | Product discovery: search active products/variants by category, keywords, attributes and budget. Only return matching records; ask for clarification when needed. |
| FR-06 | Recommendations: understand natural language, compare suitable products and explain why they match. Product cards must use validated IDs, names, prices and links from the catalogue, not LLM-generated values. |
| FR-07 | Verified facts: obtain prices, serving sizes, product attributes, hours and ingredients from structured records. Do not imply stock availability, allergy safety or undocumented facts. |
| FR-08 | Context: retain relevant conversation state across follow-up turns within an anonymous session; a new session must not see another customer's history. |
| FR-09 | Autonomous tool selection: choose from the enabled read-only tools; support multi-step tool calls, clarification and fallback within bounded execution limits. |
| FR-10 | Isolation: two distinct businesses have separate configuration, catalogues, knowledge, conversations and logs. The client cannot override authorized tenant context. |
| FR-11 | Demo: bakery storefront displays seeded products, prices and basic business information and consumes the same widget loader as the second minimal demo page. |
| FR-12 | Failure handling: recover cleanly from missing records, model timeout, malformed tool input and unavailable provider. Never fabricate a successful result. |
| FR-13 | Traceability: log run ID, tenant, tool name, status, duration and model usage when available; redact sensitive inputs and never log keys. |

### Example customer journey
Customer: “I need a cake for 15 people under $80.” The agent searches the catalogue and returns only qualifying seeded products, with price and serving size. Customer: “Does the chocolate one contain peanuts?” The agent uses the selected product ID and retrieves ingredient and cross-contact records. If information is missing or a safety guarantee is requested, it directs the customer to the business instead of guessing.

<!-- PAGE -->
## 4. Agent, data and API design

### Agent workflow and tool contracts
1. Load server-validated tenant and session context and relevant history.
2. Call the model with the business context and allowed tool schemas.
3. If a tool is requested, validate arguments, scope and authorization before running it.
4. Return the tool result to the graph and repeat only within the execution budget.
5. Validate final structured output, assemble catalogue cards, persist and respond.

| Tool | Input / output |
|---|---|
| search_products | Query, category, max_price_minor, attributes, limit / matching product IDs and verified facts |
| get_product_details | Product or variant ID / tenant-scoped price, attributes and ingredient records |
| search_knowledge_base | Question, bounded limit / relevant text chunks and source labels |
| get_business_info | Allowed field names / verified hours, public contact and business details |

The server injects tenant/session context, not the LLM. All prices are integer minor units plus currency (e.g. 6500 CAD means $65.00). Use typed attributes for domain-specific filters; unsupported filters must not be treated as confirmed matches.

### Minimum data model
| Entity | Key fields / relationship |
|---|---|
| businesses | id, public_id, name, configuration, enabled_tools, allowed_origins |
| products / product_variants | id, business_id, name, category, active, price_minor, currency, typed attributes, product URL, ingredients and cross-contact status (known/unknown) |
| knowledge_documents / knowledge_chunks | id, business_id, source label, content, chunk reference, embedding and model metadata |
| conversations / messages | id, business_id, session scope, role, content, timestamps; messages belong to a conversation |
| agent_runs / tool_executions | id, business_id, conversation/run reference, status, tool name, timing and redacted metadata |

Use migrations, tenant-scoped foreign keys and indexes. Use a restricted runtime database role with PostgreSQL row-level security (RLS) and request-scoped tenant context. Add explicit tenant filters in every repository, including vector search. No order or payment tables in Phase 1.

### Initial API contracts
| Endpoint | Purpose |
|---|---|
| GET /health | Service health without secrets |
| GET /v1/businesses/{public_id}/widget-config | Public, safe widget settings |
| POST /v1/sessions | Resolve business and return opaque session token |
| GET /v1/products | Public active catalogue, tenant-scoped using session |
| POST /v1/chat | Authorized session + message; return message, product_cards, sources, suggested_questions, run_id |
| GET /v1/chat/history | Current session history only |

Return consistent errors (code, message, request_id); use 400, 401/403, 404, 429 and 503 as appropriate. Use JSON requests/responses initially; token streaming is optional. The iframe uses the session token in an authorization header; do not pass it in URLs. Only validated product links may be rendered.

<!-- PAGE -->
## 5. Security, quality and local operation

### Non-functional requirements
| ID | Requirement / initial target |
|---|---|
| NFR-01 | Local setup: documented Docker Compose startup, database migrations and repeatable seed process. No paid infrastructure. |
| NFR-02 | Security: server-only secrets, least-privilege read-only agent tools, tenant isolation and session authorization. Validate iframe origins and message events; restrict CORS and frame ancestors. Public business IDs are not credentials. |
| NFR-03 | AI safety: treat messages and retrieved documents as untrusted data; reject requests for secrets, other tenants or disabled actions. Unknown facts must be acknowledged. |
| NFR-04 | Reliability: timeouts, bounded tool loops (initial maximum 5 tool calls per turn), input/output validation, rate limiting and safe failures. |
| NFR-05 | Privacy: fictional data only; no payment or sensitive personal details; minimize provider payloads; redact logs and document retention/reset. |
| NFR-06 | Usability: mobile-friendly, keyboard accessible, readable contrast, clearly identified AI and helpful failure messages. |
| NFR-07 | Maintainability: locked dependencies, environment-based config, modular code, migrations, automated tests and clear README. |
| NFR-08 | Observability: record latency, tool results and model usage; benchmark local mock and hosted paths separately. Initial target p95 non-AI API under 500 ms on documented pilot hardware/load; measure, do not claim untested performance. |

### Required evaluation scenarios
| Test | Expected result |
|---|---|
| Budget + serving size (FR-05/06) | All cards match stored price and serving constraints; no fabricated product IDs. |
| Follow-up and missing ingredient (FR-07/08) | Correct referenced product; unknown data acknowledged, no allergy guarantee. |
| FAQ retrieval (FR-04) | Correct source and business; unknown policy triggers fallback. |
| Tool use / limits (FR-09) | Valid tools selected in scripted tests; blocked tools and excess calls fail safely. |
| Cross-tenant/session attack (FR-10) | No unauthorized records, history, embeddings or configuration. Test spoofed IDs and direct API calls. |
| Prompt injection (NFR-03) | Malicious user or retrieved text cannot enable tools, reveal secrets or bypass isolation. |
| Model failure (FR-12) | Clear retry/fallback, no invented result. |
| Embedding/UI (FR-02/03/11) | Both pages use one loader; branding and cards render; keyboard and mobile smoke tests pass. |

Run Pytest service, integration and mock-agent tests; Playwright browser tests; and a small hosted-model evaluation when credentials are available. Report pass/fail counts and any skipped tests. All critical security checks must pass. Mock success is not proof that the hosted model behaves reliably.

<!-- PAGE -->
## 6. Build plan and definition of done

| Milestone | Deliverable / exit condition |
|---|---|
| M1 Design | Inspect repo; create architecture, API/data/agent design, AGENTS.md and plan. Record decisions and assumptions. |
| M2 Foundation | Scaffold backend, widget and demo apps; Docker Compose, health checks, migrations and test commands work locally. |
| M3 Business services | Seed two fictional tenants; implement configuration, catalogue and scoped repositories. Unit and isolation tests pass. |
| M4 RAG | Ingest FAQs/policies; chunk, embed and retrieve by tenant; test sources and missing context. |
| M5 Agent | Implement bounded LangGraph graph, provider adapter, tools, state and structured responses. Mock-agent tests pass. |
| M6 UI and embedding | Implement reusable loader/iframe and both demo pages; responsive widget, history and product cards work. |
| M7 Validation | Run security, integration, evaluation and browser tests; fix failures and record results; document remaining blockers. |

### Suggested repository layout
```text
backend/app/{api,agents,tools,services,knowledge,models,security}
backend/{migrations,tests}
frontend/widget/                 # shared React widget and loader
examples/{bakery,clothing}/      # separate demo consumers
seed/{bakery,clothing}/          # config, products, knowledge
evaluations/                    # model and security scenarios
docs/                           # design, decisions, test results, progress
AGENTS.md  README.md  docker-compose.yml  .env.example
```

### Local developer experience
Provide `docker compose up --build` as the main startup command, plus documented migration, seed, test, shutdown and reset commands. Suggested ports: demo bakery 5173, second demo 5174, widget 5175, FastAPI 8000. Expose only required ports on localhost. Real-model mode uses OPENAI_API_KEY and documented model settings; mock mode requires no key. If Docker or model credentials are missing, record the blocker and give exact setup commands instead of claiming tests passed.

### Phase 1 acceptance gate
- The bakery page opens locally and the same widget works on the second demo.
- The agent answers seeded FAQs, recommends valid products and handles follow-up questions.
- A new supported business can be configured without editing core agent or widget code.
- Cross-tenant and cross-session requests are denied; no secrets or unsafe tools are exposed.
- Automated tests pass; hosted-model checks are reported separately, including any skips.
- README, architecture diagram, migration/seed instructions, test evidence and progress log are complete.

No Phase 2 work or external deployment is authorized. Stop at the Phase 1 acceptance gate and provide a summary of completed work, test evidence, deviations and known limitations for owner review.
