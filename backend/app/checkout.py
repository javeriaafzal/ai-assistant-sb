from collections import Counter
from json import dumps
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .commerce import audit, cart_summary, lock_session, settings
from .db import execute


def review_conflict():
    return HTTPException(409, "Checkout changed or expired. Review a fresh quote.")


def verify_checkout(db, scope, config, *, lock_rows=False):
    cart = cart_summary(db, scope, config)
    if not cart["items"] or not cart["pickup_slot_id"] or cart["total_minor"] is None:
        raise review_conflict()
    demand = Counter()
    for item in cart["items"]:
        demand[item["sku"]] += item["quantity"]
    # SQL fragments are selected by the service, never supplied by a caller.
    lock = " FOR UPDATE" if lock_rows else ""
    stock = execute(db, """SELECT sku, available_quantity, version FROM inventory WHERE tenant = :tenant
        AND active AND sku = ANY(CAST(:skus AS text[])) ORDER BY sku""" + lock,
        tenant=scope["tenant"], skus=list(demand)).mappings().all()
    if len(stock) != len(demand) or any(row["available_quantity"] < demand[row["sku"]] for row in stock):
        raise review_conflict()
    pickup = execute(db, """SELECT starts_at, ends_at, version, used_capacity, capacity FROM pickup_slots
        WHERE tenant = :tenant AND id = :slot AND active AND starts_at > clock_timestamp()""" + lock,
        tenant=scope["tenant"], slot=cart["pickup_slot_id"]).mappings().first()
    if not pickup or pickup["used_capacity"] >= pickup["capacity"]:
        raise review_conflict()
    local = ZoneInfo(config.timezone)
    return {"cart": cart, "inventory_versions": {row["sku"]: row["version"] for row in stock},
            "pickup_version": pickup["version"],
            "pickup": {"starts_at": pickup["starts_at"].astimezone(local).isoformat(),
                       "ends_at": pickup["ends_at"].astimezone(local).isoformat()}}, demand


def prepare(db, scope, version):
    lock_session(db, scope)
    snapshot, _ = verify_checkout(db, scope, settings(db, scope["tenant"]))
    cart = snapshot["cart"]
    if cart["version"] != version:
        raise review_conflict()
    quote = uuid4()
    expires = execute(db, """INSERT INTO checkout_quotes
        (tenant, session_id, id, cart_id, cart_version, pickup_slot_id, snapshot, expires_at)
        VALUES (:tenant, :session, :quote, :cart, :version, :slot,
                CAST(:snapshot AS jsonb), clock_timestamp() + interval '10 minutes')
        RETURNING expires_at""", **scope, quote=quote, cart=cart["id"], version=version,
        slot=cart["pickup_slot_id"], snapshot=dumps(snapshot)).scalar_one()
    audit(db, scope, "prepare_checkout", "ok")
    return {"id": str(quote), "expires_at": expires.isoformat(), "cart": cart, "pickup": snapshot["pickup"]}


def orders(db, scope, order_id=None):
    params = scope if order_id is None else {**scope, "id": order_id}
    condition = "" if order_id is None else " AND id = :id"
    rows = execute(db, """SELECT id, snapshot, created_at FROM orders
        WHERE tenant = :tenant AND session_id = :session AND snapshot->>'status' = 'confirmed_simulated'""" + condition +
        " ORDER BY created_at DESC, id LIMIT 50", **params).mappings()
    return [{**row["snapshot"], "id": str(row["id"]), "created_at": row["created_at"].isoformat()}
            for row in rows]


def confirm(db, scope, quote_id, idempotency_key):
    # Coordinate with seed changes and serialize checkout with cart actions for this customer.
    execute(db, "SELECT pg_advisory_xact_lock_shared(hashtextextended(:key, 0))",
            key=f'commerce-catalogue/{scope["tenant"]}')
    lock_session(db, scope)
    key = {**scope, "key": idempotency_key}
    previous = execute(db, """SELECT fingerprint, result FROM commerce_mutations
        WHERE tenant = :tenant AND session_id = :session AND operation = 'confirm' AND id = :key""",
        **key).mappings().first()
    if previous:
        if previous["fingerprint"] != str(quote_id):
            raise HTTPException(409, "Confirmation key already used for another quote.")
        return previous["result"]
    config = settings(db, scope["tenant"])
    if not config.enabled:
        raise HTTPException(403, "Commerce is disabled for this business.")
    cart = execute(db, """SELECT id, version FROM carts WHERE tenant = :tenant
        AND session_id = :session AND status = 'open' FOR UPDATE""", **scope).mappings().first()
    quote = execute(db, """SELECT cart_id, cart_version, pickup_slot_id, snapshot
        FROM checkout_quotes WHERE tenant = :tenant AND session_id = :session AND id = :quote
        AND NOT used AND expires_at > clock_timestamp() FOR UPDATE""", **scope, quote=quote_id).mappings().first()
    if not cart or not quote or cart["id"] != quote["cart_id"] or cart["version"] != quote["cart_version"]:
        raise review_conflict()
    current, demand = verify_checkout(db, scope, config, lock_rows=True)
    if current != quote["snapshot"]:
        raise review_conflict()
    if not execute(db, """UPDATE checkout_quotes SET used = true
        WHERE tenant = :tenant AND session_id = :session AND id = :quote
        AND NOT used AND expires_at > clock_timestamp() RETURNING id""", **scope, quote=quote_id).scalar():
        raise review_conflict()
    order = uuid4()
    receipt = {"reference": f"DEMO-{order.hex.upper()}", "status": "confirmed_simulated",
               "cart": current["cart"], "pickup": current["pickup"]}
    created_at = execute(db, """INSERT INTO orders (tenant, session_id, id, quote_id, snapshot)
        VALUES (:tenant, :session, :order, :quote, CAST(:snapshot AS jsonb)) RETURNING created_at""",
        **scope, order=order, quote=quote_id, snapshot=dumps(receipt)).scalar_one()
    for item in current["cart"]["items"]:
        execute(db, """INSERT INTO order_items (tenant, session_id, id, order_id, snapshot)
            VALUES (:tenant, :session, :id, :order, CAST(:snapshot AS jsonb))""",
            **scope, id=uuid4(), order=order, snapshot=dumps(item))
    for sku, quantity in sorted(demand.items()):
        execute(db, """UPDATE inventory SET available_quantity = available_quantity - :quantity, version = version + 1
            WHERE tenant = :tenant AND sku = :sku""", tenant=scope["tenant"], sku=sku, quantity=quantity)
    execute(db, """UPDATE pickup_slots SET used_capacity = used_capacity + 1, version = version + 1
        WHERE tenant = :tenant AND id = :slot""", tenant=scope["tenant"], slot=quote["pickup_slot_id"])
    execute(db, """UPDATE carts SET status = 'closed', version = version + 1
        WHERE tenant = :tenant AND session_id = :session AND id = :cart""", **scope, cart=cart["id"])
    receipt.update(id=str(order), created_at=created_at.isoformat())
    execute(db, """INSERT INTO commerce_mutations (tenant, session_id, operation, id, fingerprint, result)
        VALUES (:tenant, :session, 'confirm', :key, :quote, CAST(:result AS jsonb))""",
        **key, quote=str(quote_id), result=dumps(receipt))
    audit(db, scope, "confirm", "ok")
    return receipt
