# Phase 1 progress

## 1. Repository and environment

Inspected the folder, original requirements Markdown and authoritative Word document. The project initially contained the docs directory and no Git metadata. Node and Git were available. Docker and WSL were unavailable. The bundled Python 3.12 runtime and a temporary npm installation enabled local checks.

## 2. Architecture and plan

Added `AGENTS.md`, the twelve-step implementation plan, data design, API contracts and Mermaid diagrams. The Word document groups the same scope into seven milestones. No scope conflict was identified.

## 3. Scaffold

Added FastAPI, Alembic, Vite, React, Tailwind, local Docker Compose, a readiness endpoint and a health test. The Compose startup could not be exercised on this host. Native frontend builds and the health test ran locally.

## 4. Business configuration and isolation

Added Pydantic contracts, a restricted database role, composite relationships, RLS, explicit tenant filters, digest-based anonymous sessions and per-conversation history. Verified spoofed business selectors and new-session isolation with the integration suite.

## 5. Bakery data

Added the fictional bakery catalogue, structured product attributes, ingredient and cross-contact fields, pickup FAQ and policies. Seed validation checks prices, product links, allowed origins and tool names. Repeat seeding completed successfully.

## 6. Retrieval

Added keyword, category, budget and typed attribute filtering. Knowledge ingestion embeds chunks and stores source references and embedding model metadata. The retrieval queries use exact pgvector cosine distance within the tenant. Verified known FAQs and mock fallback behavior.

## 7. Agent

Added bounded LangGraph selection and execution, OpenAI and deterministic mock adapters, typed tool schemas, grounded rendering, session context, rate limiting and redacted execution records. Verified follow-ups, malformed and disabled tools, tool limits and mock provider failures.

## 8. Widget

Implemented the shared loader and isolated iframe, allowed-origin handshake, per-tenant frame policy, accessible chat controls, history, retry, suggestions, cards and source labels. TypeScript and production asset compilation passed.

## 9. Bakery example

Implemented a separate bakery storefront backed by the seeded catalogue, with product detail anchors, opening hours, contact and the shared widget loader.

## 10. Second business

Added Cedar & Cloth with different branding, products, attributes and return and care policies. The second storefront uses the same loader, API and agent. Verified distinct catalogues and RAG sources in the integration suite.

## 11. Regression coverage

Added Pytest contract, catalogue, agent and PostgreSQL integration tests, Playwright browser journeys, and a live check for recommendations, follow-up, FAQ retrieval and catalogue latency. The fixture suite uses deterministic model decisions.

## 12. Acceptance validation

Windows Application Control prevented initialization of native PostgreSQL by blocking a DLL. A temporary [PGlite TCP server](https://pglite.dev/docs/pglite-socket) with pgvector enabled local verification of the migrations, repeat seeding, runtime RLS access, API and frontend. PGlite is a validation dependency outside the project. Its single PostgreSQL connection required clearing prepared statements between independent validation processes.

Docker Compose startup remains unverified. The OpenAI evaluation is skipped because no API key was available. The default mock runs locally without hosted services.

### Final test evidence

| Check | Result |
| --- | --- |
| Alembic migration and repeat seeding | Passed on local PostgreSQL WASM with pgvector |
| Pytest, mock mode with database integration enabled | 16 passed, 0 skipped |
| Playwright Chromium | 3 passed, covering bakery recommendations and history, clothing on mobile with keyboard, and the tenant frame policy |
| TypeScript and Vite | Typecheck passed. Widget and both storefront builds succeeded |
| Mock live evaluation | Budget and serving constraints, contextual ingredient follow-up, and seeded pickup FAQ passed |
| Catalogue latency | 31.6 ms p95 over 50 serial IPv4 loopback GETs on the Windows x64 Intel host. Recommendation, follow-up and FAQ took 0.14 s total |
| Dependency checks | npm audit reported zero vulnerabilities. PyPI reported zero active advisories for the 62 Python pins |
| Docker Compose runtime | Pending. Compose YAML parsed and startup dependency conditions were checked |
| Hosted OpenAI evaluation and latency | Skipped. No key was available |

Initial browser checks identified shared Vite dependency-cache reloads and an iframe sandbox restriction on form submission. Separate Vite caches and explicit keyboard and button submission fixed the failures. The final browser run passed with the restricted iframe.

The Phase 1 acceptance gate remains open for the Docker Compose startup check. The benchmark describes the temporary local mock validation environment.

## Environment reassessment

Docker Desktop 4.100.1 showed its engine running. The Ubuntu desktop terminal showed a successful `docker run --rm hello-world`, including an image pull and container execution. Windows WSL reported version 3.0.5.0 and kernel 6.18.58.1-1. The Codex shell was denied access when listing or entering distributions, so the Ubuntu distribution mode and Ubuntu Git and Compose versions still need confirmation.

The installed Docker Windows client 29.9.3 ran from its full path. Compose v5.7.1 accepted the project configuration and resolved the db, setup, api and web services. The shell was denied access to the Docker Desktop Linux engine named pipe. Windows Git 2.56.0 worked and reported that the project directory has no Git metadata.

The container configuration already supplies Python 3.12, Node.js 22 with npm, PostgreSQL 16 and pgvector. Setup applies migrations and seeds the existing demo design. PostgreSQL uses a named volume and has no host port. The application services expose localhost ports. The Windows source directory is suitable for the current build-context workflow. A Linux-side checkout becomes more useful if development adds Linux bind mounts and live file watching.

The next milestone is the remaining Docker Compose acceptance run, using the Windows project from Ubuntu. Start the stack, verify the one-shot setup and API health, run Pytest with database integration and exercise both storefronts in Playwright. Keep the existing volume and use mock provider mode for this run.

## Phase 2 baseline and design

P2-M0: Compose configuration validated. The Docker engine pipe remains denied from the Codex shell. Against the running Docker API and web services, the live mock recommendation, follow-up and FAQ checks passed, as did all three Phase 1 Playwright tests. Catalogue p95 was 30.6 ms over 50 serial requests. Local Pytest passed 14 and skipped two requiring database access. The operator reported successful Docker setup and backend checks previously.

P2-M1: Added the commerce design, transaction lock order, policy boundaries and test plan in docs/phase-2-design.md. Updated AGENTS.md for the explicitly approved Phase 2 scope.

P2-M2 added inventory and option configuration, deterministic cart pricing, scoped versioned mutations, pickup eligibility and fixtures for both tenants. Migrations, repeat seeding and 18 tests passed on temporary PostgreSQL WebAssembly with pgvector.

P2-M3 added checkout quotes, explicit confirmation, transaction locks, duplicate request handling, immutable order snapshots and order history. Sequential checkout, rollback and isolation tests passed in PostgreSQL WebAssembly. Dedicated native PostgreSQL tests for parallel confirmation, the last stock and the last pickup space are provided and remain required for acceptance.

P2-M4 added tenant-scoped commerce tools, explicit cart-intent checks and transactional rollback on model failure. The agent cannot call the confirmation endpoint. Fixed a regression where an overly broad order-status matcher intercepted the existing pickup FAQ.

P2-M5 added the Shopping panel to the shared iframe with options, editable cart, pickup selection, quote, deliberate confirmation and receipt history. The Phase 1 chat view remains the default. Commerce is disabled unless both the instance flag and tenant configuration enable it.

P2-M6 validation uses a temporary local test database for serial checks and a distinct Docker project for native concurrency. See the README for exact Docker and Playwright commands. Hosted-model checks require an authorized API key.

### Phase 2 verification results

- Phase 1 Docker baseline before implementation. Three Playwright tests and the live smoke evaluation passed against the existing stack.
- Final isolated mock run. Migrations and repeat seeding succeeded. Pytest passed 25, with three native concurrency tests skipped. Playwright passed all five tests, including explicit simulated checkout for both demo tenants. The test instance ran on alternate localhost ports with PostgreSQL WebAssembly and pgvector.
- Frontend. TypeScript and the widget production build passed with a fresh Windows npm installation in the scratch workspace. The project's Ubuntu node_modules remained in place.
- Docker Compose configuration passed. The Docker Desktop Linux engine pipe is unavailable from the Codex shell. Native Docker migrations, concurrent confirmation and Phase 2 browser acceptance on the normal ports remain open.
- Hosted model. Skipped pending an authorized key. Commerce defaults off until the instance is explicitly enabled.

## Phase 3A

P3-M0 confirmed the existing stack was healthy. Five Phase 1/2 Playwright tests passed on the running Docker stack. Isolated migration, repeat-seed and backend regression passed 25 tests with three native concurrency checks skipped. Compose configuration parsed. The shell still received permission denied on the Docker engine pipe.

P3-M1 added local Supabase identity verification, owner membership, private business creation and management routes. Migration and tests passed through the owner foundation on PostgreSQL WebAssembly with a test provider. Existing customer sessions remain separate.

P3-M2 added the owner portal, typed drafts and origin registration, visual preview, publish and revert. P3-M3 added durable staged imports, review and approval, bounded URL/PDF extraction, retry/refresh/remove and atomic replacement of indexed content. P3-M4 introduced the versioned loader, backward-compatible loader entry and independent embed demonstration. Phase 3B work has not started.

### Phase 3A gate evidence

- Rust Ruff lint passed for the new Python owner and ingestion modules and tests. The TypeScript check and owner/widget builds passed.
- The isolated schema upgraded from 0003 to 0006 with an existing tenant and conversation preserved. Migrations and repeat seeding succeeded.
- Pytest on PostgreSQL WebAssembly with pgvector and mocked Auth passed 39, failed 0, skipped 3 native concurrency cases. The run exercised owner isolation, private drafts, approval and removal, worker PDF extraction, and redirect rejection.
- Playwright with a fake local Auth endpoint passed 6, failed 0, skipped 0 on alternate ports. The owner flow created Paper House, staged and approved a catalogue and policy, tried the saved private draft, published, installed the shared loader on the independent site, checked framing and forged messages, and obtained a product card and cited policy. Both Phase 2 checkout flows passed.
- Compose configuration passed. The Docker engine pipe remains denied. Native Phase 3A startup and real local Supabase Auth onboarding still need an Ubuntu acceptance run. The three native PostgreSQL concurrency cases and hosted OpenAI checks remain unexecuted in this session.
- Phase 3B is paused for owner approval.

## Phase 3B

Owner reported the Phase 3A journey works and approved 3B. The published API health check passed. The shell still cannot use the Docker engine pipe.

P3-M5 added the typed local adapter and explicit Shopify test connection. Catalogue, variant availability, cart creation and checkout handoff use Storefront API 2026-10. Shopify cart operations keep the provider cart key server-side and do not replay uncertain writes.

P3-M6 added standalone Stripe test checkout, inventory and pickup holds, signed event retrieval, test receipts, expiry release and a bounded operator reconciliation command. Stripe and Shopify modes are mutually exclusive for a tenant. Real provider validation remains pending.

P3-M7 added read-only agent support proposals, widget consent, a private owner inbox and transactionally deduplicated local captures. P3-M8 added SQL outcomes, separate test/simulated checkout cohorts and revenue, run latency and token counts. Cost estimates remain unavailable. No external email delivery has been added.

### P3-M9 verification

- Final backend migrated and repeat-seeded under PostgreSQL WebAssembly with pgvector on a local isolated instance. Pytest passed 48, failed 0, skipped 4 native concurrency checks.
- Playwright passed all 6 browser tests on the isolated stack, including both simulated checkouts, onboarding through the owner portal, private inbox and captured notification, and owner analytics. The final browser run used a fake local Auth endpoint and no live commerce providers.
- Verified test cases include Shopify price normalization, tenant opt-in and checkout host rejection, Stripe invalid signature/live mode/amount rejection, durable reservation and expiry release, duplicate webhook delivery and private receipt access. Ruff on new Python modules, TypeScript and widget and portal builds passed.
- Docker Compose configuration validated. The Docker Desktop engine pipe remains denied. Native PostgreSQL concurrency, live Supabase revalidation, hosted OpenAI, Shopify development-store and Stripe test-account verification were not run. Credentials were not available for the hosted providers.
- Reconciliation currently runs on operator demand. Test-store and Stripe bindings are configured server-side for one tenant each. Captured notices are stored locally and do not send email.

## Phase 4A

P4-M0: API health and Compose configuration passed. Docker engine access still returns named-pipe permission denied. Before implementation, the isolated Phase 1–3 Pytest suite passed 48 and skipped 4 native concurrency tests. Playwright against the running Docker stack passed five and skipped the owner login case because this run had no owner test credentials.

P4-M1: Added the separate owner history schema, actor/membership authorization and Phase 4A design and test plan.

P4-M2: Reused Phase 3 aggregates, added recorded orders, SKU ranking, scheduled pickup, inventory/hold and redacted escalation reports. No existing fulfillment state was available. Physical on-hand and unsupported Shopify metrics remain explicitly unavailable.

P4-M3: Added the separately bounded LangGraph report planner and Business Assistant panel. The assignment's final inventory approval and proactive demonstration belongs to 4B and remains gated.

### Phase 4A verification

- With PostgreSQL WebAssembly and pgvector, migration from 0003 to 0011 preserved an earlier tenant and session. Repeated seeding completed successfully. Pytest passed 53 and skipped four native concurrency cases. The owner fixture verified scoped order reads, archive behavior and an unauthorized identity.
- Ruff, the TypeScript compiler and the owner portal production build passed. The isolated customer evaluation passed recommendation, contextual follow-up and FAQ checks.
- Docker Compose configuration passed. The Windows shell cannot open the Docker Desktop Linux engine named pipe. Native PostgreSQL concurrency and the real local Supabase and hosted provider paths require a separate run.
- Final Playwright run passed all seven tests with isolated PostgreSQL and a local Auth test double. The buyer's simulated order appeared in The Little Bakery owner panel, disappeared when switching to Cedar & Cloth, and a customer session got HTTP 401 on the owner route. Owner onboarding and both earlier checkout journeys also passed. The rerun corrected an expired test-double token that affected onboarding in an earlier run.
- Phase 4B and Phase 5 await separate authorization.

## Phase 4B

P4-M4: Owner approval authorized Phase 4B. Added immutable stock, fulfillment and escalation proposals. Approval and the audit write commit together. The initial isolated M4 suite passed 55 backend tests and skipped four native concurrency tests. The first browser attempt used a stale widget origin in the isolated fixture. Correcting the fixture restored all seven existing browser tests.

P4-M5: Added a dedicated database worker role, durable jobs, inventory event enqueue, scheduled reconciliation and daily briefings. Legacy fulfillment stays untracked. Overdue alerts require a recorded ready status.

P4-M6: Added owner notification settings, an inbox, acknowledgements, a test briefing and local email capture status. The worker tests exercise repeat delivery, stock recovery and a second breach.

### P4-M7 verification

- The isolated PostgreSQL WebAssembly/pgvector upgrade from 0003 to 0013 preserved an existing tenant and session, and repeated seed completed. Final Pytest passed 59 and skipped four native concurrency tests. Concurrent proposal and worker assertions require the native concurrency flag.
- Playwright passed eight tests on the isolated stack with a local Auth double and running worker. The acceptance scenario approved an exact stock correction, saw the worker-generated low-stock alert and test briefing, and acknowledged the briefing. Phase 4A tenant isolation and both customer checkout paths also passed. The first attempt used an incorrectly scoped Playwright locator for acknowledgement, which was fixed before rerun.
- Ruff, TypeScript, the owner portal production build and Docker Compose configuration passed. Docker Desktop engine and WSL access are still denied from this Windows shell. Native PostgreSQL concurrency, real local Supabase sign-in and hosted provider checks remain unverified.
- The README includes the Ubuntu upgrade, demo and native test commands. Phase 5 remains outside this gate.

## Owner workspace navigation

Grouped day-to-day tools separately from website setup. The portal keeps one section visible at a time, puts advanced settings behind a disclosure, and separates draft preview from publishing and embed. Configuration and imports switch together for the selected business. TypeScript and the isolated production build passed. All eight isolated Playwright scenarios passed, including onboarding, publishing, owner approvals and notifications, and both customer checkout flows.
