import json
from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException

from . import checkout, commerce, stripe_test
from .db import execute, set_tenant


def attempt(db, scope, attempt_id, lock=False):
    row = execute(db, """SELECT * FROM stripe_test_attempts
        WHERE tenant = :tenant AND session_id = :session AND id = :id""" +
        (" FOR UPDATE" if lock else ""), **scope, id=attempt_id).mappings().first()
    if not row:
        raise HTTPException(404, "Test checkout not found.")
    return dict(row)


def reserve(db, scope, quote_id, key, return_origin):
    tenant = scope["tenant"]
    execute(db, "SELECT pg_advisory_xact_lock_shared(hashtextextended(:key, 0))",
            key=f"commerce-catalogue/{tenant}")
    commerce.lock_session(db, scope)
    existing = execute(db, """SELECT id, quote_id FROM stripe_test_attempts
        WHERE tenant = :tenant AND session_id = :session AND idem = :key""", **scope, key=key).mappings().first()
    if existing:
        if existing["quote_id"] != quote_id:
            raise HTTPException(409, "Checkout key was used for a different quote.")
        return attempt(db, scope, existing["id"])
    row = execute(db, """SELECT snapshot, pickup_slot_id, cart_id FROM checkout_quotes
        WHERE tenant = :tenant AND session_id = :session AND id = :quote AND NOT used
        AND expires_at > clock_timestamp() FOR UPDATE""", **scope, quote=quote_id).mappings().first()
    if not row:
        raise checkout.review_conflict()
    current, demand = checkout.verify_checkout(db, scope, commerce.settings(db, tenant), lock_rows=True)
    if current != row["snapshot"] or current["cart"]["total_minor"] < 50:
        raise checkout.review_conflict()
    expires = execute(db, "SELECT clock_timestamp() + interval '40 minutes'").scalar_one()
    if datetime.fromisoformat(current["pickup"]["starts_at"]) <= expires:
        raise HTTPException(409, "Choose pickup more than 40 minutes away for Stripe test checkout.")
    identifier = uuid4()
    params = stripe_test.parameters(identifier, current["cart"]["total_minor"], int(expires.timestamp()), return_origin)
    for sku, quantity in sorted(demand.items()):
        execute(db, """UPDATE inventory SET available_quantity = available_quantity - :quantity, version = version + 1
            WHERE tenant = :tenant AND sku = :sku""", tenant=tenant, sku=sku, quantity=quantity)
    execute(db, """UPDATE pickup_slots SET used_capacity = used_capacity + 1, version = version + 1
        WHERE tenant = :tenant AND id = :slot""", tenant=tenant, slot=row["pickup_slot_id"])
    executed = execute(db, """UPDATE checkout_quotes SET used = true WHERE tenant = :tenant
        AND session_id = :session AND id = :quote AND expires_at > clock_timestamp() RETURNING id""",
        **scope, quote=quote_id).scalar()
    if not executed:
        raise checkout.review_conflict()
    execute(db, """UPDATE carts SET status = 'closed', version = version + 1
        WHERE tenant = :tenant AND session_id = :session AND id = :cart""", **scope, cart=row["cart_id"])
    execute(db, """INSERT INTO stripe_test_attempts
        (tenant, session_id, id, quote_id, pickup_slot_id, idem, snapshot, parameters, demand, expires_at, status)
        VALUES (:tenant, :session, :id, :quote, :slot, :key, CAST(:snapshot AS jsonb),
        CAST(:params AS jsonb), CAST(:demand AS jsonb), :expires, 'reserved')""",
        **scope, id=identifier, quote=quote_id, slot=row["pickup_slot_id"], key=key,
        snapshot=json.dumps(current), params=json.dumps(params), demand=json.dumps(demand), expires=expires)
    commerce.audit(db, scope, "stripe_test_start", "reserved")
    return attempt(db, scope, identifier)


def matches(row, provider):
    return (provider.get("livemode") is False and provider.get("mode") == "payment"
            and provider.get("client_reference_id") == str(row["id"])
            and (provider.get("metadata") or {}).get("attempt_id") == str(row["id"])
            and provider.get("currency") == "cad"
            and provider.get("amount_total") == row["snapshot"]["cart"]["total_minor"]
            and provider.get("expires_at") == int(row["expires_at"].timestamp())
            and row["provider_id"] in {None, provider.get("id")})


def projection(row):
    return {"id": str(row["id"]), "mode": "stripe_test", "status": row["status"],
            "expires_at": row["expires_at"].isoformat(), "receipt": row["receipt"],
            "checkout_url": row["checkout_url"] if row["status"] == "payment_pending" else None}


def attach(db, scope, identifier, provider):
    commerce.lock_session(db, scope)
    row = attempt(db, scope, identifier, lock=True)
    if row["status"] != "reserved":
        return row
    if not matches(row, provider):
        mark(db, scope, identifier, "reconciliation_required")
        return attempt(db, scope, identifier)
    url = stripe_test.hosted_url(provider.get("url"))
    execute(db, """UPDATE stripe_test_attempts SET status = 'payment_pending', provider_id = :provider,
        checkout_url = :url WHERE tenant = :tenant AND session_id = :session AND id = :id""",
        **scope, id=identifier, provider=provider["id"], url=url)
    return attempt(db, scope, identifier)


def mark(db, scope, identifier, status):
    execute(db, """UPDATE stripe_test_attempts SET status = :status
        WHERE tenant = :tenant AND session_id = :session AND id = :id""",
        **scope, id=identifier, status=status)


def release(db, scope, row):
    tenant = scope["tenant"]
    for sku, quantity in sorted(row["demand"].items()):
        execute(db, """UPDATE inventory SET available_quantity = available_quantity + :quantity, version = version + 1
            WHERE tenant = :tenant AND sku = :sku""", tenant=tenant, sku=sku, quantity=quantity)
    execute(db, """UPDATE pickup_slots SET used_capacity = used_capacity - 1, version = version + 1
        WHERE tenant = :tenant AND id = :slot""", tenant=tenant, slot=row["pickup_slot_id"])
    mark(db, scope, row["id"], "expired")


def finalize(db, scope, row):
    order = uuid4()
    snapshot = row["snapshot"]
    receipt = {"id": str(order), "reference": "TEST-" + order.hex.upper(), "status": "confirmed_test",
               "cart": snapshot["cart"], "pickup": snapshot["pickup"]}
    created = execute(db, """INSERT INTO orders (tenant, session_id, id, quote_id, snapshot)
        VALUES (:tenant, :session, :order, :quote, CAST(:snapshot AS jsonb)) RETURNING created_at""",
        **scope, order=order, quote=row["quote_id"], snapshot=json.dumps(receipt)).scalar_one()
    for line in snapshot["cart"]["items"]:
        execute(db, """INSERT INTO order_items (tenant, session_id, id, order_id, snapshot)
            VALUES (:tenant, :session, :item, :order, CAST(:snapshot AS jsonb))""",
            **scope, item=uuid4(), order=order, snapshot=json.dumps(line))
    receipt["created_at"] = created.isoformat()
    execute(db, """UPDATE stripe_test_attempts SET status = 'confirmed_test', receipt = CAST(:receipt AS jsonb)
        WHERE tenant = :tenant AND session_id = :session AND id = :id""",
        **scope, id=row["id"], receipt=json.dumps(receipt))


def reconcile(db, scope, identifier, provider, event_id=None):
    execute(db, "SELECT pg_advisory_xact_lock_shared(hashtextextended(:key, 0))",
            key=f'commerce-catalogue/{scope["tenant"]}')
    commerce.lock_session(db, scope)
    row = attempt(db, scope, identifier, lock=True)
    if event_id and execute(db, "SELECT id FROM stripe_test_events WHERE tenant = :tenant AND session_id = :session AND id = :event",
                            **scope, event=event_id).scalar():
        return row
    status, paid = provider.get("status"), provider.get("payment_status")
    if row["status"] != "confirmed_test":
        if not matches(row, provider) or (row["status"] == "expired" and paid == "paid"):
            mark(db, scope, identifier, "reconciliation_required")
        elif row["status"] in {"reserved", "payment_pending"}:
            if status == "complete" and paid == "paid":
                finalize(db, scope, row)
            elif status == "expired" and paid == "unpaid":
                release(db, scope, row)
    row = attempt(db, scope, identifier)
    if event_id:
        execute(db, """INSERT INTO stripe_test_events (tenant, session_id, id, attempt_id, outcome)
            VALUES (:tenant, :session, :event, :id, :outcome) ON CONFLICT DO NOTHING""",
            **scope, event=event_id, id=identifier, outcome=row["status"])
    return row


def event_scope(db, identifier):
    row = execute(db, "SELECT tenant, session_id FROM public.stripe_test_scope(:id)", id=identifier).mappings().first()
    if not row or not stripe_test.selected(row["tenant"]):
        return None
    set_tenant(db, row["tenant"])
    commerce.configure_scope(db, row["session_id"])
    return {"tenant": row["tenant"], "session": row["session_id"]}
