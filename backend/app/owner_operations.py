from datetime import datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query

from .contracts import Contract, Slug
from .db import engine, execute
from .owner_api import draft_state, require_membership
from .owner_auth import OwnerIdentity

router = APIRouter(prefix="/v1/owner/businesses/{tenant}", tags=["owner"])


class Status(Contract):
    status: Literal["open", "in_progress", "resolved"]


@router.get("/escalations")
def inbox(tenant: Slug, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        rows = execute(db, """SELECT r.id, r.reason, r.summary, r.contact, r.status, r.created_at,
            m.captured_at, m.subject AS notification_subject FROM support_requests r
            LEFT JOIN captured_support_mail m ON m.tenant = r.tenant AND m.session_id = r.session_id
                AND m.request_id = r.id WHERE r.tenant = :tenant
            ORDER BY r.created_at DESC LIMIT 100""", tenant=tenant).mappings()
        return [dict(row) for row in rows]


@router.patch("/escalations/{identifier}")
def update(tenant: Slug, identifier: UUID, payload: Status, subject: OwnerIdentity):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        row = execute(db, """UPDATE support_requests SET status = :status
            WHERE tenant = :tenant AND id = :id RETURNING id, status""",
            tenant=tenant, id=identifier, status=payload.status).mappings().first()
        if row is None:
            raise HTTPException(404, "Support request not found.")
        return dict(row)


def sales_window(db, tenant, start, end):
    scope = {"tenant": tenant, "start": start, "end": end}
    sales = execute(db, """SELECT snapshot->>'status' AS status,
        snapshot->'cart'->>'currency' AS currency, count(*) AS orders,
        sum((snapshot->'cart'->>'total_minor')::bigint) AS total_minor FROM orders
        WHERE tenant = :tenant AND created_at >= :start AND created_at < :end
        GROUP BY status, currency ORDER BY status, currency""", **scope).mappings()
    return [dict(row) for row in sales]


def analytics_window(db, tenant, start, end):
    scope = {"tenant": tenant, "start": start, "end": end}
    sessions = execute(db, """WITH cohort AS (
        SELECT c.id, o.outcome, EXISTS (SELECT 1 FROM support_requests r WHERE r.tenant = c.tenant
          AND r.session_id = c.id AND r.created_at < :end) AS escalated
        FROM conversations c LEFT JOIN customer_outcomes o
          ON o.tenant = c.tenant AND o.session_id = c.id AND o.updated_at < :end
        WHERE c.tenant = :tenant AND c.created_at >= :start AND c.created_at < :end)
        SELECT count(*) AS conversations,
           count(*) FILTER (WHERE escalated) AS escalated,
           count(*) FILTER (WHERE NOT escalated AND outcome = 'resolved') AS resolved,
           count(*) FILTER (WHERE NOT escalated AND outcome = 'unresolved') AS unresolved,
           count(*) FILTER (WHERE NOT escalated AND outcome IS NULL) AS unknown
        FROM cohort""", **scope).mappings().one()
    runs = execute(db, """SELECT count(*) AS runs, count(*) FILTER (WHERE r.status = 'failed') AS failed_agent_runs,
        coalesce(sum(r.usage), 0) AS reported_tokens,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY r.duration_ms) AS p50_ms,
        percentile_cont(0.95) WITHIN GROUP (ORDER BY r.duration_ms) AS p95_ms
        FROM agent_runs r JOIN conversations c ON c.tenant = r.tenant AND c.id = r.conversation_id
        WHERE r.tenant = :tenant AND c.created_at >= :start AND c.created_at < :end""", **scope).mappings().one()
    tools = execute(db, """SELECT t.status, count(*) AS total FROM tool_executions t
        JOIN agent_runs r ON r.tenant = t.tenant AND r.id = t.run_id
        JOIN conversations c ON c.tenant = r.tenant AND c.id = r.conversation_id
        WHERE t.tenant = :tenant AND c.created_at >= :start AND c.created_at < :end
        GROUP BY t.status ORDER BY t.status""", **scope).mappings()
    simulated = execute(db, """SELECT count(*) AS starts, count(o.id) AS confirmed
        FROM simulated_checkout_starts s LEFT JOIN orders o
          ON o.tenant = s.tenant AND o.session_id = s.session_id AND o.quote_id = s.quote_id
          AND o.snapshot->>'status' = 'confirmed_simulated' AND o.created_at < :end
        WHERE s.tenant = :tenant AND s.started_at >= :start AND s.started_at < :end""",
        **scope).mappings().one()
    stripe = execute(db, """SELECT count(*) AS starts, count(o.id) AS confirmed
        FROM stripe_test_attempts s LEFT JOIN orders o
          ON o.tenant = s.tenant AND o.session_id = s.session_id AND o.quote_id = s.quote_id
          AND o.snapshot->>'status' = 'confirmed_test' AND o.created_at < :end
        WHERE s.tenant = :tenant AND s.created_at >= :start AND s.created_at < :end""",
        **scope).mappings().one()
    return {"sessions": dict(sessions), "runs": dict(runs), "tools": [dict(row) for row in tools],
            "sales": sales_window(db, tenant, start, end), "conversion": {"simulated": dict(simulated), "stripe_test": dict(stripe)},
            "estimated_ai_cost": None}


@router.get("/analytics")
def analytics(tenant: Slug, subject: OwnerIdentity, days: Annotated[int, Query(ge=1, le=90)] = 30):
    with engine().begin() as db:
        require_membership(db, subject, tenant)
        timezone = draft_state(db, tenant)["draft"]["timezone"]
        zone = ZoneInfo(timezone)
        end = datetime.now(zone)
        start = datetime.combine(end.date() - timedelta(days=days - 1), time.min, tzinfo=zone)
        result = analytics_window(db, tenant, start, end)
        return {"timezone": timezone, "start": start.isoformat(), "end": end.isoformat(), **result}
