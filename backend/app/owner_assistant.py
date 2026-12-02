from datetime import datetime
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException

from . import business_agent, business_reads
from .contracts import ChatInput, Slug
from .db import engine, execute
from .owner_api import require_membership
from .owner_auth import OwnerIdentity
from .owner_proposals import prepare

router = APIRouter(prefix="/v1/owner/businesses/{tenant}/assistant", tags=["business assistant"])


def authorized(db, subject, tenant):
    require_membership(db, subject, tenant)
    return {"tenant": tenant, "actor": subject}


def context(db, tenant):
    row = execute(db, """SELECT b.configuration, b.widget_settings, c.config AS commerce
        FROM businesses b LEFT JOIN commerce_settings c ON c.tenant=b.public_id WHERE b.public_id=:tenant""",
        tenant=tenant).mappings().one()
    widget = row["widget_settings"]
    zone = ZoneInfo(widget.get("timezone") or (row["commerce"] or {}).get("timezone") or "UTC")
    value = widget.get("low_stock_threshold", 3)
    threshold = value if type(value) is int and 1 <= value <= 9999 else 3
    return row["configuration"]["name"], business_reads.Context(tenant, zone, datetime.now(zone), threshold)


def active(db, scope, identifier):
    found = execute(db, """SELECT id FROM owner_conversations
        WHERE tenant=:tenant AND actor=:actor AND id=:id AND archived_at IS NULL""",
        **scope, id=identifier).scalar()
    if not found:
        raise HTTPException(404, "Owner conversation not found.")


def lock(db, scope, identifier):
    obtained = execute(db, "SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))",
        key=f'owner-assistant/{scope["tenant"]}/{scope["actor"]}/{identifier}').scalar()
    if not obtained:
        raise HTTPException(409, "A request is already running for this conversation.")


@router.get("/conversations")
def conversations(tenant: Slug, subject: OwnerIdentity):
    with engine().begin() as db:
        scope = authorized(db, subject, tenant)
        name, current = context(db, tenant)
        rows = execute(db, """SELECT id, created_at FROM owner_conversations
            WHERE tenant=:tenant AND actor=:actor AND archived_at IS NULL
            ORDER BY created_at DESC, id LIMIT 30""", **scope).mappings()
        return {"business": name, "mode": current.mode, "timezone": current.zone.key,
                "conversations": [dict(row) for row in rows]}


@router.post("/conversations", status_code=201)
def create(tenant: Slug, subject: OwnerIdentity):
    with engine().begin() as db:
        scope = authorized(db, subject, tenant)
        identifier = uuid4()
        execute(db, "INSERT INTO owner_conversations (tenant, actor, id) VALUES (:tenant,:actor,:id)",
                **scope, id=identifier)
        return {"id": str(identifier)}


@router.get("/conversations/{identifier}")
def history(tenant: Slug, identifier: UUID, subject: OwnerIdentity):
    with engine().begin() as db:
        scope = authorized(db, subject, tenant)
        active(db, scope, identifier)
        rows = execute(db, """SELECT role, body, created_at FROM owner_messages WHERE tenant=:tenant
            AND actor=:actor AND conversation_id=:id ORDER BY sequence DESC LIMIT 60""",
            **scope, id=identifier).mappings().all()
        return [dict(row) for row in reversed(rows)]


@router.post("/conversations/{identifier}/archive")
def archive(tenant: Slug, identifier: UUID, subject: OwnerIdentity):
    with engine().begin() as db:
        scope = authorized(db, subject, tenant)
        lock(db, scope, identifier)
        active(db, scope, identifier)
        execute(db, """UPDATE owner_conversations SET archived_at=clock_timestamp()
            WHERE tenant=:tenant AND actor=:actor AND id=:id""", **scope, id=identifier)
        return {"archived": True}


@router.post("/conversations/{identifier}/messages", response_model=business_agent.Reply)
def ask(tenant: Slug, identifier: UUID, payload: ChatInput, subject: OwnerIdentity):
    from json import dumps

    with engine().begin() as db:
        scope = authorized(db, subject, tenant)
        lock(db, scope, identifier)
        active(db, scope, identifier)
        execute(db, "SET LOCAL statement_timeout = '3000ms'")
        _, current = context(db, tenant)
        previous = execute(db, """SELECT body->'calls' FROM owner_messages WHERE tenant=:tenant AND actor=:actor
            AND conversation_id=:conversation AND role='assistant' ORDER BY sequence DESC LIMIT 1""",
            **scope, conversation=identifier).scalar() or []
        prior = [business_agent.Call.model_validate(call) for call in previous]
        try:
            reply = business_agent.run(db, current, payload.message, prior,
                                       lambda: require_membership(db, subject, tenant),
                                       lambda action: prepare(db, tenant, subject, action))
        except TimeoutError:
            raise HTTPException(503, "The report took too long. Try a narrower question.") from None
        for role, body in (("owner", dumps({"text": payload.message})), ("assistant", reply.model_dump_json())):
            execute(db, """INSERT INTO owner_messages (tenant, actor, conversation_id, id, role, body)
                VALUES (:tenant,:actor,:conversation,:id,:role,CAST(:body AS jsonb))""",
                **scope, conversation=identifier, id=uuid4(), role=role, body=body)
        return reply
