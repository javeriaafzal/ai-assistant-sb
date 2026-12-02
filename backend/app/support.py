import hashlib
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import Field

from . import commerce
from .contracts import Contract
from .db import engine, execute

Reason = Literal["unknown_information", "custom_request", "complaint", "refund_question", "other"]


class SupportProposal(Contract):
    reason: Reason


class Escalation(SupportProposal):
    summary: Annotated[str, Field(min_length=1, max_length=500)]
    consent: Literal[True]
    contact: Annotated[str, Field(max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")] | None = None
    share_contact: bool = False


class Outcome(Contract):
    outcome: Literal["resolved", "unresolved"]


def router(authenticate, rate_limit):
    routes = APIRouter(prefix="/v1", tags=["support"])

    @routes.post("/escalations")
    def create(request: Request, payload: Escalation, idempotency_key: Annotated[UUID, Header()]):
        if payload.contact and not payload.share_contact:
            raise HTTPException(400, "Contact sharing requires separate consent.")
        with engine().begin() as db:
            tenant, session, config = authenticate(db, request)
            if not config.support_enabled:
                raise HTTPException(403, "Support requests are disabled for this business.")
            rate_limit(("support", session), 10)
            scope = {"tenant": tenant, "session": session}
            commerce.configure_scope(db, session)
            commerce.lock_session(db, scope)
            fingerprint = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
            previous = execute(db, """SELECT id, status, fingerprint FROM support_requests
                WHERE tenant = :tenant AND session_id = :session AND idem = :key""",
                **scope, key=idempotency_key).mappings().first()
            if previous:
                if previous["fingerprint"] != fingerprint:
                    raise HTTPException(409, "Confirmation key was used with a different request.")
                return {"id": str(previous["id"]), "status": previous["status"]}
            identifier = uuid4()
            execute(db, """INSERT INTO support_requests
                (tenant, session_id, id, idem, fingerprint, reason, summary, contact)
                VALUES (:tenant, :session, :id, :key, :fingerprint, :reason, :summary, :contact)""",
                **scope, id=identifier, key=idempotency_key, fingerprint=fingerprint,
                reason=payload.reason, summary=payload.summary, contact=payload.contact)
            execute(db, """INSERT INTO captured_support_mail
                (tenant, session_id, request_id, recipient, subject, body)
                VALUES (:tenant, :session, :id, :recipient, 'New support request',
                        'A support request is waiting in your private owner inbox.')""",
                **scope, id=identifier, recipient=config.contact)
            return {"id": str(identifier), "status": "open"}

    @routes.post("/outcomes")
    def outcome(request: Request, payload: Outcome):
        with engine().begin() as db:
            tenant, session, _ = authenticate(db, request)
            rate_limit(("support", session), 10)
            commerce.configure_scope(db, session)
            execute(db, """INSERT INTO customer_outcomes (tenant, session_id, outcome)
                VALUES (:tenant, :session, :outcome) ON CONFLICT (tenant, session_id)
                DO UPDATE SET outcome = EXCLUDED.outcome, updated_at = clock_timestamp()""",
                tenant=tenant, session=session, outcome=payload.outcome)
            return {"outcome": payload.outcome}
    return routes
