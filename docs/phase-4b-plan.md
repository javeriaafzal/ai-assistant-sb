# Phase 4B

1. P4-M4. Add versioned proposals, row-locked execution and portal review. Existing order status is payment state. Add independent, nullable owner-asserted fulfillment state for confirmed local pickups. Legacy rows remain untracked until the owner records readiness or collection.
2. P4-M5. Add tenant-scoped durable scheduling and event-driven inventory reevaluation. Use episode deduplication and local calendar dates.
3. P4-M6. Add inbox, rule and channel settings, acknowledgement and test briefs.
4. P4-M7. Run migration, regression, concurrency and browser checks. Document actual evidence.

| Requirement | Regression evidence |
| --- | --- |
| P4B-01 to 03 | Typed action parsing, Shopify target denial, no mutation before approval, stale and rejected proposals, duplicate approval, and independent fulfillment status |
| P4B-04 to 06 | Local-date briefing and DST tests, repeated scheduling, inventory trigger, breach deduplication and recovery. Overdue pickup and aged escalation rules use recorded ready and open states. |
| P4B-07 to 09 | Owner portal approval, inbox and acknowledgement, capture receipt, bounded simulated capture failures, versioned preferences and terminal decision audit |
| P4B-10 | Cross-tenant proposal and notification denial, scoped worker-role integration. Real concurrent approval and overlapping worker tests are enabled by RUN_CONCURRENCY_TESTS. |
