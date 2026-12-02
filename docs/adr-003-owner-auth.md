# ADR 003 Local owner authentication

Use an independently started local Supabase Auth instance with the existing monolith as the relying party. Verify owner access through the configured Auth user endpoint. Use the public client key to reach the provider. Provider passwords and refresh sessions stay outside application persistence. Use test doubles in unit tests and verify the real local Auth flow separately. Preserve the existing Compose stack and database as the application runtime.

Deploy schema before running the updated API. Existing seeded businesses remain public and do not acquire owner memberships implicitly. Owner-created businesses start private. The application stores only subjects and tenant membership. Revert is a forward publication rather than destructive schema rollback.

## ADR 004 Bounded source ingestion

Use the standard library for CSV, TXT and HTML extraction to avoid an additional HTML package. Use pypdf 7.2.0 (BSD-3-Clause) for PDF text extraction. Run network and PDF extraction in a subprocess with a reduced environment, hard timeout and Linux memory and CPU budgets. Keep provider/database secrets outside the child environment. The local implementation uses request-driven durable jobs with explicit retries. It adds no job broker.
