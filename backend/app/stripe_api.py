from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from . import commerce, stripe_checkout, stripe_test
from .commerce_contracts import ConfirmQuote
from .db import engine, execute


def router(authenticate, rate_limit):
    routes = APIRouter(prefix="/v1", tags=["stripe-test"])

    def authorize(db, request):
        tenant, session, _ = authenticate(db, request)
        if not stripe_test.selected(tenant) or not commerce.settings(db, tenant).enabled:
            raise HTTPException(404, "Stripe test checkout is disabled.")
        stripe_test.credentials()
        commerce.configure_scope(db, session)
        return {"tenant": tenant, "session": session}

    @routes.post("/checkout/start")
    def start(request: Request, payload: ConfirmQuote, idempotency_key: Annotated[UUID, Header()]):
        with engine().begin() as db:
            scope = authorize(db, request)
            rate_limit(("stripe-test", scope["session"]), 15)
            origin = execute(db, """SELECT origin FROM conversations WHERE tenant = :tenant AND id = :session""",
                             **scope).scalar_one()
            row = stripe_checkout.reserve(db, scope, payload.quote_id, idempotency_key, origin)
        if row["status"] != "reserved":
            return stripe_checkout.projection(row)
        # Stripe rejects a create whose expiry has dropped below 30 minutes.
        from datetime import UTC, datetime
        if (row["expires_at"] - datetime.now(UTC)).total_seconds() <= 1800:
            with engine().begin() as db:
                authorize(db, request)
                commerce.lock_session(db, scope)
                row = stripe_checkout.attempt(db, scope, row["id"], lock=True)
                if row["status"] == "reserved":
                    stripe_checkout.mark(db, scope, row["id"], "reconciliation_required")
                return stripe_checkout.projection(stripe_checkout.attempt(db, scope, row["id"]))
        provider = stripe_test.request("POST", "", row["parameters"], row["id"])
        with engine().begin() as db:
            authorize(db, request)
            return stripe_checkout.projection(stripe_checkout.attach(db, scope, row["id"], provider))

    @routes.get("/checkout/test-attempts")
    def attempts(request: Request):
        with engine().begin() as db:
            scope = authorize(db, request)
            rows = execute(db, """SELECT * FROM stripe_test_attempts WHERE tenant = :tenant AND session_id = :session
                ORDER BY created_at DESC LIMIT 20""", **scope).mappings()
            return [stripe_checkout.projection(row) for row in rows]

    @routes.get("/checkout/{identifier}")
    def status(request: Request, identifier: UUID):
        with engine().begin() as db:
            scope = authorize(db, request)
            return stripe_checkout.projection(stripe_checkout.attempt(db, scope, identifier))

    @routes.post("/checkout/{identifier}/reconcile")
    def recover(request: Request, identifier: UUID):
        with engine().begin() as db:
            scope = authorize(db, request)
            rate_limit(("stripe-test", scope["session"]), 15)
            row = stripe_checkout.attempt(db, scope, identifier)
        if not row["provider_id"]:
            return stripe_checkout.projection(row)
        provider = stripe_test.retrieve(row["provider_id"])
        with engine().begin() as db:
            authorize(db, request)
            return stripe_checkout.projection(stripe_checkout.reconcile(db, scope, identifier, provider))

    def process(event):
        if event.get("type") not in {"checkout.session.completed", "checkout.session.expired",
                                     "checkout.session.async_payment_succeeded", "checkout.session.async_payment_failed"}:
            return {"received": True}
        try:
            obj = event["data"]["object"]
            identifier = UUID(obj["metadata"]["attempt_id"])
            provider_id = obj["id"]
        except (KeyError, TypeError, ValueError):
            return {"received": True}
        with engine().begin() as db:
            scope = stripe_checkout.event_scope(db, identifier)
            if not scope:
                return {"received": True}
        # Retrieve through the configured test account. The webhook is only a signed signal.
        provider = stripe_test.retrieve(provider_id)
        with engine().begin() as db:
            scope = stripe_checkout.event_scope(db, identifier)
            if scope:
                stripe_checkout.reconcile(db, scope, identifier, provider, event["id"])
        return {"received": True}

    @routes.post("/webhooks/stripe")
    async def webhook(request: Request, stripe_signature: str = Header(default="")):
        _, secret = stripe_test.credentials()
        body = bytearray()
        async for piece in request.stream():
            body.extend(piece)
            if len(body) > 262144:
                raise HTTPException(413, "Stripe event exceeds the size limit.")
        event = stripe_test.verify_event(bytes(body), stripe_signature, secret)
        return await run_in_threadpool(process, event)

    return routes
