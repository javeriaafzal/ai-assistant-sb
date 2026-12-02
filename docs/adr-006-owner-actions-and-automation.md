# ADR 006 — Separate fulfillment from payments and schedule work in PostgreSQL

Status accepted for Phase 4B.

The existing confirmed order snapshot records payment mode and status. A separate nullable fulfillment column tracks owner assertions. A confirmed local pickup can move from untracked to ready and from ready to collected. The transition rules preserve the existing order and payment snapshot.

An inventory event and its inventory update commit together. The worker uses durable PostgreSQL jobs, recoverable transaction claims and local notification capture. The worker database role has read access to scoped business records and no operational mutation privileges.
