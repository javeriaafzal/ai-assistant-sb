from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import Field

from .commerce_adapter import remote_catalogue, uses_remote_catalogue
from .contracts import Contract
from .db import execute
from .owner_operations import analytics_window, sales_window

Period = Literal["today", "yesterday", "last_7_days", "last_30_days"]
ORDER_MODES = ("simulated", "stripe_test")
STATUSES = ("confirmed_simulated", "confirmed_test")


class ReadArgs(Contract):
    period: Period = "last_7_days"
    limit: Annotated[int, Field(ge=1, le=20)] = 10
    offset: Annotated[int, Field(ge=0, le=100)] = 0
    order_id: Annotated[UUID, Field(strict=False)] | None = None
    metric: Literal["units", "revenue"] = "units"
    mode: Literal["all", "simulated", "stripe_test"] = "all"


class Card(Contract):
    title: str
    source: Literal["orders", "order_items", "inventory", "support_requests", "analytics"]
    mode: Literal["local", "shopify_test"]
    freshness: str
    timezone: str
    availability: Literal["known", "unavailable"] = "known"
    period: dict[str, str] | None = None
    rows: list[dict] = Field(default_factory=list, max_length=42)
    note: str = ""


@dataclass(frozen=True)
class Context:
    tenant: str
    zone: ZoneInfo
    now: datetime
    threshold: int = 3

    @property
    def mode(self):
        return "shopify_test" if uses_remote_catalogue(self.tenant) else "local"


def window(context, period):
    midnight = datetime.combine(context.now.date(), time.min, context.zone)
    if period == "yesterday":
        return midnight - timedelta(days=1), midnight
    days = {"today": 1, "last_7_days": 7, "last_30_days": 30}[period]
    return midnight - timedelta(days=days - 1), context.now


def card(context, title, source, rows=(), *, note="", period=None, available=True):
    return Card(title=title, source=source, mode=context.mode, freshness=context.now.isoformat(),
                timezone=context.zone.key, rows=jsonable_encoder(list(rows)), note=note,
                availability="known" if available else "unavailable",
                period={"from": period[0].isoformat(), "through_exclusive": period[1].isoformat()} if period else None)


def local_only(context, title, source):
    if context.mode == "shopify_test":
        return card(context, title, source, available=False,
                    note="The test-store adapter has no verified owner read for this operation.")


def parameters(context, args):
    start, end = window(context, args.period)
    statuses = list(STATUSES) if args.mode == "all" else [STATUSES[ORDER_MODES.index(args.mode)]]
    return {"tenant": context.tenant, "start": start, "end": end,
            "statuses": statuses, "limit": args.limit, "offset": args.offset}


def sales(db, context, args):
    blocked = local_only(context, "Recorded sales", "orders")
    if blocked:
        return blocked
    scope = parameters(context, args)
    result = sales_window(db, context.tenant, scope["start"], scope["end"])
    rows = []
    for status in scope["statuses"]:
        mode = ORDER_MODES[STATUSES.index(status)]
        recorded = [{**item, "mode": mode} for item in result if item["status"] == status]
        rows.extend(recorded or [{"mode": mode, "currency": "CAD", "orders": 0, "total_minor": 0}])
    return card(context, "Recorded sales", "orders", rows, period=(scope["start"], scope["end"]),
                note="Confirmed simulated and Stripe test orders. These totals represent demo and test activity.")


def popular(db, context, args):
    blocked = local_only(context, "Popular items", "order_items")
    if blocked:
        return blocked
    scope = parameters(context, args)
    sort = "units" if args.metric == "units" else "item_revenue_minor"
    data = execute(db, f"""WITH totals AS (
        SELECT l.snapshot->>'sku' AS sku, min(l.snapshot->>'name') AS name,
               o.snapshot->>'status' AS status, o.snapshot->'cart'->>'currency' AS currency,
               sum((l.snapshot->>'quantity')::integer) AS units,
               sum((l.snapshot->>'line_minor')::bigint) AS item_revenue_minor
        FROM order_items l JOIN orders o ON o.tenant=l.tenant AND o.session_id=l.session_id AND o.id=l.order_id
        WHERE o.tenant=:tenant AND o.created_at>=:start AND o.created_at<:end
          AND o.snapshot->>'status'=ANY(CAST(:statuses AS text[]))
        GROUP BY sku, status, currency
    ), ranked AS (
      SELECT *, row_number() OVER (PARTITION BY status, currency ORDER BY {sort} DESC, sku) AS rank
        FROM totals)
    SELECT * FROM ranked WHERE rank<=:limit ORDER BY status, currency, rank""", **scope).mappings()
    return card(context, f"Popular items by {args.metric}", "order_items", data, period=(scope["start"], scope["end"]),
                note="Each order mode and currency is ranked separately. Line revenue excludes order-level tax and fees.")


def orders(db, context, args, *, upcoming=False, details=False):
    heading = "Scheduled pickups" if upcoming else ("Order details" if details else "Recorded orders")
    blocked = local_only(context, heading, "orders")
    if blocked:
        return blocked
    scope = parameters(context, args)
    if details:
        condition = "AND id=:order_id"
        scope["order_id"] = args.order_id
        scope["offset"] = 0
    elif upcoming:
        condition = "AND CAST(snapshot->'pickup'->>'starts_at' AS timestamptz)>=:now AND CAST(snapshot->'pickup'->>'starts_at' AS timestamptz)<:horizon"
        scope["now"] = context.now
        scope["horizon"] = context.now + timedelta(days=30)
    else:
        condition = "AND created_at>=:start AND created_at<:end"
    sort = "CAST(snapshot->'pickup'->>'starts_at' AS timestamptz), id" if upcoming else "created_at DESC, id"
    raw = execute(db, f"""SELECT id, snapshot->>'reference' AS reference, snapshot->>'status' AS status,
        snapshot->'cart'->>'total_minor' AS total_minor, snapshot->'cart'->>'currency' AS currency,
        snapshot->'pickup'->>'starts_at' AS pickup, fulfillment, created_at FROM orders WHERE tenant=:tenant
        AND snapshot->>'status'=ANY(CAST(:statuses AS text[])) {condition}
        ORDER BY {sort} LIMIT :limit OFFSET :offset""", **scope).mappings()
    rows = []
    for source in raw:
        row = dict(source)
        row["created_at"] = source["created_at"].astimezone(context.zone).isoformat()
        row["total_minor"] = int(source["total_minor"])
        if row["pickup"]:
            row["pickup"] = datetime.fromisoformat(row["pickup"]).astimezone(context.zone).isoformat()
        rows.append(row)
    notes = "Fulfillment shows an owner-recorded status when available."
    if upcoming:
        notes = "Upcoming window: next 30 days. " + notes
    if details and not rows:
        notes = "Order unavailable in this business."
    return card(context, heading, "orders", rows, note=notes,
                period=None if details or upcoming else (scope["start"], scope["end"]))


def inventory(db, context, args, *, low=False):
    title = "Low stock" if low else "Inventory"
    if context.mode == "shopify_test" and not low:
        try:
            items = remote_catalogue(context.tenant).products()
        except HTTPException:
            return card(context, title, "inventory", available=False, note="The Shopify test catalogue is unavailable.")
        rows = [{"sku": product.id, "name": product.name, "sellability":
                 "available for sale" if product.attributes["available_for_sale"] else "unavailable for sale"}
                for product in items[:args.limit]]
        return card(context, title, "inventory", rows,
                    note="Shopify reports sellability. Exact stock, held quantity and thresholds are unavailable.")
    blocked = local_only(context, title, "inventory")
    if blocked:
        return blocked
    count = execute(db, "SELECT count(*) FROM inventory WHERE tenant=:tenant AND active", tenant=context.tenant).scalar_one()
    rows = execute(db, """WITH holds AS (
      SELECT item.key AS sku, sum(item.value::integer) AS known_held
      FROM stripe_test_attempts a CROSS JOIN LATERAL jsonb_each_text(a.demand) item
      WHERE a.tenant=:tenant AND a.status IN ('reserved', 'payment_pending') GROUP BY item.key)
      SELECT i.sku, coalesce(v.data->>'name',p.data->>'name',i.sku) AS name,
             i.available_quantity, coalesce(h.known_held,0) AS known_held, i.version
      FROM inventory i LEFT JOIN products p ON p.tenant=i.tenant AND p.id=i.product_id
      LEFT JOIN product_variants v ON v.tenant=i.tenant AND v.id=i.variant_id
      LEFT JOIN products parent ON parent.tenant=v.tenant AND parent.id=v.product_id
      LEFT JOIN holds h ON h.sku=i.sku
      WHERE i.tenant=:tenant AND i.active AND (NOT :low OR i.available_quantity<:threshold)
        AND (p.data->>'active' = 'true' OR (v.data->>'active' = 'true' AND parent.data->>'active' = 'true'))
      ORDER BY i.available_quantity, i.sku LIMIT :limit""",
      tenant=context.tenant, low=low, threshold=context.threshold, limit=args.limit).mappings()
    return card(context, title, "inventory", rows, available=bool(count),
                note=f"Low stock means fewer than {context.threshold} available units. Available excludes holds. "
                     "Known held excludes reconciliation-uncertain attempts. Physical on-hand is unavailable.")


def escalations(db, context, args):
    rows = execute(db, """SELECT id, reason, status, created_at FROM support_requests
        WHERE tenant=:tenant AND status IN ('open','in_progress')
        ORDER BY created_at, id LIMIT :limit""", tenant=context.tenant, limit=args.limit).mappings()
    return card(context, "Unresolved support requests", "support_requests", rows,
                note="Customer contact and free-form support text are omitted.")


def performance(db, context, args):
    start, end = window(context, args.period)
    metrics = analytics_window(db, context.tenant, start, end)
    return card(context, "Customer assistant performance", "analytics",
                [{"section": "conversations", **metrics["sessions"]}, {"section": "runs", **metrics["runs"]},
                 *metrics["tools"]], period=(start,end),
                note="Outcome categories use recorded feedback and escalation. AI cost is unavailable.")


def payment_attempts(db, context, args):
    blocked = local_only(context, "Pending Stripe test checkouts", "orders")
    if blocked:
        return blocked
    rows = execute(db, """SELECT status, count(*) AS attempts FROM stripe_test_attempts
        WHERE tenant=:tenant AND status IN ('reserved','payment_pending','reconciliation_required')
        GROUP BY status ORDER BY status""", tenant=context.tenant).mappings()
    return card(context, "Pending Stripe test checkouts", "orders", rows,
                note="Payment attempts are separate from recorded orders and carry no fulfillment state.")
