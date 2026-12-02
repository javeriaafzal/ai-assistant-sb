# Small Business AI Assistant

The Little Bakery and Cedar & Cloth are fictional storefronts that use the same embedded customer assistant. The assistant reads tenant-specific catalogue, FAQ and policy data. Mock mode is the default and needs no API key.
<img width="1707" height="838" alt="Screenshot 2026-12-02 104703" src="https://github.com/user-attachments/assets/de3a4ccb-647d-4631-95e8-aad23c6aa879" />
<img width="1801" height="852" alt="Screenshot 2026-12-02 104815" src="https://github.com/user-attachments/assets/741c90f2-9e4f-4e32-905d-cfdf85932fa9" />
<img width="1785" height="840" alt="Screenshot 2026-12-02 104741" src="https://github.com/user-attachments/assets/0c3e50c1-a4e0-4042-ae03-60a1ad84948b" />

## Quick start from Ubuntu

These commands assume Ubuntu and Docker are installed. On Windows, open your Ubuntu terminal and make sure Docker Desktop is running with integration enabled for that Ubuntu distribution.

### 1. Open the project and check Docker

```bash
cd /mnt/c/Users/FineT/ai-assistant-project/ai-assistant
docker info --format 'Docker engine {{.ServerVersion}}'
docker compose version
```

If the repo lives in your Ubuntu filesystem, substitute its path. If the engine check fails, check that Docker is running and the terminal can reach it before proceeding.

### 2. Configure the local demo

Create a `.env` file only if you do not already have one.

```bash
test -f .env || cp .env.example .env
nano .env
```

Set these values in the file. Edit existing entries instead of appending duplicates.

```dotenv
AI_MODE=mock
COMMERCE_ENABLED=1
PUBLIC_WIDGET_ORIGIN=http://localhost:5175
```

Mock mode needs no OpenAI key. Keep Shopify and Stripe unconfigured for simulated checkout. Compose provides Python, Node.js, PostgreSQL and pgvector for the application. Host-side tooling is needed only for optional tasks such as running the Supabase CLI or Playwright from Ubuntu.

### 3. Start the app

If you are upgrading a running stack and want to back up its existing database first, use the [Phase 4B backup command](#phase-4b-owner-operations).

```bash
docker compose config --quiet
docker compose up --build -d
docker compose ps -a
curl -fsS http://localhost:8000/health
```

The setup service applies migrations and seeds both fictional businesses, then exits with code 0. The database, API, web and automation worker stay running. The health endpoint should return `{"status":"ok"}`. If startup fails, inspect `docker compose logs --tail 80 db setup api web automation`.

| Where to go | What to try |
| --- | --- |
| [The Little Bakery](http://localhost:5173) | Open the chat and ask for a cake under $80. Use **Shopping** to try simulated checkout. |
| [Cedar & Cloth](http://localhost:5174) | Ask for a shirt under $65 to see the same widget use a different catalogue. |
| [Business workspace](http://localhost:5176) | Sign in to use the Business Assistant, notifications, or website setup. |

Use these exact localhost addresses because widget origins include the host and port.

### 4. Enable owner sign-in when you need the Business workspace

The storefronts are ready after step 3. Owner sign-in also requires local Supabase Auth.

1. Start or resume your local Supabase project using the [owner Auth setup](#phase-3a-owner-setup). That section covers first-time setup and fictional account verification.
2. Keep the working `OWNER_AUTH_URL`, `OWNER_AUTH_ISSUER` and `OWNER_AUTH_PUBLIC_KEY` values in `.env`. If you add or change them, run `docker compose up -d api` from the assistant directory so Compose applies the new environment.
3. Open the [Business workspace](http://localhost:5176) and sign in with a verified fictional account. To access the two seeded demos as an owner, follow the [demo membership commands](#phase-4a-business-assistant). Then select The Little Bakery and ask “Show recorded orders today” after placing a simulated order.

To stop the assistant stack and keep the database volume, run `docker compose down` from the project directory.

## Configure a business

1. Copy an example under `seed` into a new directory with `business.json`. Set a unique public ID, allowed storefront origins, branding, public contact, hours and enabled tools.
2. Add verified products, attributes, knowledge sources and optional variants. Use integer CAD cents. Put unknown ingredient and cross-contact fields at `null`. Product URLs must use a configured HTTP(S) origin.
3. Rebuild the seed image with `docker compose build setup`. Apply `docker compose run --rm setup` and restart the API if changing provider settings.
4. Add the script after the storefront body content. The shared loader and iframe resolve the new configuration using its public ID.

```html
<script src="http://localhost:5175/loader.js" data-business="your-business"></script>
```

The widget uses an anonymous token, sent in an authorization header and kept in iframe session storage. Tokens expire after 24 hours. History persists in the local database until reset. Use fictional questions and avoid entering personal or payment information.

## OpenAI mode

In your existing `.env`, set `AI_MODE=openai` and `OPENAI_API_KEY`. Use a funded key you already control. `OPENAI_CHAT_MODEL` and `OPENAI_EMBEDDING_MODEL` choose the models. Restart with `docker compose up --build --force-recreate` so setup re-embeds knowledge with the selected model. The OpenAI client receives recent user text and tenant-scoped tool evidence. Keys stay in API and setup containers.

## Test and evaluate
<img width="1481" height="336" alt="Screenshot 2026-12-02 103504" src="https://github.com/user-attachments/assets/5e9717df-eb60-4509-8d44-acbd9321a4ab" />
<img width="1511" height="355" alt="Screenshot 2026-12-02 112842" src="https://github.com/user-attachments/assets/f142fb1b-83ef-4e5e-8318-12e975806bbc" />

Run the deterministic unit and database integration tests with the mock stack active. The browser and live evaluation commands also require Node.js with npm and Python on the host.

```bash
docker compose exec -e RUN_DB_TESTS=1 api python -m pytest -q
docker compose exec web npm run typecheck
npm ci
npx playwright install chromium
npm test
python evaluations/check_live.py
```

For hosted evaluation, start the stack in OpenAI mode and run `python evaluations/check_live.py` again. The script sends real model requests in that mode. Record mock and hosted results separately. Playwright runs from the host so it can reach the localhost ports.

On Ubuntu or WSL, run `npx playwright install-deps chromium` once before running browser tests. This installs the Linux libraries required by Chromium and may prompt for sudo.

## Troubleshooting and data reset

- Use `docker compose ps -a` and `docker compose logs db setup api web` to diagnose startup. The setup service normally exits after migration and seed.
- If a local port is occupied, free it before starting Compose. The demo origins, script URLs and API CORS settings use the documented ports.
- If the launcher cannot load, confirm API health and open the demo using its exact configured origin. The widget route blocks framing when it cannot verify the business.
- If the hosted provider is unavailable, confirm the key, model access and internet connectivity on the server. Return to `AI_MODE=mock` and recreate the services to run without the provider.
- Stop with `docker compose down`. To erase the local database, including customer histories, run `docker compose down -v`, then start again. Seed refresh replaces the affected tenants' catalogues and documents while preserving conversations.
- `docker compose run --rm setup` reapplies migrations and seeds. Changing seed files requires rebuilding the setup image.

See `docs/architecture.md`, `docs/plan.md`, and `docs/progress.md` for design and acceptance evidence.

## Phase 2 simulated checkout

Commerce is opt-in. Build and validate it against a separate Compose project before enabling it on your regular demo stack. The concurrency tests consume fixture stock and pickup capacity. Use a fresh name for each isolated run.

```bash
export AI_MODE=mock COMMERCE_ENABLED=1
CHECK_PROJECT="assistant-phase2-check-$(date +%s)"
docker compose -p "$CHECK_PROJECT" up -d db
docker compose -p "$CHECK_PROJECT" run --rm --build setup
docker compose -p "$CHECK_PROJECT" run --rm --build --no-deps -e RUN_DB_TESTS=1 api python -m pytest -q
docker compose -p "$CHECK_PROJECT" run --rm --no-deps -e RUN_DB_TESTS=1 -e RUN_CONCURRENCY_TESTS=1 api   python -m pytest -q tests/test_checkout.py -k "compete or parallel_retries"
docker compose -p "$CHECK_PROJECT" down
```

Then enable the regular demo stack and verify both storefronts. This keeps its existing PostgreSQL volume.

```bash
AI_MODE=mock COMMERCE_ENABLED=1 docker compose up --build -d
docker compose ps -a
TEST_COMMERCE=1 npm test
```

Open either widget and choose **Shopping**. The bakery has an optional inscription, and the clothing store has configured sizes. Select a pickup time and review the server-calculated total. Clicking **Confirm demo order** creates the simulated receipt. Chat can assist with the cart and quote. It has no order-confirmation tool. In mock mode, try “Add Chocolate Layer Cake”, “Show my cart”, “Pickup times”, “Select pickup slot 1”, and “Review checkout”. Use Shopping for configured customization input.

The per-tenant `commerce.json` files define initial inventory, available options, time zone, pickup schedule, demo taxes and fees, and allowed commerce tools. Repeat seeding refreshes configuration and rolls future pickup slots forward while preserving remaining stock and consumed capacity. The checkout quote expires after ten minutes. Run the opt-in browser suite only with sufficient seeded pickup capacity and stock. The browser tests create simulated orders.

To return to read-only mode, start with `COMMERCE_ENABLED=0`. The commerce records remain in the local volume.

## Phase 3A owner setup

The owner portal uses a local Supabase Auth provider. From Ubuntu, start a separate local Auth project using the Supabase CLI. The assistant keeps its own existing Compose database. Use fictional identities and the local mail catcher.

```bash
mkdir -p ~/assistant-local-auth
cd ~/assistant-local-auth
npx supabase init
npx supabase start
npx supabase status
```

Run init only on first setup. To require email confirmation, set `auth.email.enable_confirmations = true` in the generated Supabase configuration and restart that local stack. Use the Mailpit address shown by the CLI to read the verification message. See [Supabase local development](https://supabase.com/docs/guides/local-development) and [local Auth testing](https://supabase.com/docs/guides/auth/testing-auth-flows).

From the assistant directory, set these values in its existing `.env` file, using the issuer and public key from your local provider. The URL is reached from the API container. The issuer is the exact `iss` value issued by your local provider and may differ from the container URL.

```dotenv
OWNER_AUTH_URL=http://host.docker.internal:54321/auth/v1
OWNER_AUTH_ISSUER=http://127.0.0.1:54321/auth/v1
OWNER_AUTH_PUBLIC_KEY=<local publishable or anon key>
PUBLIC_WIDGET_ORIGIN=http://localhost:5175
```

The application does not need a service-role key or JWT signing secret. A native Linux Docker host may need a supported local routing configuration for the API container to reach the Auth gateway. Keep both services local.

```bash
cd /mnt/c/Users/FineT/ai-assistant-project/ai-assistant
docker compose exec -T db pg_dump -U postgres -d postgres -Fc > assistant-pre-phase3.dump
AI_MODE=mock docker compose up --build -d
docker compose ps -a
docker compose exec -T -e RUN_DB_TESTS=1 api python -m pytest -q
```

The backup command assumes the existing database service is running. Run the previous Phase 2 concurrency instructions separately against a fresh test project. Setup applies Alembic revisions 0004 through 0006 and preserves the regular volume. Use forward repair for an upgrade issue. Dropping the owner tables through downgrade removes owner-created data.

1. Open [Business workspace](http://localhost:5176), register a fictional account, verify if configured, and sign in.
2. Choose **Add a business**. Create **Paper House** with an available slug and origin `http://localhost:5177`. In **Assistant settings**, edit the greeting and open **Advanced settings** to review tools and approved origins. Save the draft and try the private preview.
3. In **Products & knowledge**, stage a CSV and a TXT policy. Review the preview and click Approve for each. CSV headers are `id,name,category,price_minor,currency,url`. Optional fields are `stock,parent,attributes` with JSON attributes. Include each variant's parent in the upload. A new approved CSV replaces the previous catalogue import for that owner business. Product URLs must use an approved origin.
4. Open **Publish & embed**, publish the saved draft, then copy the snippet into the [independent demo site](http://localhost:5177). Open the assistant, ask for a product, and ask a question supported by the uploaded policy.
5. For the browser onboarding test, provide a verified local test account through the environment and run the suite. Keep values out of shell history and logs.

```bash
read -rp 'Local test email: ' TEST_OWNER_EMAIL
read -rsp 'Local test password: ' TEST_OWNER_PASSWORD; printf '\n'
export TEST_OWNER_EMAIL TEST_OWNER_PASSWORD
TEST_COMMERCE=1 npm test
unset TEST_OWNER_EMAIL TEST_OWNER_PASSWORD
```

The commerce browser checks require the running stack to have `COMMERCE_ENABLED=1`. Owner-created businesses use the existing read-only customer tools in Phase 3A. Local simulated commerce stays available to the two original demos.

Imports accept up to 100 CSV rows or 18,000 extracted text characters. PDF files and HTML responses are capped at 512 KiB. URL extraction checks registered origins on every redirect and connects to a verified public address. No script execution is involved. Jobs are stored before extraction, run during the request, and can be retried explicitly up to three attempts. Upload a corrected revision using the same source label or use Refresh URL. Approving a revision replaces its active indexed content. Deleting an approved source removes its active content. The private preview runs the saved draft through the same read-only agent tools over approved data. It creates no customer session or cart.

## Phase 3B test commerce and owner operations

### Preserve the existing demo

Run the existing Compose workflow from Ubuntu after backing up the database. Migrations `0007` through `0010` add provider attempts, test orders, support and reporting. The provider settings are optional. The two original businesses continue to support simulated checkout with `COMMERCE_ENABLED=1`.

```bash
cd /mnt/c/Users/FineT/ai-assistant-project/ai-assistant
docker compose exec -T db pg_dump -U postgres -d postgres -Fc > assistant-pre-phase3b.dump
AI_MODE=mock COMMERCE_ENABLED=1 docker compose up --build -d
docker compose ps -a
```

Use a fresh isolated Compose project for concurrency checks. The concurrency tests intentionally consume fixture inventory and capacity.

```bash
export AI_MODE=mock COMMERCE_ENABLED=1
CHECK_PROJECT="assistant-phase3b-check-$(date +%s)"
docker compose -p "$CHECK_PROJECT" up -d db
docker compose -p "$CHECK_PROJECT" run --rm --build setup
docker compose -p "$CHECK_PROJECT" run --rm --build --no-deps -e RUN_DB_TESTS=1 api python -m pytest -q
docker compose -p "$CHECK_PROJECT" run --rm --no-deps -e RUN_DB_TESTS=1 -e RUN_CONCURRENCY_TESTS=1 api   python -m pytest -q tests/test_checkout.py tests/test_stripe_test.py -k "compete or parallel_retries or parallel_stripe"
docker compose -p "$CHECK_PROJECT" down
```

### Shopify test-store walkthrough

Create and publish a fictional business in the owner portal. Set `SHOPIFY_TEST_TENANT` to that slug, `SHOPIFY_TEST_SHOP` to the development store's exact `*.myshopify.com` hostname, and `SHOPIFY_TEST_STOREFRONT_TOKEN` to its private Storefront token. Use the Storefront catalogue and cart scopes and a CAD test catalogue. Set `SHOPIFY_TEST_STORE_CONFIRMED=1` only after verifying the store and its checkout are test-only. The Storefront API does not attest test-store status to this connector. Keep those values in the local `.env` file. Rebuild/recreate the API service.

Open that business's embedded widget and select **Shopping**. Search, select quantities, review the provider total, and prepare the Shopify-hosted link. The final handoff rechecks the same provider cart and requires a new review if its total or quantity changed. The adapter supports the exact configured Shopify hostname for hosted checkout. Local pickup, local stock changes, local order history and Stripe are disabled for that tenant. An ambiguous cart-create attempt is recorded and will not replay automatically. [Shopify Storefront cart workflow](https://shopify.dev/docs/storefronts/headless/building-with-the-storefront-api/cart/manage)

### Stripe test walkthrough

Set `STRIPE_TEST_TENANT` to a standalone commerce-enabled demo slug such as `little-bakery`. Set `STRIPE_TEST_KEY` to a test-mode secret key and forward only test events using the Stripe CLI. Put its signing secret in `STRIPE_TEST_WEBHOOK_SECRET` and recreate the API.

```bash
stripe listen --events checkout.session.completed,checkout.session.expired,checkout.session.async_payment_succeeded,checkout.session.async_payment_failed --forward-to localhost:8000/v1/webhooks/stripe
```

Open **Shopping**, select pickup more than 40 minutes away, review the cart, and click **Start Stripe test checkout**. Complete it using a Stripe test payment method on the hosted page. Back in the widget, select **Check test payment status**. The return navigation alone cannot produce a receipt. Simulated confirmation remains available as a separate choice on an unused quote. A successful Stripe test receipt has a `TEST-` prefix. [Stripe Checkout Sessions](https://docs.stripe.com/api/checkout/sessions/create) and [Stripe webhook endpoints](https://docs.stripe.com/events/manage-webhook-endpoints)

An operator can run bounded reconciliation for missing callbacks or interrupted session creation:

```bash
docker compose exec -T api python -m app.stripe_reconcile
```

The command uses the stored creation parameters and idempotency key. Once the session-creation window closes, an unbound reservation is parked for reconciliation. Confirmed provider expiry with an unpaid status releases capacity once. Uncertain or mismatched state retains the hold for review.

### Owner support and reporting walkthrough

On a published owner business, enable **Offer customer support requests** in its draft and publish. Submit a fictional summary from the widget's **Support** panel with consent. Optional contact requires its own checkbox. Open the owner's private inbox and change the request status. The notification is captured in the application database and displayed in that inbox. There is no SMTP delivery.

Open analytics for the same business. Conversation cohorts use session creation with recorded outcomes and an explicit unknown category. Checkout conversion uses distinct checkout starts and a confirmed order for the same attempt or quote within the reporting cutoff. Simulated starts are available from migration 0009 onward. Stripe starts are durable reservations. Revenue figures are labelled simulated or test, grouped by currency, and exclude external Shopify checkout because the connector has no verified order mapping. Latency derives from agent-run measurements for the selected conversation cohort. Token counts use reported totals. AI cost stays unavailable until a suitable rate and usage breakdown exist.

Hosted Shopify and Stripe validation requires owner-provided test credentials. The default automated tests use fake provider responses and signed fixtures. See the progress log for what was actually run.

## Phase 4A Business Assistant

Back up the current database if it is running. Start the existing Compose project with local Supabase Auth configured as described above.

```bash
cd /mnt/c/Users/FineT/ai-assistant-project/ai-assistant
docker compose exec -T db pg_dump -U postgres -d postgres -Fc > assistant-pre-phase4a.dump
AI_MODE=mock COMMERCE_ENABLED=1 docker compose up --build -d
docker compose ps -a
```

Setup applies migration 0011. To use an existing verified fictional Supabase owner account with the original demos, obtain its UUID from local Auth and assign the account to the demo businesses as the local database operator:

```bash
read -rp 'Verified local owner subject UUID: ' DEMO_OWNER_SUBJECT
docker compose run --rm setup python -m app.seed_demo_owner little-bakery "$DEMO_OWNER_SUBJECT"
docker compose run --rm setup python -m app.seed_demo_owner cedar-cloth "$DEMO_OWNER_SUBJECT"
unset DEMO_OWNER_SUBJECT
```

Assign two separate verified demo identities if you want each account to have only one membership. The binding script supports only the two fictional reference tenants. Businesses created in the portal already have their creator's membership.

1. Place a simulated order in the bakery shopper widget.
2. Sign in at [Business workspace](http://localhost:5176), select The Little Bakery and use **Business Assistant**. Ask “Show recorded orders today”, “Which products sold the most?”, or “What should I focus on today?”
3. Select Cedar & Cloth and ask the same question. The bakery order remains private to the bakery. Owner conversations follow the selected business and the signed-in identity.
4. Report cards list the source and time checked. Local inventory counts available units and known holds. Shopify shows verified sellability where configured. Fulfillment state, physical on-hand, and unsupported provider totals remain unavailable.

Set `TEST_OWNER_EMAIL` and `TEST_OWNER_PASSWORD` from a verified fictional account bound to both demos, then run `TEST_OWNER_DEMO=1 TEST_COMMERCE=1 npm test` for the browser walkthrough. Run native database checks against a fresh test Compose project as documented for Phase 3B. To opt into the backend two-demo fixture case, bind UUID `4c02e3e3-3e87-47e1-b33a-1a189ba306f8` to both demos in that isolated database using the same setup script, then run the backend suite with `RUN_DB_TESTS=1 RUN_OWNER_DEMO_TESTS=1`. The fixture case uses an authentication test double and consumes simulated stock.

The assistant is read-only. Proposals, approval, alerts and daily briefings are gated on Phase 4B.

### Native Phase 4A test database

Run these commands from the project root after local Supabase is configured. Compose uses a separate project and a separate database volume for this test run.

```bash
CHECK_PROJECT="assistant-p4a-check-$(date +%s)"
docker compose -p "$CHECK_PROJECT" up -d db
docker compose -p "$CHECK_PROJECT" run --rm --build setup
DEMO_SUBJECT=4c02e3e3-3e87-47e1-b33a-1a189ba306f8
docker compose -p "$CHECK_PROJECT" run --rm setup python -m app.seed_demo_owner little-bakery "$DEMO_SUBJECT"
docker compose -p "$CHECK_PROJECT" run --rm setup python -m app.seed_demo_owner cedar-cloth "$DEMO_SUBJECT"
docker compose -p "$CHECK_PROJECT" run --rm --build --no-deps -e AI_MODE=mock -e COMMERCE_ENABLED=1 -e RUN_DB_TESTS=1 -e RUN_OWNER_DEMO_TESTS=1 -e RUN_CONCURRENCY_TESTS=1 api python -m pytest -q
docker compose -p "$CHECK_PROJECT" down
```

## Phase 4B owner operations

From Ubuntu, verify Docker connectivity and back up the existing database before applying migrations 0012 and 0013. The backup command assumes the database is running. Keep the existing Compose project and volume.

```bash
cd /mnt/c/Users/FineT/ai-assistant-project/ai-assistant
docker version
docker compose config --quiet
docker compose exec -T db pg_dump -U postgres -d postgres -Fc > "assistant-pre-phase4b-$(date +%Y%m%d-%H%M%S).dump"
AI_MODE=mock COMMERCE_ENABLED=1 docker compose up --build -d
docker compose ps -a
docker compose logs --tail 60 setup automation
```

Use the verified fictional owner account linked to both demos in the Phase 4A walkthrough. Place a simulated order through the bakery widget and find it in **Business Assistant**. In **Owner notifications**, enable **Low-stock alerts** and **Capture a local email copy**, then save. Ask the assistant “Set stock for vanilla-mini to 1”. Review the exact values and approve, or reject a separate proposal. Refresh the inbox after the worker runs, then queue a test briefing and acknowledge it. To see a scheduled daily briefing, enable **Daily briefing** and choose the current time or the next minute in the configured timezone. Look for the **Daily briefing** entry in the inbox. Switch to Cedar & Cloth to verify business scope.

Recognized commands include “Set available stock for SKU to 5”, “Mark order ORDER-UUID ready”, “Mark order ORDER-UUID collected”, and “Mark escalation REQUEST-UUID in progress”. Use the record IDs from reports. Existing confirmed local pickup orders may start without a fulfillment record. Owners record readiness before collection. Adjustments set the available count while preserving reserved units.

The worker polls every 10 seconds and reconciles alert rules in five-minute buckets. A scheduled briefing can catch up within six hours, with one notification per tenant and local date. A clock skipped by DST moves forward by the gap, and a repeated clock time uses its first occurrence. An unavailable Shopify metric is labelled unavailable. Overdue pickup alerts require an explicitly recorded ready status. Current settings support one designated notification owner per tenant. An operator can recover a tenant whose designated owner was revoked by removing its rule binding after verifying the successor. Existing notifications remain private to their original recipient.

Email capture is a PostgreSQL record for the authorized owner and the notification payload. The isolated worker has no email provider credentials. Restart it with `docker compose restart automation` and inspect `docker compose logs automation` for retries. Terminal failures remain recorded, and the in-app notification remains available. Keep local job, proposal, audit and notification data under the same operator-managed retention and backup policy as the database.

Use the earlier **Native Phase 4A test database** commands to create a separate Compose database and bind the fixture subject to both demo tenants. Use this command for the Phase 4B database and worker tests:

```bash
docker compose -p "$CHECK_PROJECT" run --rm --no-deps \
  -e AI_MODE=mock -e COMMERCE_ENABLED=1 -e RUN_DB_TESTS=1 \
  -e RUN_OWNER_DEMO_TESTS=1 -e RUN_CONCURRENCY_TESTS=1 \
  -e AUTOMATION_TEST_DATABASE_URL=postgresql+psycopg://assistant_automation:local-automation@db/postgres \
  api python -m pytest -q
```

Run the demo browser scenario against a fictional stack with the worker running and the verified test credentials set in the shell:

```bash
TEST_OWNER_DEMO=1 TEST_OWNER_AUTOMATION=1 TEST_COMMERCE=1 npm test
```
